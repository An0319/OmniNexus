# -*- coding: utf-8 -*-
"""omninexus.transmit —— 传导输出：谁领先、多久、多强、为什么、有多确定。

契约 owner：`docs/传导接口.md`（输入/输出字段、`reason` 四键、`ci` 口径与失效条件、
最小样本公式、配对轴边界）。本模块只做调度与装配：标准化与交叉相关复用 `omninexus.core`，
判定复用 `core.judge`；**不复制任何判定线数值**——`pass_corr` / `pass_window` / `noise_band` /
`lag_range` / `null_median` 一律在运行时从 `chains/*.yaml` 的 `judgement` 读出（R6 与 R24）。

`ci` 是描述性字段，不参与 `judge`：区间算不出来时给 `status="not_estimable"` 与原因，
不改变 `verdict`，也不放宽任何判定线（契约第 6 节）。

边界（与契约第 4 节一致）：
- 输入只接 `align.AlignResult`，不接「调用方自己拼的两列」。
- 配对轴当前只允许 `"time"`；其它取值抛 `AxisNotImplemented`，消息点名「该轴尚未实现」，
  绝不静默按时间轴处理。
- 样本不足按契约第 5 节输出 `NO_DATA`，**不缩短 `lag_range`** 蒙混过关。
"""
from __future__ import annotations

import math
from pathlib import Path
from statistics import NormalDist

import pandas as pd
import yaml

from .align import AlignResult
from .core import DEFAULT_MIN_PERIODS, DEFAULT_Z_ROLL, judge, roll_z, xcorr

SUPPORTED_AXES = ("time",)

# 契约第 5 节：n_min(k) = 52（凑满滚动窗口） + 30（成对样本硬门槛） + k（移位损失）
PAIR_FLOOR = 30

REQUIRED_JUDGEMENT_KEYS = ("pass_corr", "pass_window", "noise_band", "lag_range")

REQUIRED_META_KEYS = ("rows", "grid_first", "grid_last", "missing_in_grid",
                      "units", "units_identical", "bucket_mismatch_days")

# 契约第 6 节：ci 的算法名、默认置信水平、多重比较状态。三者都是「描述口径」，
# 不是判定线——verdict 仍只由 chains/*.yaml 的 judgement 决定。
CI_LEVEL = 0.95
CI_METHOD = "fisher_z(atanh) + AR(1)有效样本量"
CI_SELECTION = "pointwise：只覆盖该滞后位的抽样误差，未按 lag_range 内的滞后个数做多重比较校正"
# se = 1/sqrt(n_eff - 3) 的硬下限；再小则分母失义（契约 6.4 第 5 条）。
CI_MIN_EFF = 3.0


class AxisNotImplemented(NotImplementedError):
    """配对轴尚未实现。调用方必须显式降级到 time，不得静默按时间轴处理。"""


class TransmitContractError(ValueError):
    """输入、契约或链配置不满足传导接口的要求。"""


def _load_judgement(chain_path: str | Path) -> tuple[dict, dict, str]:
    path = Path(chain_path)
    if not path.exists():
        raise TransmitContractError(f"链配置不存在：{path}")
    cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    j = cfg.get("judgement")
    if not isinstance(j, dict):
        raise TransmitContractError(f"{path} 没有 judgement 段，判定线无处可读")
    missing = [k for k in REQUIRED_JUDGEMENT_KEYS if k not in j]
    if missing:
        raise TransmitContractError(
            f"{path} 的 judgement 缺键：{', '.join(missing)}（判定线只能读自链配置，不许用默认值）")
    return cfg, j, path.as_posix()


def _rule_items(chain_path: str | Path, j: dict) -> list[dict]:
    """把判定线逐项连同行号抽出，供 reason.rule_support 指向。"""
    lines = Path(chain_path).read_text(encoding="utf-8").splitlines()
    items = []
    for key in (*REQUIRED_JUDGEMENT_KEYS, "null_median"):
        if key not in j:
            continue
        line_no = None
        for idx, text in enumerate(lines, start=1):
            if text.strip().startswith(f"{key}:"):
                line_no = idx
                break
        items.append({"key": f"judgement.{key}", "value": j[key], "line": line_no})
    return items


