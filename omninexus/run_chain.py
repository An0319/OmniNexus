# -*- coding: utf-8 -*-
"""run_chain —— 配置驱动跑一条链。

用法：python -m omninexus.run_chain chains/chain01.yaml

链 YAML 结构以 chains/ 下现有配置为准。
预注册纪律：judgement 与 budget 写入后不可静默修改（M1 起工具强制）。
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

import pandas as pd
import yaml

from .core import (DEFAULT_MIN_PERIODS, DEFAULT_Z_ROLL, STATUS_CN, align_weekday,
                   judge, roll_z, to_weekly, xcorr)
from .guard import check_discipline, init_ledger, write_record
from .sources import (DEFAULT_MAILTO, default_out_dir, fetch_openalex_weekly,
                      fetch_sector_daily, fetch_us_index_daily, openalex_cache_path)
# 规则行号的扫描逻辑 owner 在 transmit._rule_items，这里复用，不维护第二份（R3）
from .transmit import _rule_items

ROOT = Path(__file__).resolve().parent.parent


def run_chain(config_path: str, init: bool = False, fetch_only: bool = False) -> int:
    config_path = str(config_path)
    cfg = yaml.safe_load(Path(config_path).read_text(encoding="utf-8"))
    chain_id = cfg["chain_id"]
    j = cfg["judgement"]
    # 注意：不能写 `Path(cfg.get(...)) or None`——Path("") 是 Path('.')，真值为真，
    # 会让 out_dir 变成仓库根目录，把数据落到 .gitignore 覆盖不到的地方。
    _out_cfg = (cfg.get("output") or {}).get("out_dir")
    out_dir = Path(_out_cfg) if _out_cfg else None

    # 预注册纪律锁：判定参数被修改而未登记修订 -> 拒绝运行
    record_path = Path(config_path).parent / f"{chain_id}.record.json"

    # --init-ledger：为「已有历史但还没台账」的链建档（P0-3 加固后首次运行前需要）
    if init:
        if record_path.exists():
            print(f"[台账] {record_path.name} 已存在，无需初始化。")
            return 0
        init_ledger(record_path, cfg,
                    note="按 phase0/preregistration_protocol.md 修订记录表的历史状态建档")
        print(f"[台账] 已为 {chain_id} 建档：budget.used="
              f"{(cfg.get('budget') or {}).get('used', 0)}、"
              f"revisions_seen={len(cfg.get('revisions') or [])}。"
              f"运行日志 {record_path.with_suffix('.runs.jsonl').name} 已留首行。")
        return 0

    guard = check_discipline(cfg, record_path)
    print(guard.message, flush=True)
    if not guard.ok:
        return 2

    print(f"== {chain_id}：{cfg.get('title', '')} ==", flush=True)

    print("[1/4] 领先面抓取", flush=True)
    lp = cfg["lead"]["params"]
    lead_source = cfg["lead"].get("source", "openalex")
    if lead_source == "us_index":
        # 价格类领先面：取日线 -> 周收益率（水平值不平稳，不能直接滚动 z 后做相关）
        daily_lead = fetch_us_index_daily(lp["symbol"], lp["weeks_back"])
        if daily_lead is None:
            print("领先面取数失败，终止（不降级——领先面没有替代源）。")
            return 1
        lead_raw = to_weekly(daily_lead)["ret"].dropna()
        lead_raw.index = align_weekday(lead_raw.index)
        print(f"  领先面周收益率：{len(lead_raw)} 周"
              f"（{lead_raw.index.min().date()}~{lead_raw.index.max().date()}）")
    else:
        papers = fetch_openalex_weekly(
            keywords=lp["keywords"], weeks_back=lp["weeks_back"],
            cache_file=lp.get("cache_file"), out_dir=out_dir,
            mailto=lp.get("mailto", DEFAULT_MAILTO))
        papers.index = align_weekday(papers.index)
        lead_raw = papers
        print(f"  论文计数：{len(papers)} 周，缺失 {papers.isna().sum()} 周")

    print("[2/4] 滞后面抓取（四级降级）", flush=True)
    lp2 = cfg["lag"]["params"]
    daily = fetch_sector_daily(
        sector_name=lp2.get("sector"), proxy_stock=(lp2.get("proxy_stock"), lp2.get("proxy_name")),
        weeks_back=lp2["weeks_back"], sector_code=lp2.get("sector_code"),
        index_proxy=lp2.get("index_proxy"), try_em=lp2.get("try_em", True))
    if daily is None:
        print("四条路径全部失败，终止。")
        return 1
    wk = to_weekly(daily)

    # 取数预检出口（M3 无人值守的连通性冒烟测试也走这里）：
    # 只落两面周频序列、报告日期范围，**不计算交叉相关、不判定、不记账**——
    # 因此不消耗尝试额度，也不可能提前泄露判定结果。
    if fetch_only:
        out = out_dir or default_out_dir()
        out.mkdir(parents=True, exist_ok=True)
        prefix = cfg.get("output", {}).get("prefix", chain_id)
        lead_raw.to_csv(out / f"lead_weekly_{prefix}.csv", header=["lead"])
        wk.to_csv(out / f"sector_weekly_{prefix}.csv")
        print("\n[fetch-only] 已落盘两面周频序列（未计算相关、未判定、未记账）：")
        print(f"  领先面 {len(lead_raw)} 周：{lead_raw.index.min().date()}~"
              f"{lead_raw.index.max().date()}")
        print(f"  滞后面 {len(wk)} 周：{wk.index.min().date()}~{wk.index.max().date()}"
              f"，列={list(wk.columns)}")
        both = lead_raw.index.intersection(wk.index)
        print(f"  两面交集 {len(both)} 周：{both.min().date()}~{both.max().date()}"
              f"（扣掉滚动z预热 25 周后约 {max(len(both) - 25, 0)} 个有效配对周）")
        return 0

    print("[3/4] 对齐 + 滚动z-score + 交叉相关", flush=True)
    lead_z = roll_z(lead_raw).rename("lead_z")
    # 成交额为可选指标：新源只给 OHLC+volume（无 amount），此时不伪造该指标
    lag_targets = {"周收益率": wk["ret"]}
    if "amount" in wk.columns:
        lag_targets["周成交额"] = wk["amount"]
    else:
        print("  滞后面无成交额字段（接口限制）——本链判定指标只有周收益率")
    results = {name: xcorr(lead_z, roll_z(raw), range(j["lag_range"][0], j["lag_range"][1] + 1))
               for name, raw in lag_targets.items()}
    corr_tbl = pd.DataFrame(results).round(3)
    corr_tbl.index.name = "lead超前周数"
    print("\n== 交叉相关表（lead 超前 k 周）==")
    print(corr_tbl)

    window = tuple(j["pass_window"])
    if j["lag_range"][0] < window[0]:
        print(f"\n注：k={j['lag_range'][0]} 位于通过窗口 {list(window)} 之外，"
              "只作「同周共动」的前视诊断——以周为单位对齐时，A股当周收盘（周五15:00北京）"
              "早于美股当周收盘（周六凌晨北京），该位上的因果方向不可交易化。")

    print("\n== 预注册判定（及格线：corr>"
          f"{j['pass_corr']} 且 k∈[{window[0]},{window[1]}]，"
          f"噪声带 |corr|<{j['noise_band']}）==")
    verdicts = judge(corr_tbl, window, j["pass_corr"], j["noise_band"],
                     null_median=j.get("null_median"))
    for v in verdicts:
        if v["status"] == "NO_DATA":
            print(f"· {v['metric']}：{STATUS_CN[v['status']]}")
        else:
            print(f"· {v['metric']}：峰值 corr={v['corr']:+.3f} @ 超前{v['k_best']}周 "
                  f"-> {STATUS_CN[v['status']]}")

    print("[4/4] 输出", flush=True)
    prefix = cfg.get("output", {}).get("prefix", chain_id)
    out = out_dir or default_out_dir()
    wk.to_csv(out / f"sector_weekly_{prefix}.csv")
    corr_tbl.to_csv(out / f"xcorr_{prefix}.csv")
    # 留痕（A4-2）：结论级指针，形状见 schemas/trace.schema.json、合格线见 docs/留痕字段.md。
    # 只列这份结论真读过的文件：领先面缓存（在线取数且无缓存文件时没有可指的路径，故不列）与本次落盘的滞后面。
    data_refs = []
    if lead_source == "openalex":
        data_refs.append(_data_ref(
            "lead", openalex_cache_path(lp["keywords"], lp.get("cache_file"), out),
            "取用列 paper_count；本链领先面为 OpenAlex 周度论文计数的本地缓存"))
    data_refs.append(_data_ref(
        "lag", out / f"sector_weekly_{prefix}.csv",
        "取用列 ret（周收益率）/ amount（周成交额）；本链滞后面为在线取数，此行指本次运行落盘的周频序列"))
    (out / f"trace_{prefix}.json").write_text(
        json.dumps(build_trace(cfg, config_path, data_refs), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    write_record(record_path, cfg, verdicts)
    print(f"完成。输出在 {out}（前缀 {prefix}）；留痕 trace_{prefix}.json、"
          f"纪律记录 {record_path.name} 已更新。")
    return 0


def _rel_path(path: Path) -> str:
    """trace 里的 path 一律相对仓库根；落在仓库外就报错，不静默写绝对路径。"""
    return path.resolve().relative_to(ROOT).as_posix()


def _data_ref(role: str, path: Path, note: str | None = None) -> dict:
    """把一份已落盘的数据变成 data[] 的一行：行数与首末日期一律从文件本身数。

    不拿内存里的序列充数——领先面序列在内存里被归到周一，而缓存文件里的标签仍是原始周起点，
    两者首末日期会差几天；trace 的地址要能当场点开数出来，只能以文件为准。
    """
    idx = pd.read_csv(path, index_col=0, parse_dates=True).index
    ref = {"role": role, "path": _rel_path(path), "rows": int(len(idx)),
           "first": idx.min().date().isoformat(), "last": idx.max().date().isoformat()}
    if note:
        ref["note"] = note
    return ref


def _sha256_entry(rel_path: str) -> dict:
    blob = (ROOT / rel_path).read_bytes()
    return {"path": rel_path, "sha256": hashlib.sha256(blob).hexdigest(), "bytes": len(blob)}


def build_trace(cfg: dict, chain_path: str | Path, data_refs: list[dict],
                run_at: str | None = None) -> dict:
    """按 docs/留痕字段.md 组装一条结论的 trace 五个字段（A4-2）。

    - `data` 由调用方传入「这份结论读过哪几份文件」，本函数不猜、不补；
    - `fingerprint` 覆盖 `data[].path` ∪ `rules[].file`，按文件记，不做总哈希；
    - `params` 只放本次实际代入的判定线与取数窗口，数值 owner 仍是 `chains/*.yaml`；
    - `rules` 的行号复用 `transmit._rule_items`，找不到行号就报错，不写空行号；
    - `run_at` 现取带时区偏移的本机时钟（账本 `last_run` 无偏移，不能搬，见留痕字段 2.5）。
    """
    j = cfg.get("judgement") or {}
    params = {
        "lag_range": j["lag_range"],
        "pass_window": j["pass_window"],
        "pass_corr": j["pass_corr"],
        "noise_band": j["noise_band"],
        "z_roll_window": DEFAULT_Z_ROLL,
        "z_min_periods": DEFAULT_MIN_PERIODS,
        "lead_weeks_back": cfg["lead"]["params"]["weeks_back"],
        "lag_weeks_back": cfg["lag"]["params"]["weeks_back"],
    }
    chain_file = _rel_path(Path(chain_path))
    rules = []
    for item in _rule_items(chain_path, j):
        if item["line"] is None:
            raise ValueError(f"规则 {item['key']} 在 {chain_file} 里找不到行号，留痕不写空行号")
        rules.append({"id": item["key"], "file": chain_file,
                      "line": int(item["line"]), "value": item["value"]})

    fingerprint, seen = [], set()
    for path in [r["path"] for r in data_refs] + [r["file"] for r in rules]:
        if path not in seen:
            seen.add(path)
            fingerprint.append(_sha256_entry(path))

    return {"data": data_refs, "fingerprint": fingerprint, "params": params,
            "rules": rules,
            "run_at": run_at or dt.datetime.now().astimezone().isoformat(timespec="seconds")}


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    sys.exit(run_chain(args[0], init="--init-ledger" in sys.argv,
                       fetch_only="--fetch-only" in sys.argv))
