# -*- coding: utf-8 -*-
"""BYOD verifier: compare a local document against stored hashes, then recompute.

It never writes to the repository and never fetches from the network.
Usage:
  python phase0/timeline/byod_verify.py --dataset <items.json> --id <id> --input <file>
  type file | python phase0/timeline/byod_verify.py --dataset <items.json> --id <id>
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from timeline import build_event, load_ruleset  # noqa: E402
from canonical_text import canonicalize_text  # noqa: E402

START, END = dt.date(2020, 1, 1), dt.date(2026, 12, 31)
UNDEC = {"insufficient_evidence", "missing_time", "out_of_window", "zh_carrier_unverified"}


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def load_item(dataset: str, item_id: str) -> dict:
    data = json.loads(Path(dataset).read_text(encoding="utf-8"))
    items = data["items"] if isinstance(data, dict) else data
    for it in items:
        if it.get("id") == item_id:
            return it
    raise SystemExit("id not found: %s" % item_id)


def main() -> int:
    ap = argparse.ArgumentParser(description="BYOD verifier (local only, no network, no writes)")
    ap.add_argument("--dataset", required=True, help="one of the sanitized items.json files")
    ap.add_argument("--id", required=True, help="item id")
    ap.add_argument("--input", help="local text file; omit to read stdin")
    args = ap.parse_args()

    it = load_item(args.dataset, args.id)
    if "excerpt_raw_sha256" in it:
        prefix = "excerpt"
    elif "lead_raw_sha256" in it:
        prefix = "lead"
    else:
        print(json.dumps({"status": "no_hash", "id": args.id,
                          "message": "no BYOD hash fields for this item"}, ensure_ascii=False))
        return 0

    raw_bytes = Path(args.input).read_bytes() if args.input else sys.stdin.buffer.read()
    raw_hex = sha256(raw_bytes)
    text = None
    match = None
    if raw_hex == it.get(prefix + "_raw_sha256"):
        match = "raw"
        text = raw_bytes.decode("utf-8", errors="replace")
    else:
        cand = canonicalize_text(raw_bytes.decode("utf-8", errors="replace"))
        if sha256(cand.encode("utf-8")) == it.get(prefix + "_norm_sha256"):
            match = "norm"
            text = cand
        else:
            print(json.dumps({"status": "drift", "id": args.id,
                              "message": "源站内容已漂移"}, ensure_ascii=False))
            return 2

    raw = {
        "source_id": "byod", "title": it.get("title", ""), "link": it.get("url", ""),
        "url_kind": "aggregator", "date": it.get("pubdate") or it.get("date") or "",
        "excerpt": text, "excerpt_kind": None,
        "source_name": it.get("source_site") or it.get("source_name") or "unknown",
        "fetched_at_utc": it.get("fetched_at_utc") or "",
        "subject_hint": None, "action_hint": None, "object": None,
    }
    ev, reason = build_event(raw, START, END, ruleset=load_ruleset("zh"))
    got = "是" if ev is not None else ("说不清" if reason in UNDEC else "不是")
    print(json.dumps({
        "status": "match", "match": match, "id": args.id, "got": got, "reason": reason,
        "action": ev["action"] if ev else None,
        "subject": ev["subject"] if ev else None,
        "value": ev.get("value") if ev else None,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
