# -*- coding: utf-8 -*-
"""执行规则集里的正反例样本（rulesets/<lang>.json 的 samples 段）。

用法：
    python tests/check_ruleset_samples.py
    python tests/check_ruleset_samples.py --ruleset path/to/ruleset.json

每条样本按固定的判定输入跑 build_event，逐项核对 samples.expect：
- is_event：是否产出事件（true / false）；
- code：未产出事件时的拒绝码；
- action：产出事件时的动作名；
- subject：产出事件时的主体名。

退出码：0 全部一致；1 有样本与期望不符；2 规则集或样本格式错误。
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TIMELINE_DIR = ROOT / "phase0" / "timeline"
if str(TIMELINE_DIR) not in sys.path:
    sys.path.insert(0, str(TIMELINE_DIR))

from timeline import Ruleset, build_event  # noqa: E402

SAMPLE_DATE = "2026-11-28T10:00:00Z"
SAMPLE_FETCHED_AT = "2026-11-28T10:00:01Z"
START = dt.date(2026, 11, 27)
END = dt.date(2026, 11, 28)
EXPECT_KEYS = {"is_event", "code", "action", "subject"}


def sample_item(text: str) -> dict:
    return {
        "title": text,
        "link": "https://example.com/ruleset-sample",
        "url_kind": "publisher",
        "date": SAMPLE_DATE,
        "excerpt": text,
        "source_name": "ruleset_sample",
        "fetched_at_utc": SAMPLE_FETCHED_AT,
    }


def verdict_for_sample(sample: dict, rs: Ruleset) -> dict:
    text = sample.get("text")
    if not isinstance(text, str) or not text:
        raise ValueError(f"样本缺少有效 text：{sample!r}")
    ev, reason = build_event(sample_item(text), START, END, ruleset=rs)
    return {
        "is_event": ev is not None,
        "code": reason,
        "action": ev["action"] if ev else None,
        "subject": ev["subject"] if ev else None,
    }


def validate_samples(rs: Ruleset, samples: dict | None = None) -> tuple[list[str], int]:
    """返回 (失败描述列表, 已检查样本数)。样本与 expect 不符即记一条失败。"""
    cfg = rs.samples if samples is None else samples
    failures: list[str] = []
    checked = 0
    for kind in ("positive", "negative"):
        for idx, sample in enumerate(cfg.get(kind) or [], 1):
            if not isinstance(sample, dict):
                raise ValueError(f"{kind} 第 {idx} 条不是对象：{sample!r}")
            expect = sample.get("expect")
            if not isinstance(expect, dict) or not expect:
                raise ValueError(f"{kind} 第 {idx} 条缺少 expect：{sample!r}")
            unknown = set(expect) - EXPECT_KEYS
            if unknown:
                raise ValueError(
                    f"{kind} 第 {idx} 条 expect 含未知字段 {sorted(unknown)}：{sample.get('text')!r}"
                )
            got = verdict_for_sample(sample, rs)
            checked += 1
            mismatches = []
            for key, want in expect.items():
                actual = got[key]
                if actual != want:
                    mismatches.append(f"{key}: want={want!r} got={actual!r}")
            if mismatches:
                label = f"{kind}[{idx}] {sample.get('text')!r}"
                failures.append(f"{label} :: " + "; ".join(mismatches))
    if checked == 0:
        raise ValueError("规则集 samples 为空，没有可执行的正反例")
    return failures, checked


def load_ruleset_file(path: Path) -> Ruleset:
    return Ruleset(json.loads(path.read_text(encoding="utf-8")))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="执行规则集 samples 正反例断言")
    parser.add_argument("--ruleset", default=None, help="规则集 JSON 路径；默认 rulesets/zh.json")
    args = parser.parse_args(argv)
    path = Path(args.ruleset) if args.ruleset else TIMELINE_DIR / "rulesets" / "zh.json"
    try:
        rs = load_ruleset_file(path)
        failures, checked = validate_samples(rs)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"[ERROR] {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    if failures:
        for item in failures:
            print(f"[FAIL] {item}")
        print(f"\n{len(failures)}/{checked} 条样本与 expect 不符")
        return 1
    print(f"[OK] {checked} 条样本全部与 expect 一致（{path.name}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
