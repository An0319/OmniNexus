# -*- coding: utf-8 -*-
"""生成「现状卡」可直接粘贴的数字片段。

只读仓库文件并打印到标准输出，**不写任何文件**。
每个数字都标来源 ``文件:行``；算不出来的项打印「未核到 + 缺什么」，不估不编。

用法：
    python tools/gen_status_card.py
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TIMELINE = ROOT / "phase0" / "timeline"
ROADMAP = ROOT / "ROADMAP.md"
EVENT_DEF = TIMELINE / "event_definition_zh.md"
FROZEN = TIMELINE / "frozen_issues.md"
RULESET = TIMELINE / "rulesets" / "zh.json"
NOT_FOUND = "未核到"


def read_text(path):
    return path.read_text(encoding="utf-8", errors="ignore")


def rel(path):
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def line_of(path, needle, start=1):
    """返回 needle 首次出现的行号；找不到返回 None。"""
    try:
        for i, line in enumerate(read_text(path).splitlines(), 1):
            if i >= start and needle in line:
                return i
    except OSError:
        return None
    return None


def src(path, line):
    return f"{rel(path)}:{line}" if line else rel(path)


def load_items(path):
    data = json.loads(read_text(path))
    if isinstance(data, list):
        return data
    for key in ("items", "labels", "data"):
        if isinstance(data.get(key), list):
            return data[key]
    return []


def load_labels(path):
    """把 labels_*.json / items 形式的标注读成 {id: is_event}。"""
    data = json.loads(read_text(path))
    rows = None
    if isinstance(data, list):
        rows = data
    else:
        for key in ("labels", "items", "annotations", "data"):
            if isinstance(data.get(key), list):
                rows = data[key]
                break
    if rows is None:
        raise ValueError("标注文件格式不识别")
    return {row["id"]: row.get("is_event") for row in rows if "id" in row}


def batch_names():
    return [d for d in sorted(TIMELINE.glob("zh_*")) if d.is_dir()]


def collect_batches():
    rows = []
    for directory in batch_names():
        manifest = directory / "manifest.json"
        if not manifest.exists():
            rows.append({"name": directory.name, "n": None, "state": "无 manifest",
                         "labels": [], "source": rel(directory), "manifest": manifest})
            continue
        try:
            data = json.loads(read_text(manifest))
        except (OSError, ValueError):
            rows.append({"name": directory.name, "n": None, "state": "manifest 解析失败",
                         "labels": [], "source": rel(manifest), "manifest": manifest})
            continue
        n = data.get("items_count")
        actual = None
        items_path = directory / "items.json"
        if items_path.exists():
            try:
                actual = len(load_items(items_path))
            except (OSError, ValueError):
                actual = None
        if n is None:
            n = actual
        status = data.get("sample_status") or {}
        state = status.get("state") or status.get("status")
        if not state:
            state = "regression_only" if data.get("regression_only_since") else "未标注"
        restriction = bool(data.get("usage_restriction") or status.get("usage_restriction"))
        labels = sorted(p.name for p in directory.glob("labels_*.json"))
        count_line = line_of(manifest, '"items_count"') or line_of(manifest, '"items"')
        rows.append({
            "name": directory.name,
            "n": n,
            "actual": actual,
            "state": state,
            "restriction": restriction,
            "labels": labels,
            "source": src(manifest, count_line),
            "manifest": manifest,
            "consumed": "consumed" in str(state),
        })
    return rows


def section_exit(batches):
    print("### 1. 出口达成条数")
    print()
    print(f"> 链条定义：`ROADMAP.md` §2.2（{src(ROADMAP, line_of(ROADMAP, '### 2.2 出口判据'))}）。")
    print()
    print("| 环节 | 判定 | 判定依据 |")
    print("|---|---|---|")
    statuses = []

    # 前置①：规则集版本与文档一致，但仍有未决的判据/实现缺口
    try:
        rules_data = json.loads(read_text(RULESET))
        rules_version = rules_data.get("version", "未标注")
        rules_line = line_of(RULESET, '"version"')
        doc_versions = re.findall(r"rules_v2-zh\.(\d+)", read_text(EVENT_DEF))
        doc_latest = max(int(v) for v in doc_versions) if doc_versions else None
        doc_line = None
        if doc_latest is not None:
            doc_line = line_of(EVENT_DEF, f"rules_v2-zh.{doc_latest}")
        frozen_rows = []
        for i, line in enumerate(read_text(FROZEN).splitlines(), 1):
            if re.match(r"\|\s*F\d+\s*\|", line) and ("只登记" in line or "待分池" in line):
                frozen_rows.append((re.match(r"\|\s*(F\d+)", line).group(1), i))
        version_match = doc_latest is not None and rules_version == f"rules_v2-zh.{doc_latest}"
        if version_match and frozen_rows:
            verdict = "未满足"
            detail = (f"版本一致（`{rules_version}`，{src(RULESET, rules_line)}；"
                      f"文档最新引用 {src(EVENT_DEF, doc_line)}），"
                      f"但 `frozen_issues.md` 仍有 {len(frozen_rows)} 条未决登记"
                      f"（{frozen_rows[0][0]} {src(FROZEN, frozen_rows[0][1])} 起）")
        elif version_match:
            verdict = "满足"
            detail = f"版本一致（{src(RULESET, rules_line)}）且无未决冻结条目"
        else:
            verdict = NOT_FOUND
            detail = "缺：规则集版本或文档版本引用无法解析"
    except (OSError, ValueError) as exc:
        verdict = NOT_FOUND
        detail = f"缺：规则集或判据文档不可读（{exc}）"
    statuses.append(verdict)
    print(f"| 前置① 判据冻结且文档=代码 | {verdict} | {detail} |")

    # 前置②：是否存在未被使用、未被标注、无用途限制的新样本
    try:
        eligible = [b for b in batches
                    if b["n"] and not b.get("consumed") and not b["labels"]
                    and not b.get("restriction")]
        if eligible:
            verdict = "满足"
            detail = "；".join(f"{b['name']}（{b['n']} 条，{b['source']}）" for b in eligible)
        else:
            verdict = "未满足"
            consumed = [f"{b['name']}={b['state']}" for b in batches]
            detail = ("无合格新样本（各批状态来源见第 2 节）：" + "；".join(consumed))
    except Exception as exc:  # noqa: BLE001 - 缺数据时只报未核到
        verdict = NOT_FOUND
        detail = f"缺：批次状态不可读（{exc}）"
    statuses.append(verdict)
    print(f"| 前置② 一份新的独立样本 | {verdict} | {detail} |")

    # 前置③：是否有引擎在冻结判据上跑过新样本的逐条结果
    try:
        engine_evidence = []
        engine_flag_src = "无批次"
        for b in batches:
            if not b["manifest"].exists():
                continue
            data = json.loads(read_text(b["manifest"]))
            if data.get("engine_results_included") is True:
                engine_evidence.append(rel(b["manifest"]))
        if batches:
            first_manifest = batches[0]["manifest"]
            engine_flag_src = src(
                first_manifest, line_of(first_manifest, "engine_results_included"))
        result_files = [p for b in batches
                        for p in b["manifest"].parent.glob("*result*.json")]
        if engine_evidence or result_files:
            verdict = "已核到"
            detail = "引擎结果文件：" + "；".join(engine_evidence or [rel(p) for p in result_files])
        else:
            verdict = NOT_FOUND
            detail = ("缺：引擎在新样本上的逐条结果文件；"
                      f"各批 manifest 均 `engine_results_included=false`（{engine_flag_src}）")
    except Exception as exc:  # noqa: BLE001
        verdict = NOT_FOUND
        detail = f"缺：引擎结果不可查（{exc}）"
    statuses.append(verdict)
    print(f"| 前置③ 冻结判据在新样本上跑一次 | {verdict} | {detail} |")

    # 第一关：双人标注一致率 ≥ 90%（只能对前置②合格的新样本生效）
    try:
        eligible = [b for b in batches
                    if b["n"] and not b.get("consumed") and not b["labels"]
                    and not b.get("restriction")]
        if eligible:
            verdict = NOT_FOUND
            detail = ("缺：合格新样本尚无成对标注文件（"
                      + "；".join(f"{b['name']} {b['n']} 条" for b in eligible) + "）")
        else:
            verdict = "未满足"
            detail = "无合格新样本可承载第一关（各批状态见第 2 节）"
    except Exception as exc:  # noqa: BLE001
        verdict = NOT_FOUND
        detail = f"缺：标注文件不可读（{exc}）"
    statuses.append(verdict)
    print(f"| 第一关 双人标注一致率 ≥ 90% | {verdict} | {detail} |")

    # 第二关：引擎准确率 > 「全判不是」基线
    try:
        row_line = None
        parsed = None
        for i, line in enumerate(read_text(EVENT_DEF).splitlines(), 1):
            if "口径1 严格三态" in line and "全判" in line:
                match = re.search(
                    r"(\d+)/(\d+)\s*=\s*([\d.]+)%.*?(\d+)/(\d+)\s*=\s*([\d.]+)%", line)
                if match:
                    parsed = tuple(match.groups())
                    row_line = i
                    break
        if parsed is None:
            verdict = NOT_FOUND
            detail = "缺：`event_definition_zh.md` 中「口径1 严格三态」的引擎准确率与基线记录"
        else:
            eng_hit, eng_n, eng_pct, base_hit, base_n, base_pct = parsed
            labels_a = load_labels(TIMELINE / "zh_samples" / "labels_a.json")
            labels_path = TIMELINE / "zh_samples" / "labels_a.json"
            labels_src = src(labels_path, line_of(labels_path, '"labels"'))
            calc_n = len(labels_a)
            calc_base = sum(1 for v in labels_a.values() if v != "是")
            calc_base_pct = calc_base / calc_n * 100
            diff = float(eng_pct) - calc_base_pct
            verdict = "未满足" if float(eng_pct) <= calc_base_pct else "已核到"
            detail = (f"仅开发集有记录：引擎 {eng_hit}/{eng_n} = {eng_pct}%"
                      f"（{src(EVENT_DEF, row_line)}）；"
                      f"基线按 `want != 是` 从 labels_a.json 计 {calc_base}/{calc_n} = "
                      f"{calc_base_pct:.2f}%（{labels_src}）；"
                      f"差值 {diff:+.2f}pp（计算值）；新样本无逐条引擎结果")
    except Exception as exc:  # noqa: BLE001
        verdict = NOT_FOUND
        detail = f"缺：准确率或标注不可读（{exc}）"
    statuses.append(verdict)
    print(f"| 第二关 引擎超过「全判不是」基线 | {verdict} | {detail} |")
    print()

    passed = statuses.count("满足")
    failed = statuses.count("未满足")
    missing = statuses.count(NOT_FOUND)
    print(f"合计：**{passed}/5 满足**（未满足 {failed} 项，未核到 {missing} 项；由本表逐项计数）。")
    print()


def section_batches(batches):
    print("### 2. 样本批次与条数")
    print()
    print("| 批次目录 | 条数 | 状态 | 标注文件 | 依据 |")
    print("|---|---:|---|---|---|")
    for b in batches:
        n = b["n"] if b["n"] is not None else NOT_FOUND
        note = ""
        if b.get("actual") is not None and b["n"] is not None and b["actual"] != b["n"]:
            note = f"（items.json 实际 {b['actual']}）"
        labels = "、".join(b["labels"]) or "无"
        print(f"| `{b['name']}` | {n}{note} | {b['state']} | {labels} | {b['source']} |")
    total = sum(b["n"] for b in batches if isinstance(b["n"], int))
    print()
    print(f"合计 {len(batches)} 批、{total} 条（由本表各批 manifest 逐项计数，来源见上表）。")
    print()


def section_accuracy():
    print("### 3. 引擎准确率与「全判不是」基线")
    print()
    try:
        parsed = None
        row_line = None
        for i, line in enumerate(read_text(EVENT_DEF).splitlines(), 1):
            if "口径1 严格三态" in line and "全判" in line:
                match = re.search(
                    r"(\d+)/(\d+)\s*=\s*([\d.]+)%.*?(\d+)/(\d+)\s*=\s*([\d.]+)%", line)
                if match:
                    parsed = tuple(match.groups())
                    row_line = i
                    break
        if parsed is None:
            print(f"{NOT_FOUND}：缺 `event_definition_zh.md` 中「口径1 严格三态」的记录。")
            print()
            return
        eng_hit, eng_n, eng_pct, base_hit, base_n, base_pct = parsed
        labels_path = TIMELINE / "zh_samples" / "labels_a.json"
        labels_a = load_labels(labels_path)
        n = len(labels_a)
        calc_base = sum(1 for v in labels_a.values() if v != "是")
        calc_pct = calc_base / n * 100
        diff = float(eng_pct) - calc_pct
        labels_src = src(labels_path, line_of(labels_path, '"labels"'))
        print("| 批次 | 引擎准确率 | 全判不是基线 | 差值 | 来源 |")
        print("|---|---|---|---|---|")
        print(f"| `zh_samples`（80 条开发集） | {eng_hit}/{eng_n} = {eng_pct}% | "
              f"{calc_base}/{n} = {calc_pct:.2f}% | {diff:+.2f}pp | "
              f"准确率 {src(EVENT_DEF, row_line)}；基线按 `want != 是` 逐条计数 {labels_src} |")
        print()
        print(f"- 文档同表记录的基线为 {base_hit}/{base_n} = {base_pct}%（{src(EVENT_DEF, row_line)}），"
              f"与脚本从 labels_a.json 逐条计数所得 {calc_base}/{n} = {calc_pct:.2f}% "
              f"{'一致' if calc_base == int(base_hit) and n == int(base_n) else '不一致'}。")
        print("- 该批为开发集，`zh_samples/README.md` 已封存/降级为回归集，数字不可对外（"
              f"{src(TIMELINE / 'zh_samples' / 'README.md', line_of(TIMELINE / 'zh_samples' / 'README.md', '封存'))}）。")
        print("- 其余批次：缺逐条引擎结果文件，准确率与基线均未核到；"
              f"`{src(ROADMAP, line_of(ROADMAP, '准确率 43.48%'))}` 仅有 92 批的文字读数，无原始数据。")
    except Exception as exc:  # noqa: BLE001
        print(f"{NOT_FOUND}：缺引擎准确率或标注数据（{exc}）。")
    print()


def main():
    try:
        batches = collect_batches()
    except Exception as exc:  # noqa: BLE001
        print(f"{NOT_FOUND}：批次目录不可读（{exc}）")
        return 0

    print("<!-- 由 tools/gen_status_card.py 生成：仅打印到标准输出，未改写任何文件 -->")
    print()
    print("## 现状数字（脚本生成预览，未写文件）")
    print()
    print("> 每个数字后标来源 `文件:行`；取不到数据的项写「未核到」并说明缺什么。")
    print()
    try:
        section_exit(batches)
    except Exception as exc:  # noqa: BLE001
        print(f"### 1. 出口达成条数\n\n{NOT_FOUND}：{exc}\n")
    try:
        section_batches(batches)
    except Exception as exc:  # noqa: BLE001
        print(f"### 2. 样本批次与条数\n\n{NOT_FOUND}：{exc}\n")
    try:
        section_accuracy()
    except Exception as exc:  # noqa: BLE001
        print(f"### 3. 引擎准确率与基线\n\n{NOT_FOUND}：{exc}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