def _require_align(result: AlignResult) -> pd.DataFrame:
    if not isinstance(result, AlignResult):
        raise TransmitContractError(
            "输入必须是 align.AlignResult（契约第 1 节：不接受调用方自拼的两列）")
    missing = [k for k in REQUIRED_META_KEYS if k not in (result.meta or {})]
    if missing:
        raise TransmitContractError(f"AlignResult.meta 缺字段：{', '.join(missing)}")
    frame = result.frame
    if not isinstance(frame, pd.DataFrame) or list(frame.columns) != ["lead", "lag"]:
        raise TransmitContractError("AlignResult.frame 必须是 lead/lag 两列，列序不可换")
    if frame.empty:
        raise TransmitContractError("AlignResult.frame 为空")
    return frame


def _pair_at(lead_z: pd.Series, lag_z: pd.Series, k: int) -> pd.DataFrame:
    return pd.concat([lead_z.shift(k).rename("lead"), lag_z.rename("lag")], axis=1).dropna()


def _pairs_at(lead_z: pd.Series, lag_z: pd.Series, k: int) -> int:
    return int(len(_pair_at(lead_z, lag_z, k)))


def _confidence(lead_z: pd.Series, lag_z: pd.Series, k: int, corr: float,
                level: float) -> dict:
    """峰值相关系数的置信区间（契约第 6 节，逐位可复算）。

    Fisher z + AR(1) 有效样本量；算不出来就给 `not_estimable` 与原因，
    不猜一个数、也不悄悄退化成「按 n 算」当作已校正。
    """
    pair = _pair_at(lead_z, lag_z, k)
    n = int(len(pair))
    rho_lead = pair["lead"].autocorr(1)
    rho_lag = pair["lag"].autocorr(1)
    out = {"status": "not_estimable", "level": level, "low": None, "high": None,
           "method": CI_METHOD, "n": n, "n_eff": None,
           "rho1": {"lead": None, "lag": None}, "selection": CI_SELECTION}

    if n <= CI_MIN_EFF or pd.isna(rho_lead) or pd.isna(rho_lag):
        out["status_note"] = f"成对样本 n={n} 或一阶自相关缺失，se 无定义"
        return out

    prod = float(rho_lead) * float(rho_lag)
    denom = 1.0 + prod
    n_eff = float(n) if denom <= 1e-12 else n * (1.0 - prod) / denom
    n_eff = min(n_eff, float(n))
    out["rho1"] = {"lead": round(float(rho_lead), 4), "lag": round(float(rho_lag), 4)}
    out["n_eff"] = round(n_eff, 3)
    if n_eff <= CI_MIN_EFF:
        out["status_note"] = (f"有效样本量 n_eff={n_eff:.3f} ≤ {CI_MIN_EFF:g}"
                              "（两条序列近乎完全自相关），se 无定义")
        return out

    r = min(max(float(corr), -1.0 + 1e-12), 1.0 - 1e-12)
    half = NormalDist().inv_cdf(1.0 - (1.0 - level) / 2.0) / math.sqrt(n_eff - 3.0)
    z = math.atanh(r)
    out.update({"status": "ok",
                "low": round(math.tanh(z - half), 6),
                "high": round(math.tanh(z + half), 6)})
    return out


