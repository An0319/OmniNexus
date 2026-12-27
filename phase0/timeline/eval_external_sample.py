"""在任意外部样本目录上跑一次引擎评测（支持传入外部样本路径）。

与 `eval_zh_rules.py` 的区别：样本目录、items 文件、labels 文件都从命令行传入，
不写死 `zh_samples`；输出带规则集版本与三份文件的 SHA-256，便于在对外报告里
如实披露「用的是哪一版判据、哪一批样本」，并说明覆盖范围限制。

用法：
    python phase0/timeline/eval_external_sample.py --sample-dir phase0/timeline/zh_fresh_20261202
    python phase0/timeline/eval_external_sample.py --items items.json --labels labels.json --out eval.json
    python phase0/timeline/eval_external_sample.py --sample-dir 某目录 --window-start 2020-01-01 --window-end 2026-12-31

口径（与 eval_zh_rules.py 同名同义）：
- 严格三态：引擎出事件 → 是；拒绝码属「判不了」类 → 说不清；其余拒绝 → 不是。
- 二态折叠：说不清两侧都按「不是」计。【换了问题】
- 只看判了的：分母只算引擎给出「是/不是」的条目。【换了问题】
- 基准线一律按 `want != 是` 计（标注侧「说不清」并入「不是」一侧）。
- 一致率是「引擎与标注是否同格」，不是「实际准确率」；样本是否独立、是否单窗口、
  来源是否不均，必须在报告里单独披露。

退出码：0 正常；2 ID 对不上（仍会评测交集并给出提示）。
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from normalize_labels import load_labels  # noqa: E402
from timeline import build_event, load_ruleset  # noqa: E402

# 判「说不清」的拒绝码。可在命令行覆盖；覆盖后报告会原样记录用到的集合。
DEFAULT_UNDECIDABLE = (
    "insufficient_evidence",
    "missing_time",
    "out_of_window",
    "zh_carrier_unverified",
    "zh_aggregate_unverifiable",
    "zh_subject_ambiguous",
    "zh_price_quote_unverifiable",
    "zh_statement_gray",
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ruleset_sha256(path: Path) -> str:
    """规则集指纹唯一口径：git blob 字节（LF）的 SHA-256；工作区 CRLF→LF 归一后计算。"""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def load_items(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = data.get("items") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        raise SystemExit("items 文件里没有 items 数组")
    return [x for x in rows if isinstance(x, dict)]


def pick_date(item: dict) -> str:
    for key in ("published_at_utc", "pubdate", "published_raw", "date"):
        value = item.get(key)
        if value:
            return str(value)
    return ""


def to_raw(item: dict) -> dict:
    title = item.get("title", "") or ""
    excerpt = item.get("excerpt") or item.get("lead") or title
    return {
        "source_id": item.get("source_id") or "external",
        "title": title,
        "link": item.get("url") or item.get("link") or "",
        "url_kind": item.get("url_kind") or "aggregator",
        "date": pick_date(item),
        "excerpt": excerpt,
        "excerpt_kind": None,
        "source_name": item.get("source") or item.get("source_site") or "unknown",
        "fetched_at_utc": item.get("fetched_at_utc") or "",
        "subject_hint": None,
        "action_hint": None,
        "object": None,
    }


def classify(ev: dict | None, reason: str | None, undecidable: set[str]) -> str:
    if ev is not None:
        return "是"
    return "说不清" if reason in undecidable else "不是"


def run_eval(items_path: Path, labels_path: Path, ruleset_lang: str, start: dt.date, end: dt.date,
             undecidable: set[str]) -> dict:
    items = load_items(items_path)
    labels = load_labels(labels_path)
    lab = {x["id"]: x["is_event"] for x in labels["labels"]}
    rs = load_ruleset(ruleset_lang)

    rows = []
    missing_labels = []
    for it in items:
        rid = str(it.get("id", "")).strip()
        if rid not in lab:
            missing_labels.append(rid)
            continue
        ev, reason = build_event(to_raw(it), start, end, ruleset=rs)
        got = classify(ev, reason, undecidable)
        rows.append(
            {
                "id": rid,
                "title": it.get("title", ""),
                "source_id": it.get("source_id"),
                "want": lab[rid],
                "got": got,
                "reason": reason,
                "action": ev["action"] if ev else None,
                "subject": ev["subject"] if ev else None,
            }
        )

    extra_labels = sorted(set(lab) - {str(it.get("id", "")).strip() for it in items})
    rows_ids = [r["id"] for r in rows]
    n = len(rows)
    agree3 = sum(r["want"] == r["got"] for r in rows)
    base3 = sum(r["want"] != "是" for r in rows)

    fold = lambda v: "不是" if v == "说不清" else v  # noqa: E731
    agree2 = sum(fold(r["want"]) == fold(r["got"]) for r in rows)
    base2 = sum(fold(r["want"]) != "是" for r in rows)

    decided = [r for r in rows if r["got"] != "说不清"]
    agree1 = sum(r["want"] == r["got"] for r in decided)
    base1 = sum(r["want"] != "是" for r in decided)

    matrix = {
        a: {b: sum(1 for r in rows if r["want"] == a and r["got"] == b) for b in ("是", "不是", "说不清")}
        for a in ("是", "不是", "说不清")
    }

    title_only = sum(1 for it in items if not it.get("excerpt") and not it.get("lead"))

    return {
        "items_file": str(items_path),
        "items_sha256": sha256(items_path),
        "labels_file": str(labels_path),
        "labels_sha256": sha256(labels_path),
        "ruleset": ruleset_lang,
        "ruleset_version": rs.version,
        "ruleset_sha256": ruleset_sha256(HERE / "rulesets" / f"{ruleset_lang}.json"),
        "window_start": start.isoformat(),
        "window_end": end.isoformat(),
        "undecidable_codes": sorted(undecidable),
        "n": n,
        "unknown_label_values": labels["unknown_values"],
        "missing_in_labels": sorted(missing_labels),
        "extra_in_labels": extra_labels,
        "title_only_items": title_only,
        "strict_3state": {
            "agree": agree3,
            "rate": agree3 / n if n else 0.0,
            "baseline_all_no": base3 / n if n else 0.0,
        },
        "folded_2state": {
            "agree": agree2,
            "rate": agree2 / n if n else 0.0,
            "baseline_all_no": base2 / n if n else 0.0,
        },
        "decided_only": {
            "n": len(decided),
            "agree": agree1,
            "rate": agree1 / len(decided) if decided else 0.0,
            "baseline_all_no": base1 / len(decided) if decided else 0.0,
        },
        "matrix": matrix,
        "rows": rows,
    }


def summarize(result: dict, include_rows: bool) -> dict:
    out = dict(result)
    if not include_rows:
        out.pop("rows", None)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="在外部样本目录上跑一次引擎评测")
    ap.add_argument("--sample-dir", default=None, help="样本目录，默认读 items.json 与 labels.json")
    ap.add_argument("--items", default=None, help="items.json 路径；覆盖 --sample-dir")
    ap.add_argument("--labels", default=None, help="标注文件路径；覆盖 --sample-dir")
    ap.add_argument("--ruleset", default="zh", help="规则集语言，默认 zh")
    ap.add_argument("--window-start", default="2020-01-01", help="评测窗口起（含）")
    ap.add_argument("--window-end", default="2026-12-31", help="评测窗口止（含）")
    ap.add_argument("--undecidable", default=None, help="逗号分隔的「判不了」拒绝码；覆盖默认集合")
    ap.add_argument("--out", default=None, help="输出 JSON 路径；缺省只打印摘要")
    ap.add_argument("--rows", action="store_true", help="输出 JSON 时保留逐条明细")
    args = ap.parse_args()

    if args.items and args.labels:
        items_path, labels_path = Path(args.items), Path(args.labels)
    elif args.sample_dir:
        sample = Path(args.sample_dir)
        items_path = Path(args.items) if args.items else sample / "items.json"
        labels_path = Path(args.labels) if args.labels else sample / "labels.json"
    else:
        raise SystemExit("需要 --sample-dir，或同时给 --items 与 --labels")

    undecidable = (
        {x.strip() for x in args.undecidable.split(",") if x.strip()}
        if args.undecidable
        else set(DEFAULT_UNDECIDABLE)
    )
    start = dt.date.fromisoformat(args.window_start)
    end = dt.date.fromisoformat(args.window_end)

    result = run_eval(items_path, labels_path, args.ruleset, start, end, undecidable)
    payload = summarize(result, include_rows=args.rows)
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"[eval] n={result['n']} → {args.out}")

    s3, s2, s1 = result["strict_3state"], result["folded_2state"], result["decided_only"]
    print(f"[规则集] {result['ruleset']} {result['ruleset_version']} sha256={result['ruleset_sha256'][:16]}…")
    print(f"[样本]   n={result['n']} items_sha256={result['items_sha256'][:16]}…")
    print(f"[口径1 严格三态]    {s3['agree']}/{result['n']} = {s3['rate']:.4f}  "
          f"基线(全判不是)={s3['baseline_all_no']:.4f}")
    print(f"[口径2 二态折叠]    {s2['agree']}/{result['n']} = {s2['rate']:.4f}  "
          f"基线(全判不是)={s2['baseline_all_no']:.4f}  【换了问题】")
    print(f"[口径3 只看判了的]  {s1['agree']}/{s1['n']} = {s1['rate']:.4f}  "
          f"基线(全判不是)={s1['baseline_all_no']:.4f}  【换了问题】")
    print(f"[矩阵] {result['matrix']}")
    if result["title_only_items"]:
        print(f"[限制] {result['title_only_items']}/{result['n']} 条 items 无 excerpt，只能用标题评测；"
              "若标注时读过摘要，两者不可直接比。")
    if result["unknown_label_values"]:
        print(f"[提示] 标注里有无法归一的取值：{result['unknown_label_values']}", file=sys.stderr)
        return 2
    if result["missing_in_labels"] or result["extra_in_labels"]:
        print("[提示] ID 对不上：", file=sys.stderr)
        if result["missing_in_labels"]:
            print(f"  - items 有、labels 缺：{result['missing_in_labels']}", file=sys.stderr)
        if result["extra_in_labels"]:
            print(f"  - labels 有、items 无：{result['extra_in_labels']}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
