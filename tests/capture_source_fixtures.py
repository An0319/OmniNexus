# -*- coding: utf-8 -*-
"""采集数据源真实 HTTP 响应，落成 tests/fixtures/sources/<id>/response.txt + meta.json。

用法：
    python tests/capture_source_fixtures.py                 # 采集全部已配置源
    python tests/capture_source_fixtures.py --only bse      # 只采集指定源

每个源只抓一次（limit=5），把真实响应原始字节原样写入 response.txt，
请求方法/URL/状态码/响应头/编码/调用参数写入 meta.json，供 tests/replay_sources.py 离线重放。
本脚本会真的访问网络；重放器不会。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
TIMELINE_DIR = ROOT / "phase0" / "timeline"
FIXTURE_ROOT = ROOT / "tests" / "fixtures" / "sources"

if str(TIMELINE_DIR) not in sys.path:
    sys.path.insert(0, str(TIMELINE_DIR))

import timeline  # noqa: E402

START = "2026-12-01"
END = "2026-12-28"
LIMIT = 5

# 每个源重放/采集共用的固定调用参数（query 为空表示不启用本地粗筛）
SOURCE_ARGS = {
    "google_news": {"query": "经济", "lang": "zh"},
    "bing_news": {"query": "economy", "lang": "zh"},
    "federal_register": {"query": "climate", "lang": "zh"},
    "clinicaltrials": {"query": "cancer", "lang": "zh"},
    "arxiv": {"query": "machine learning", "lang": "zh"},
    "yahoo_finance": {"query": "AAPL", "lang": "en"},
    "cnbc": {"query": "", "lang": "zh"},
    "eastmoney_news": {"query": "", "lang": "zh"},
    "sina_roll": {"query": "", "lang": "zh"},
    "wallstreetcn": {"query": "", "lang": "zh"},
    "kr36": {"query": "", "lang": "zh"},
    "cninfo": {"query": "", "lang": "zh"},
    "bse": {"query": "", "lang": "zh"},
}


def now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def capture_one(source_id: str) -> None:
    args = SOURCE_ARGS[source_id]
    rs = timeline.load_ruleset(args["lang"])
    start = dt.date.fromisoformat(START)
    end = dt.date.fromisoformat(END)
    recorded = []
    orig_get = requests.get
    orig_post = requests.post

    def record(method, url, kwargs, resp):
        recorded.append({"method": method, "url": str(resp.url or url), "request_url": url,
                         "status": resp.status_code, "headers": dict(resp.headers),
                         "encoding": resp.encoding, "content": resp.content,
                         "params": kwargs.get("params"), "data": kwargs.get("data")})

    def fake_get(url, **kwargs):
        resp = orig_get(url, **kwargs)
        record("GET", url, kwargs, resp)
        return resp

    def fake_post(url, **kwargs):
        resp = orig_post(url, **kwargs)
        record("POST", url, kwargs, resp)
        return resp

    requests.get = fake_get
    requests.post = fake_post
    try:
        items = timeline.FETCHERS[source_id](
            args["query"], start, end, LIMIT, cfg=rs.params(source_id)
        )
    finally:
        requests.get = orig_get
        requests.post = orig_post

    if not recorded:
        raise RuntimeError("源没有发出任何 HTTP 请求")
    out_dir = FIXTURE_ROOT / source_id
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("response*"):
        old.unlink()
    reqs_meta = []
    for idx, rec in enumerate(recorded, 1):
        body_name = "response.txt" if len(recorded) == 1 else "response_%d.txt" % idx
        (out_dir / body_name).write_bytes(rec["content"])
        meta_req = {k: rec[k] for k in ("method", "url", "request_url", "status", "headers", "encoding")}
        meta_req["body_file"] = body_name
        reqs_meta.append(meta_req)
    meta = {
        "source_id": source_id,
        "lang": args["lang"],
        "query": args["query"],
        "start": START,
        "end": END,
        "limit": LIMIT,
        "captured_at_utc": now_utc(),
        "requests": reqs_meta,
        "item_count": len(items),
    }
    (out_dir / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print("[capture] %s: %d 条 / %d 次请求 / %d 字节" % (
        source_id, len(items), len(recorded),
        sum(len(r["content"]) for r in recorded),
    ))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None, help="只采集指定源 id")
    args = ap.parse_args(argv)
    ids = sorted(SOURCE_ARGS) if not args.only else [args.only]
    failed = []
    for source_id in ids:
        try:
            capture_one(source_id)
        except Exception as exc:  # noqa: BLE001
            failed.append((source_id, type(exc).__name__, str(exc)[:200]))
            print("[capture] %s: FAIL %s: %s" % (source_id, type(exc).__name__, str(exc)[:200]))
    if failed:
        print("[capture] 失败 %d 个：%s" % (len(failed), failed))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