def transmit(result: AlignResult, *, chain_path: str | Path, corr_table_path: str | Path,
             lead_ref: dict, lag_ref: dict, axis: str = "time",
             metric: str = "周收益率", ci_level: float = CI_LEVEL) -> dict:
    """按 `docs/传导接口.md` 产出一次传导结论。

    lead_ref / lag_ref 形如 {"path": "...", "note": "..."}：`data_support` 的出处指针，
    缺 path 直接报错（契约第 3 节要求每键都能指到文件）。
    """
    if axis not in SUPPORTED_AXES:
        raise AxisNotImplemented(f"配对轴 `{axis}` 尚未实现；当前仅支持 time")
    if not 0.0 < float(ci_level) < 1.0:
        raise TransmitContractError(f"ci_level 必须落在 (0,1) 内，收到 {ci_level}")

    frame = _require_align(result)
    for name, ref in (("lead_ref", lead_ref), ("lag_ref", lag_ref)):
        if not isinstance(ref, dict) or not str(ref.get("path", "")).strip():
            raise TransmitContractError(f"{name} 缺 path：契约要求每条序列都能指到出处文件")

    cfg, j, chain_file = _load_judgement(chain_path)
    chain_id = cfg.get("chain_id", Path(chain_path).stem)
    window = tuple(j["pass_window"])
    k_min, k_max = int(j["lag_range"][0]), int(j["lag_range"][1])

    lead_raw, lag_raw = frame["lead"], frame["lag"]
    lead_z, lag_z = roll_z(lead_raw), roll_z(lag_raw)

    grid = {"first": result.meta["grid_first"], "last": result.meta["grid_last"],
            "rows": int(result.meta["rows"])}
    n_min = DEFAULT_Z_ROLL + PAIR_FLOOR + k_max
    overlap = int(frame.dropna().shape[0])

    out = {
        "chain_id": chain_id,
        "axis": axis,
        "metric": metric,
        "lead": "lead",
        "lag": "lag",
        "grid": grid,
        "units": result.meta["units"],
        "units_identical": bool(result.meta["units_identical"]),
        "bucket_mismatch_days": int(result.meta["bucket_mismatch_days"]),
        "lag_range": [k_min, k_max],
        "min_weeks_required": n_min,
        "weeks_available": overlap,
        "noise_band": float(j["noise_band"]),
    }

    table_path = Path(corr_table_path)
    table_path.parent.mkdir(parents=True, exist_ok=True)

    if overlap < n_min:
        pd.DataFrame({"corr": []}).to_csv(table_path, index_label="lead超前周数")
        out.update({
            "verdict": "NO_DATA", "lag_weeks": None, "corr": None, "n": None,
            "ci": {"status": "not_estimable", "level": ci_level, "low": None, "high": None,
                   "method": CI_METHOD, "n": None, "n_eff": None, "rho1": None,
                   "selection": CI_SELECTION,
                   "status_note": f"样本不足（{overlap} < {n_min}），未做交叉相关，无区间可给"},
            "corr_table_ref": {"path": table_path.as_posix(),
                               "command": f"no xcorr: sample short（{overlap} < {n_min}）"},
            "data_ref": _data_ref(lead_raw, lag_raw, lead_ref, lag_ref),
            "reason": {
                "corr_support": None,
                "rule_support": {"file": chain_file, "items": _rule_items(chain_path, j)},
                "data_support": _data_ref(lead_raw, lag_raw, lead_ref, lag_ref),
                "alternatives": [],
                "shortfall": {"required": n_min, "actual": overlap,
                              "formula": "52(roll_z window) + 30(pair floor) + k_max",
                              "k_max": k_max},
            },
        })
        return out

    corr = xcorr(lead_z, lag_z, range(k_min, k_max + 1))
    corr_tbl = pd.DataFrame({metric: corr})
    corr_tbl.index.name = "lead超前周数"
    corr_tbl.to_csv(table_path, index_label="lead超前周数")

    verdicts = judge(corr_tbl, window, j["pass_corr"], j["noise_band"],
                     null_median=j.get("null_median"))
    v = verdicts[0]
    k_best = int(v["k_best"])

    ranked = corr.dropna().abs().sort_values(ascending=False)
    alternatives = [
        {"k": int(k), "corr": round(float(corr.loc[k]), 6),
         "n": _pairs_at(lead_z, lag_z, int(k))}
        for k in ranked.index if int(k) != k_best
    ][:2]

    data_support = _data_ref(lead_raw, lag_raw, lead_ref, lag_ref)
    n_pairs = _pairs_at(lead_z, lag_z, k_best)
    out.update({
        "verdict": v["status"],
        "lag_weeks": k_best,
        "corr": round(float(corr.loc[k_best]), 6),
        "n": n_pairs,
        "ci": _confidence(lead_z, lag_z, k_best, float(corr.loc[k_best]), ci_level),
        "corr_table_ref": {
            "path": table_path.as_posix(),
            "command": (f"xcorr(roll_z(lead), roll_z(lag), k∈[{k_min},{k_max}]) "
                        f"→ {table_path.as_posix()}"),
        },
        "data_ref": data_support,
        "reason": {
            "corr_support": {"k": k_best, "corr": round(float(corr.loc[k_best]), 6),
                             "n": n_pairs},
            "rule_support": {"file": chain_file, "items": _rule_items(chain_path, j)},
            "data_support": data_support,
            "alternatives": alternatives,
        },
    })
    return out


def _data_ref(lead: pd.Series, lag: pd.Series, lead_ref: dict, lag_ref: dict) -> dict:
    def one(s: pd.Series, ref: dict) -> dict:
        return {
            "path": ref["path"],
            "note": ref.get("note"),
            "rows": int(s.notna().sum()),
            "first": s.first_valid_index().date().isoformat(),
            "last": s.last_valid_index().date().isoformat(),
        }
    return {"lead": one(lead, lead_ref), "lag": one(lag, lag_ref)}
