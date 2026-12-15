# -*- coding: utf-8 -*-
"""omninexus.trace_check 的缺字段拒绝器：形状、交叉规则与文件真伪。

判据 owner：`docs/留痕字段.md` 第 4 节（交叉规则 1–6）与第 8.2 节（拒绝码表）。
本文件按码逐条构造反例，断言「缺任一项即拒收、不是 warning」；另用 A4-2 的真实样例
`data/trace_sample.json` 作回归，确认裁决后的文件口径（rows / first / last 数文件自身）
与该样例 261 / 260 行一致。
"""
from __future__ import annotations

import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from omninexus.trace_check import (REJECT_CODES, TOP_FIELDS, TraceRejected,
                                   assert_trace, check_file, check_trace, main)

REPO = Path(__file__).resolve().parents[1]
SAMPLE = REPO / "data" / "trace_sample.json"


class TraceCheckTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "data").mkdir()
        (self.root / "chains").mkdir()
        self.data_path = "data/lead.csv"
        self.rule_path = "chains/fixture.yaml"
        (self.root / self.data_path).write_text(
            ",paper_count\n2021-01-04,1.0\n2021-01-11,2.0\n2021-01-18,3.0\n",
            encoding="utf-8")
        (self.root / self.rule_path).write_text(
            "chain_id: fixture\njudgement:\n  pass_corr: 0.3\n", encoding="utf-8")
        self.trace = {
            "data": [{
                "role": "lead", "path": self.data_path, "rows": 3,
                "first": "2021-01-04", "last": "2021-01-18",
                "note": "取用列 paper_count",
            }],
            "fingerprint": [
                {"path": self.data_path, "sha256": self._sha(self.data_path)},
                {"path": self.rule_path, "sha256": self._sha(self.rule_path)},
            ],
            "params": {"k": 1, "window_weeks": 52},
            "rules": [{"id": "judgement.pass_corr", "file": self.rule_path,
                       "line": 3, "value": 0.3}],
            "run_at": "2026-12-15T02:00:30+09:00",
        }

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _sha(self, rel: str) -> str:
        return hashlib.sha256((self.root / rel).read_bytes()).hexdigest()

    def codes(self, trace) -> list[str]:
        found = [f["code"] for f in check_trace(trace, root=self.root)]
        for code in found:
            self.assertIn(code, REJECT_CODES, f"拒绝码 {code} 未登记进码表")
        return found

    def broken(self) -> dict:
        return copy.deepcopy(self.trace)

    # —— 基线：齐了就该过 ——

    def test_valid_trace_passes(self) -> None:
        self.assertEqual(check_trace(self.trace, root=self.root), [])
        self.assertIs(assert_trace(self.trace, root=self.root), self.trace)

    def test_empty_findings_means_no_rejection(self) -> None:
        self.assertEqual(self.codes(self.trace), [])

    # —— TRACE-101 / 102 / 103：顶层五字段 ——

    def test_missing_each_top_field_is_rejected(self) -> None:
        for field in TOP_FIELDS:
            with self.subTest(field=field):
                trace = self.broken()
                trace.pop(field)
                self.assertIn("TRACE-101", self.codes(trace))

    def test_top_level_not_object(self) -> None:
        self.assertIn("TRACE-101", self.codes(["data"]))

    def test_wrong_top_type(self) -> None:
        trace = self.broken()
        trace["data"] = {"role": "lead"}
        self.assertIn("TRACE-102", self.codes(trace))
        trace = self.broken()
        trace["params"] = ["k", 1]
        self.assertIn("TRACE-102", self.codes(trace))

    def test_empty_collections_are_rejected(self) -> None:
        for field in ("data", "fingerprint", "rules"):
            with self.subTest(field=field):
                trace = self.broken()
                trace[field] = []
                self.assertIn("TRACE-103", self.codes(trace))
        trace = self.broken()
        trace["params"] = {}
        self.assertIn("TRACE-103", self.codes(trace))

    # —— TRACE-111 / 112 / 113：data 行与文件 ——

    def test_data_row_missing_each_key(self) -> None:
        for key in ("role", "path", "rows", "first", "last"):
            with self.subTest(key=key):
                trace = self.broken()
                trace["data"][0].pop(key)
                self.assertIn("TRACE-111", self.codes(trace))

    def test_data_row_bad_values(self) -> None:
        cases = {
            "rows 负数": ("rows", -1),
            "rows 布尔": ("rows", True),
            "rows 字符串": ("rows", "3"),
            "first 非日期": ("first", "2021/01/04"),
            "first 非真实日期": ("first", "2021-02-30"),
            "role 空串": ("role", ""),
        }
        for name, (key, value) in cases.items():
            with self.subTest(case=name):
                trace = self.broken()
                trace["data"][0][key] = value
                self.assertIn("TRACE-111", self.codes(trace))

    def test_first_after_last(self) -> None:
        trace = self.broken()
        trace["data"][0]["first"], trace["data"][0]["last"] = "2021-01-18", "2021-01-04"
        self.assertIn("TRACE-111", self.codes(trace))

    def test_rows_and_dates_must_equal_file_itself(self) -> None:
        """第 8.4 节裁决：rows / first / last 数文件自身，不数参与结论的那部分。"""
        cases = {"rows": 2, "first": "2021-01-11", "last": "2021-01-11"}
        for key, value in cases.items():
            with self.subTest(key=key):
                trace = self.broken()
                trace["data"][0][key] = value
                self.assertIn("TRACE-112", self.codes(trace))

    def test_data_file_missing(self) -> None:
        trace = self.broken()
        trace["data"][0]["path"] = "data/none.csv"
        self.assertIn("TRACE-113", self.codes(trace))

    def test_data_path_outside_root(self) -> None:
        trace = self.broken()
        trace["data"][0]["path"] = str(self.root.resolve() / "data" / "lead.csv")
        self.assertIn("TRACE-113", self.codes(trace))
        trace = self.broken()
        trace["data"][0]["path"] = "../outside.csv"
        self.assertIn("TRACE-113", self.codes(trace))

    def test_data_file_without_date_index(self) -> None:
        (self.root / "data" / "plain.csv").write_text("a,b\n1,2\n3,4\n", encoding="utf-8")
        trace = self.broken()
        trace["data"][0]["path"] = "data/plain.csv"
        trace["fingerprint"][0]["path"] = "data/plain.csv"
        trace["fingerprint"][0]["sha256"] = self._sha("data/plain.csv")
        self.assertIn("TRACE-113", self.codes(trace))

    # —— TRACE-121 / 122 / 123 / 124：指纹 ——

    def test_fingerprint_shape(self) -> None:
        for bad in ("待补", "", "ABC" + "0" * 61, "0" * 63):
            with self.subTest(sha256=bad):
                trace = self.broken()
                trace["fingerprint"][0]["sha256"] = bad
                self.assertIn("TRACE-121", self.codes(trace))
        trace = self.broken()
        trace["fingerprint"][0].pop("sha256")
        self.assertIn("TRACE-121", self.codes(trace))

    def test_fingerprint_must_cover_data_and_rules(self) -> None:
        trace = self.broken()
        trace["fingerprint"] = [trace["fingerprint"][0]]
        codes = self.codes(trace)
        self.assertIn("TRACE-122", codes)

    def test_fingerprint_duplicate_path(self) -> None:
        trace = self.broken()
        trace["fingerprint"].append(copy.deepcopy(trace["fingerprint"][0]))
        self.assertIn("TRACE-123", self.codes(trace))

    def test_fingerprint_bytes_mismatch(self) -> None:
        trace = self.broken()
        trace["fingerprint"][0]["sha256"] = self._sha(self.rule_path)
        self.assertIn("TRACE-124", self.codes(trace))

    def test_fingerprint_file_missing(self) -> None:
        trace = self.broken()
        trace["fingerprint"].append({"path": "data/ghost.csv", "sha256": "0" * 64})
        self.assertIn("TRACE-124", self.codes(trace))

    # —— TRACE-131 / 132：规则指针 ——

    def test_rules_row_missing_each_key(self) -> None:
        for key in ("id", "file", "line"):
            with self.subTest(key=key):
                trace = self.broken()
                trace["rules"][0].pop(key)
                self.assertIn("TRACE-131", self.codes(trace))

    def test_rule_line_bad_values(self) -> None:
        for bad in (0, -1, 1.5, "3", True):
            with self.subTest(line=bad):
                trace = self.broken()
                trace["rules"][0]["line"] = bad
                self.assertIn("TRACE-131", self.codes(trace))

    def test_rule_file_missing_or_line_out_of_range(self) -> None:
        trace = self.broken()
        trace["rules"][0]["file"] = "chains/none.yaml"
        self.assertIn("TRACE-132", self.codes(trace))
        trace = self.broken()
        trace["rules"][0]["line"] = 99
        self.assertIn("TRACE-132", self.codes(trace))

    # —— TRACE-141：运行时刻 ——

    def test_run_at_must_carry_offset(self) -> None:
        for bad in ("2026-12-15T02:00:30", "2026-12-15T02:00:30+0900",
                    "2026-12-15 02:00:30", 1712345678):
            with self.subTest(run_at=bad):
                trace = self.broken()
                trace["run_at"] = bad
                self.assertIn("TRACE-141", self.codes(trace))

    def test_run_at_offset_forms_accepted(self) -> None:
        for good in ("2026-12-15T02:00:30+09:00", "2026-12-14T17:00:30Z"):
            with self.subTest(run_at=good):
                trace = self.broken()
                trace["run_at"] = good
                self.assertEqual(self.codes(trace), [])

    # —— 拒绝器行为与真实样例 ——

    def test_assert_trace_raises_with_codes(self) -> None:
        trace = self.broken()
        trace.pop("run_at")
        with self.assertRaises(TraceRejected) as ctx:
            assert_trace(trace, root=self.root)
        self.assertIn("TRACE-101", ctx.exception.codes)

    def test_real_sample_passes_after_adjudication(self) -> None:
        """A4-2 样例按文件口径 261 / 260 行，拒绝器必须放行（样例数字不改）。"""
        self.assertEqual(check_file(SAMPLE, root=REPO), [])
        trace = json.loads(SAMPLE.read_text(encoding="utf-8"))
        rows = {d["path"]: d["rows"] for d in trace["data"]}
        self.assertEqual(rows["phase0/output/openalex_weekly.csv"], 261)
        self.assertEqual(rows["phase0/output/sector_weekly.csv"], 260)

    def test_cli_exit_codes(self) -> None:
        self.assertEqual(main([str(SAMPLE)]), 0)
        self.assertEqual(main([]), 2)
        bad = self.root / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        self.assertEqual(main([str(bad)]), 1)


if __name__ == "__main__":
    unittest.main()
