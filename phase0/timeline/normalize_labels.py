"""标签格式归一：把不同批次的标注文件读成同一种结构。

背景：现有标注文件有两套外壳——
- `labels_a.json` / `labels_c.json` / `labels_d.json` / `labels_e.json`：顶层 `labels`
- `labels_f.json` / `labels_g.json` / `labels_h.json`：顶层 `items`
字段也可能写成 `is_event` / `event` / `isEvent`。本脚本只做格式归一与取值校验，
不修改原文件，不产生任何引擎判定，也不补写时间。

用法：
    python phase0/timeline/normalize_labels.py --labels phase0/timeline/zh_fresh_20261201/labels_g.json
    python phase0/timeline/normalize_labels.py --labels labels_g.json --items items.json --out normalized.json
    python phase0/timeline/normalize_labels.py --labels labels_g.json --items items.json --strict

退出码：0 正常；2 严格模式下发现校验问题（缺 ID、重复 ID、未知取值）。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ALLOWED = ("是", "不是", "说不清")

# 只做同义归并，不猜语义：无法归一的取值按原样保留并计入 unknown，交人工处理。
VALUE_ALIASES = {
    "是": {"是", "算", "yes", "y", "true", "1", "event", "events"},
    "不是": {"不是", "不算", "否", "no", "n", "false", "0", "not_an_event", "none"},
    "说不清": {"说不清", "判不了", "不确定", "未知", "unsure", "unknown", "?"},
}


def norm_value(raw) -> str:
    if raw is None:
        return ""
    text = str(raw).strip().strip("。．.；;，, ")
    for canonical, aliases in VALUE_ALIASES.items():
        if text in aliases or text.lower() in aliases:
            return canonical
    return text


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def extract_rows(data) -> list[dict]:
    if isinstance(data, list):
        return data
    if not isinstance(data, dict):
        raise SystemExit("标注文件顶层既不是对象也不是数组")
    for key in ("labels", "items", "data", "rows"):
        rows = data.get(key)
        if isinstance(rows, list):
            return rows
    raise SystemExit("标注文件里没有 labels / items / data / rows 数组")


def extract_meta(data: dict) -> dict:
    if not isinstance(data, dict):
        return {}
    meta = {}
    for src, dst in (
        ("labeler", "labeler"),
        ("annotator", "labeler"),
        ("batch", "batch"),
        ("target_sha256_items_json", "target_sha256_items_json"),
        ("labeled_at_utc", "labeled_at_utc"),
        ("allowed_values", "allowed_values"),
        ("notes", "notes"),
    ):
        if src in data:
            meta[dst] = data[src]
    return meta


def load_labels(path: Path) -> dict:
    data = load_json(path)
    rows = extract_rows(data)
    labels = []
    unknowns = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        rid = str(row.get("id", "")).strip()
        raw_value = row.get("is_event", row.get("event", row.get("isEvent")))
        value = norm_value(raw_value)
        if value not in ALLOWED:
            unknowns.append({"id": rid, "raw": raw_value, "normalized": value})
        labels.append(
            {
                "id": rid,
                "is_event": value if value in ALLOWED else None,
                "is_event_raw": raw_value,
                "reason": (row.get("reason") or "").strip(),
            }
        )
    ids = [x["id"] for x in labels]
    duplicates = sorted({i for i, c in Counter(ids).items() if c > 1})
    return {
        "source_file": str(path),
        "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "meta": extract_meta(data),
        "counts": dict(Counter(x["is_event"] or "未知" for x in labels)),
        "duplicate_ids": duplicates,
        "unknown_values": unknowns,
        "labels": labels,
    }


def load_item_ids(path: Path) -> tuple[list[str], dict]:
    data = load_json(path)
    rows = data.get("items") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        raise SystemExit("items 文件里没有 items 数组")
    ids = [str(x.get("id", "")).strip() for x in rows if isinstance(x, dict)]
    return ids, {
        "source_file": str(path),
        "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "count": len(ids),
    }


def normalize(labels_path: Path, items_path: Path | None = None) -> dict:
    result = load_labels(labels_path)
    if items_path is not None:
        item_ids, item_meta = load_item_ids(items_path)
        label_ids = [x["id"] for x in result["labels"]]
        result["items"] = item_meta
        result["missing_in_labels"] = sorted(set(item_ids) - set(label_ids))
        result["extra_in_labels"] = sorted(set(label_ids) - set(item_ids))
        declared = result["meta"].get("target_sha256_items_json")
        result["items_sha256_matches_declared"] = (
            None if not declared else declared == item_meta["source_sha256"]
        )
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description="标签格式归一（只读原文件，不判定）")
    ap.add_argument("--labels", required=True, help="标注文件路径")
    ap.add_argument("--items", default=None, help="可选：同批 items.json，用于核对 ID 覆盖与哈希")
    ap.add_argument("--out", default=None, help="输出 JSON 路径；缺省打印到屏幕")
    ap.add_argument("--strict", action="store_true", help="有校验问题时返回非 0")
    args = ap.parse_args()

    result = normalize(Path(args.labels), Path(args.items) if args.items else None)
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"[normalize] {len(result['labels'])} 条 → {args.out}")
    else:
        print(text, end="")

    problems = []
    if result["duplicate_ids"]:
        problems.append(f"重复 ID：{result['duplicate_ids']}")
    if result["unknown_values"]:
        problems.append(f"未知取值：{result['unknown_values']}")
    if result.get("missing_in_labels"):
        problems.append(f"items 有、labels 缺：{result['missing_in_labels']}")
    if result.get("extra_in_labels"):
        problems.append(f"labels 有、items 无：{result['extra_in_labels']}")
    if problems:
        print("[normalize] 校验问题：", file=sys.stderr)
        for p in problems:
            print(f"  - {p}", file=sys.stderr)
        return 2 if args.strict else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
