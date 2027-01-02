# -*- coding: utf-8 -*-
"""数据源取数回归锁：离线重放 tests/fixtures/sources/<id>/response.*，产出/比对真实时间戳快照。

用法：
    python tests/replay_sources.py                 # 重放全部源，与 snapshot.json 逐字节比对
    python tests/replay_sources.py --only bse      # 只重放指定源
    python tests/replay_sources.py --write         # 用当前代码重写唯一基准 snapshot.json（带真实 fetched_at_utc，可直接供链重放）

约定：
- 重放器 monkeypatch requests.get/post，读 fixture 的原始响应字节，绝不发真实网络请求；
- fetched_at_utc 冻结为 fixture meta.json 的 captured_at_utc（真实 ISO8601 UTC 抓取时刻）；
  快照必须带真实抓取时间，占位符使快照不可重放；
- snapshot.json 是唯一基准：既作本脚本的逐字节比对基准，也作链测试
  （timeline.py --replay）的输入；
- 默认模式对每个源重放两次，两次输出必须逐字节一致（幂等），且等于 snapshot.json；
- 健康度声明（fixture 的 meta.json 必填 health 字段）：
  * 正常源写 {"min_items": N}：重放条数必须 >= N，否则 FAIL（防止「锁住 0 条坏行为」）；
  * 已知坏源写 {"known_broken": true, "reason": "..."}：输出显式 [WARN] known_broken，
    不计为通过，也不冒充绿灯；快照仍须逐字节一致以锁住解析行为。
  缺少 health 声明按 FAIL 处理。

退出码：0 无失败（known_broken 只计警告、单独列出）；1 快照不一致、重放不一致、
健康度不足或缺少 health 声明；2 fixture 缺失/损坏。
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


class FixtureMissing(Exception):
    pass


def _make_response(meta_req: dict, body: bytes) -> requests.Response:
    resp = requests.Response()
    resp.status_code = int(meta_req["status"])
    resp._content = body
    resp.headers = requests.structures.CaseInsensitiveDict(meta_req.get("headers") or {})
    resp.encoding = meta_req.get("encoding")
    resp.url = meta_req.get("url") or meta_req.get("request_url") or ""
    return resp


def _check_fetched_at_utc(items: list[dict], source_id: str) -> None:
    for idx, item in enumerate(items):
        value = item.get("fetched_at_utc")
        if not isinstance(value, str) or timeline.parse_date(value) is None:
            raise ValueError(
                "%s 第 %d 条 fetched_at_utc 不是可解析的真实 UTC 时间：%r"
                % (source_id, idx + 1, value)
            )


def _snapshot_text(items: list[dict]) -> str:
    return json.dumps(items, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def _load_fixture(source_id: str):
    d = FIXTURE_ROOT / source_id
    meta_path = d / "meta.json"
    if not meta_path.exists():
        raise FixtureMissing("缺少 fixture：%s" % meta_path)
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    responses = []
    for req in meta.get("requests") or []:
        body_path = d / req["body_file"]
        if not body_path.exists():
            raise FixtureMissing("缺少响应体：%s" % body_path)
        responses.append((req, body_path.read_bytes()))
    if not responses:
        raise FixtureMissing("meta.json 没有 requests：%s" % meta_path)
    return meta, responses


def replay_once(source_id: str) -> str:
    meta, responses = _load_fixture(source_id)
    captured_at = meta.get("captured_at_utc")
    if not isinstance(captured_at, str) or timeline.parse_date(captured_at) is None:
        raise FixtureMissing("fixture meta.json 缺少合法 captured_at_utc：%s" % source_id)
    queue = list(responses)
    calls = []
    orig_get = requests.get
    orig_post = requests.post
    orig_now_utc = timeline.now_utc

    def take(method):
        if not queue:
            raise AssertionError("重放期间出现 fixture 之外的额外请求：%s" % method)
        meta_req, body = queue.pop(0)
        if meta_req.get("method") != method:
            raise AssertionError(
                "请求方法不一致：fixture=%s 实际=%s" % (meta_req.get("method"), method)
            )
        calls.append(method)
        return _make_response(meta_req, body)

    def fake_get(url, **kwargs):
        return take("GET")

    def fake_post(url, **kwargs):
        return take("POST")

    requests.get = fake_get
    requests.post = fake_post
    timeline.now_utc = lambda: captured_at
    try:
        rs = timeline.load_ruleset(meta["lang"])
        items = timeline.FETCHERS[source_id](
            meta["query"],
            dt.date.fromisoformat(meta["start"]),
            dt.date.fromisoformat(meta["end"]),
            int(meta["limit"]),
            cfg=rs.params(source_id),
        )
    finally:
        requests.get = orig_get
        requests.post = orig_post
        timeline.now_utc = orig_now_utc
    if queue:
        raise AssertionError("fixture 中有 %d 个响应未被请求" % len(queue))
    _check_fetched_at_utc(items, source_id)
    return _snapshot_text(items)


def _check_health(source_id: str, meta: dict, count: int) -> tuple[str, str]:
    """按 meta.json 的 health 声明判定重放条数是否健康，返回 (verdict, message)。"""
    health = meta.get("health")
    if not isinstance(health, dict):
        return "fail", "meta.json 缺少 health 健康度声明（需 min_items 或 known_broken+reason）"
    if health.get("known_broken") is True:
        reason = health.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            return "fail", "health.known_broken=true 但缺少非空 reason"
        return "warn", "WARN known_broken — %s（重放 %d 条，仅离线夹具，不代表源存活）" % (reason.strip(), count)
    min_items = health.get("min_items")
    if isinstance(min_items, bool) or not isinstance(min_items, int) or min_items <= 0:
        return "fail", "health 既未标 known_broken，也缺少正整数 min_items"
    if count < min_items:
        return "fail", "健康度不足：声明 min_items=%d，实际输出 %d 条（源可能已漂移或失效）" % (min_items, count)
    return "ok", "健康度 min_items=%d 通过（实际 %d 条）" % (min_items, count)


def _first_diff(a: str, b: str) -> str:
    al = a.splitlines()
    bl = b.splitlines()
    for i in range(max(len(al), len(bl))):
        x = al[i] if i < len(al) else "<EOF>"
        y = bl[i] if i < len(bl) else "<EOF>"
        if x != y:
            return "第 %d 行：基准=%r 实际=%r" % (i + 1, x[:160], y[:160])
    return "长度不同"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None)
    ap.add_argument("--write", action="store_true", help="重写唯一基准 snapshot.json（带真实 fetched_at_utc）")
    args = ap.parse_args(argv)

    if args.only:
        ids = [args.only]
    else:
        ids = sorted(p.name for p in FIXTURE_ROOT.iterdir() if p.is_dir()) if FIXTURE_ROOT.is_dir() else []
    if not ids:
        print("[replay] 没有 fixture：%s" % FIXTURE_ROOT)
        return 2

    failed = 0
    passed = 0
    warned = 0
    for source_id in ids:
        try:
            first = replay_once(source_id)
            second = replay_once(source_id)
        except FixtureMissing as exc:
            print("[replay] %s: FAIL fixture 缺失：%s" % (source_id, exc))
            failed += 1
            continue
        except Exception as exc:  # noqa: BLE001
            print("[replay] %s: FAIL 重放异常 %s: %s" % (source_id, type(exc).__name__, exc))
            failed += 1
            continue
        if first != second:
            print("[replay] %s: FAIL 两次重放不一致（%s）" % (source_id, _first_diff(first, second)))
            failed += 1
            continue
        meta_path = FIXTURE_ROOT / source_id / "meta.json"
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            print("[replay] %s: FAIL 读取 meta.json 失败 %s: %s" % (source_id, type(exc).__name__, exc))
            failed += 1
            continue
        count = len(json.loads(first))
        snap_path = FIXTURE_ROOT / source_id / "snapshot.json"
        if args.write:
            snap_path.write_text(first, encoding="utf-8")
            verdict, msg = _check_health(source_id, meta, count)
            if verdict == "fail":
                failed += 1
                print("[replay] %s: FAIL 写入基准 %d 条，但%s" % (source_id, count, msg))
            elif verdict == "warn":
                warned += 1
                print("[replay] %s: 写入基准 %d 条（幂等）；%s" % (source_id, count, msg))
            else:
                passed += 1
                print("[replay] %s: 写入基准 %d 条（幂等）；%s" % (source_id, count, msg))
            continue
        if not snap_path.exists():
            print("[replay] %s: FAIL 缺少基准快照 %s" % (source_id, snap_path))
            failed += 1
            continue
        baseline = snap_path.read_text(encoding="utf-8")
        if first != baseline:
            print("[replay] %s: FAIL 与基准不一致（%s）" % (source_id, _first_diff(baseline, first)))
            failed += 1
            continue
        verdict, msg = _check_health(source_id, meta, count)
        if verdict == "ok":
            passed += 1
            print("[replay] %s: OK %d 条，%s，与基准逐字节一致，重放两次一致" % (source_id, count, msg))
        elif verdict == "warn":
            warned += 1
            print("[replay] %s: %s，与基准逐字节一致，重放两次一致" % (source_id, msg))
        else:
            failed += 1
            print("[replay] %s: FAIL %s（快照一致但不算通过）" % (source_id, msg))

    if failed:
        print("[replay] 失败 %d 个源；通过 %d 个；known_broken 警告 %d 个" % (failed, passed, warned))
        return 1
    if warned:
        print("[replay] 无失败：通过 %d 个，WARN known_broken %d 个（警告不计为通过）" % (passed, warned))
        return 0
    print("[replay] 全部 %d 个源通过" % len(ids))
    return 0


if __name__ == "__main__":
    sys.exit(main())
