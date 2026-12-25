# -*- coding: utf-8 -*-
"""omninexus.cite_check 的结论→指针检查器：三种指针与阻塞式判定。

G1-1 完成判据（`docs/清单-动态行动清单-项目拆分.md`）：拿一份只有论断没有指针的结论能报错，
补齐后通过；单测覆盖三种指针。本文件按拒绝码逐条构造反例，并在一份真实 `git init` 的临时仓库里
核对「文件是否真的入过库」，避免用假集合把入库判定测成空转。
"""
from __future__ import annotations

import copy
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from omninexus.cite_check import (POINTER_KINDS, REJECT_CODES, CiteRejected,
                                  assert_claims, check_claims, check_file, main)

REPO = Path(__file__).resolve().parents[1]


def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, timeout=60)


@unittest.skipUnless(shutil.which("git"), "本机没有 git，入库判定无法实跑")
class CiteCheckTest(unittest.TestCase):
    """临时仓库：两份文件入库（data/lead.csv、omninexus/engine.py），一份文件故意不入库。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmp.name)
        (cls.root / "data").mkdir()
        (cls.root / "omninexus").mkdir()
        (cls.root / "notes").mkdir()
        (cls.root / "data" / "lead.csv").write_text(
            ",paper_count\n2021-01-04,1.0\n2021-01-11,2.0\n2021-01-18,3.0\n", encoding="utf-8")
        (cls.root / "omninexus" / "engine.py").write_text(
            "# -*- coding: utf-8 -*-\ndef judge(corr):\n    return corr > 0\n", encoding="utf-8")
        (cls.root / "notes" / "private.md").write_text("# 未入库\n", encoding="utf-8")
        cls.have_git = shutil.which("git") is not None
        if cls.have_git:
            _git(cls.root, "init", "-q")
            _git(cls.root, "add", "--", "data/lead.csv", "omninexus/engine.py")
            _git(cls.root, "-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid",
                 "commit", "-q", "--no-verify", "-m", "fixture")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def setUp(self) -> None:
        self.doc = {
            "claims": [{
                "id": "C1",
                "text": "峰值滞后 k=7",
                "pointers": [
                    {"kind": "file", "path": "omninexus/engine.py", "line": 2},
                    {"kind": "fingerprint", "path": "data/lead.csv",
                     "sha256": self._sha("data/lead.csv")},
                    {"kind": "command", "cmd": "python -m unittest tests.test_transmit",
                     "exit_code": 0},
                ],
            }],
        }

    def _sha(self, rel: str) -> str:
        return hashlib.sha256((self.root / rel).read_bytes()).hexdigest()

    def codes(self, doc, **kwargs) -> list[str]:
        found = [f["code"] for f in check_claims(doc, root=self.root, **kwargs)]
        for code in found:
            self.assertIn(code, REJECT_CODES, f"拒绝码 {code} 未登记进码表")
        return found

    def broken(self) -> dict:
        return copy.deepcopy(self.doc)

    # —— 基线：三种指针齐了就该过 ——

    def test_three_pointer_kinds_pass(self) -> None:
        self.assertEqual(self.codes(self.doc), [])
        self.assertIs(assert_claims(self.doc, root=self.root), self.doc)
        self.assertEqual(POINTER_KINDS, ("file", "fingerprint", "command"))

    def test_each_kind_alone_passes(self) -> None:
        for kind in POINTER_KINDS:
            with self.subTest(kind=kind):
                doc = self.broken()
                doc["claims"][0]["pointers"] = [
                    copy.deepcopy(self.doc["claims"][0]["pointers"][POINTER_KINDS.index(kind)])]
                self.assertEqual(self.codes(doc), [])

    # —— 核心判据：只有论断没有指针必须报错，补齐后通过 ——

    def test_claim_without_pointers_is_rejected(self) -> None:
        doc = {"claims": [{"id": "C1", "text": "这条只有论断，没有指针"}]}
        self.assertIn("CITE-104", self.codes(doc))
        doc["claims"][0]["pointers"] = [
            {"kind": "file", "path": "omninexus/engine.py", "line": 2}]
        self.assertEqual(self.codes(doc), [])

    def test_empty_pointers_is_rejected(self) -> None:
        doc = self.broken()
        doc["claims"][0]["pointers"] = []
        self.assertIn("CITE-104", self.codes(doc))

    # —— CITE-101 / 102 / 103：顶层与 claim 形状 ——

    def test_top_level_shape(self) -> None:
        self.assertIn("CITE-101", self.codes(["claims"]))
        self.assertIn("CITE-101", self.codes({"claim": []}))
        self.assertIn("CITE-101", self.codes({"claims": {"id": "C1"}}))
        self.assertIn("CITE-102", self.codes({"claims": []}))

    def test_claim_row_shape(self) -> None:
        for key in ("id", "text"):
            with self.subTest(key=key):
                doc = self.broken()
                doc["claims"][0].pop(key)
                self.assertIn("CITE-103", self.codes(doc))
        for key, value in {"id": "", "text": "  ", "id": 1, "text": None}.items():
            with self.subTest(key=key, value=value):
                doc = self.broken()
                doc["claims"][0][key] = value
                self.assertIn("CITE-103", self.codes(doc))
        doc = self.broken()
        doc["claims"][0]["pointers"] = {"kind": "file"}
        self.assertIn("CITE-103", self.codes(doc))
        doc = {"claims": ["C1"]}
        self.assertIn("CITE-103", self.codes(doc))

    # —— CITE-141：指针本身不合法 ——

    def test_pointer_shape(self) -> None:
        for bad in ("omninexus/engine.py", {"path": "omninexus/engine.py"},
                    {"kind": "line", "path": "x"}):
            with self.subTest(pointer=bad):
                doc = self.broken()
                doc["claims"][0]["pointers"] = [bad]
                self.assertIn("CITE-141", self.codes(doc))

    # —— CITE-111 / 112 / 113 / 114 / 115：file 指针 ——

    def test_file_pointer_shape(self) -> None:
        for key in ("path", "line"):
            with self.subTest(key=key):
                doc = self.broken()
                doc["claims"][0]["pointers"] = [{"kind": "file", "path": "omninexus/engine.py",
                                                 "line": 1}]
                doc["claims"][0]["pointers"][0].pop(key)
                self.assertIn("CITE-111", self.codes(doc))
        for bad in (0, -1, 1.5, "2", True):
            with self.subTest(line=bad):
                doc = self.broken()
                doc["claims"][0]["pointers"] = [{"kind": "file", "path": "omninexus/engine.py",
                                                 "line": bad}]
                self.assertIn("CITE-111", self.codes(doc))
        doc = self.broken()
        doc["claims"][0]["pointers"] = [{"kind": "file", "path": "", "line": 1}]
        self.assertIn("CITE-111", self.codes(doc))

    def test_file_pointer_unreadable(self) -> None:
        cases = {
            "不存在": "omninexus/ghost.py",
            "绝对路径": str(self.root.resolve() / "omninexus" / "engine.py"),
            "越出仓库根": "../outside.py",
            "指向目录": "omninexus",
        }
        for name, path in cases.items():
            with self.subTest(case=name):
                doc = self.broken()
                doc["claims"][0]["pointers"] = [{"kind": "file", "path": path, "line": 1}]
                self.assertIn("CITE-112", self.codes(doc))

    def test_file_pointer_line_out_of_range(self) -> None:
        doc = self.broken()
        doc["claims"][0]["pointers"] = [{"kind": "file", "path": "omninexus/engine.py",
                                         "line": 99}]
        self.assertIn("CITE-113", self.codes(doc))

    def test_file_pointer_must_be_tracked(self) -> None:
        doc = self.broken()
        doc["claims"][0]["pointers"] = [{"kind": "file", "path": "notes/private.md", "line": 1}]
        self.assertIn("CITE-114", self.codes(doc))

    def test_unknown_tracking_rejects(self) -> None:
        """没有 HEAD 的目录（非 git 仓库）：失败即拒收，不放行。"""
        with tempfile.TemporaryDirectory() as lonely:
            root = Path(lonely)
            (root / "a.py").write_text("x = 1\n", encoding="utf-8")
            doc = {"claims": [{"id": "C1", "text": "x", "pointers": [
                {"kind": "file", "path": "a.py", "line": 1}]}]}
            self.assertIn("CITE-115",
                          [f["code"] for f in check_claims(doc, root=root)])

    # —— CITE-121 / 122 / 123：fingerprint 指针 ——

    def test_fingerprint_shape(self) -> None:
        for bad in ("待补", "", "ABC" + "0" * 61, "0" * 63, "0" * 65):
            with self.subTest(sha256=bad):
                doc = self.broken()
                doc["claims"][0]["pointers"] = [{"kind": "fingerprint", "path": "data/lead.csv",
                                                 "sha256": bad}]
                self.assertIn("CITE-121", self.codes(doc))
        doc = self.broken()
        doc["claims"][0]["pointers"] = [{"kind": "fingerprint", "path": "data/lead.csv"}]
        self.assertIn("CITE-121", self.codes(doc))

    def test_fingerprint_unreadable(self) -> None:
        doc = self.broken()
        doc["claims"][0]["pointers"] = [{"kind": "fingerprint", "path": "data/ghost.csv",
                                         "sha256": "0" * 64}]
        self.assertIn("CITE-122", self.codes(doc))

    def test_fingerprint_bytes_mismatch(self) -> None:
        doc = self.broken()
        doc["claims"][0]["pointers"] = [{"kind": "fingerprint", "path": "data/lead.csv",
                                         "sha256": self._sha("omninexus/engine.py")}]
        self.assertIn("CITE-123", self.codes(doc))

    def test_fingerprint_must_be_tracked(self) -> None:
        doc = self.broken()
        doc["claims"][0]["pointers"] = [{"kind": "fingerprint", "path": "notes/private.md",
                                         "sha256": self._sha("notes/private.md")}]
        self.assertIn("CITE-114", self.codes(doc))

    # —— CITE-131 / 132：command 指针 ——

    def test_command_shape(self) -> None:
        for key in ("cmd", "exit_code"):
            with self.subTest(key=key):
                doc = self.broken()
                doc["claims"][0]["pointers"] = [{"kind": "command", "cmd": "pytest -q",
                                                 "exit_code": 0}]
                doc["claims"][0]["pointers"][0].pop(key)
                self.assertIn("CITE-131", self.codes(doc))
        for bad in ("", 1):
            with self.subTest(cmd=bad):
                doc = self.broken()
                doc["claims"][0]["pointers"] = [{"kind": "command", "cmd": bad, "exit_code": 0}]
                self.assertIn("CITE-131", self.codes(doc))
        for bad in ("0", 0.0, True, None):
            with self.subTest(exit_code=bad):
                doc = self.broken()
                doc["claims"][0]["pointers"] = [{"kind": "command", "cmd": "pytest -q",
                                                 "exit_code": bad}]
                self.assertIn("CITE-131", self.codes(doc))

    def test_command_nonzero_exit_code_is_rejected(self) -> None:
        doc = self.broken()
        doc["claims"][0]["pointers"] = [{"kind": "command", "cmd": "pytest -q", "exit_code": 1}]
        self.assertIn("CITE-132", self.codes(doc))

    # —— 拒绝器行为、CLI 与真实仓库回归 ——

    def test_assert_claims_raises_with_codes(self) -> None:
        doc = {"claims": [{"id": "C1", "text": "只有论断"}]}
        with self.assertRaises(CiteRejected) as ctx:
            assert_claims(doc, root=self.root)
        self.assertIn("CITE-104", ctx.exception.codes)

    def test_cli_exit_codes(self) -> None:
        good = self.root / "good.json"
        good.write_text(json.dumps({"claims": [{"id": "C1", "text": "拒绝器只认五种顶层字段",
                                                "pointers": [
                                                    {"kind": "file",
                                                     "path": "omninexus/trace_check.py",
                                                     "line": 30}]}]},
                                   ensure_ascii=False), encoding="utf-8")
        self.assertEqual(main([str(good)]), 0)
        bad = self.root / "bad.json"
        bad.write_text(json.dumps({"claims": [{"id": "C1", "text": "只有论断"}]},
                                  ensure_ascii=False), encoding="utf-8")
        self.assertEqual(main([str(bad)]), 1)
        broken_json = self.root / "broken.json"
        broken_json.write_text("{not json", encoding="utf-8")
        self.assertEqual(main([str(broken_json)]), 1)
        self.assertEqual(main([]), 2)

    def test_real_repo_pointer_passes(self) -> None:
        """真实仓库：指向已入库的代码行 + 已入库文件的指纹，必须放行。"""
        sample = REPO / "data" / "trace_sample.json"
        doc = {"claims": [{
            "id": "C1", "text": "拒绝器只认五种顶层字段",
            "pointers": [
                {"kind": "file", "path": "omninexus/trace_check.py", "line": 30},
                {"kind": "fingerprint", "path": "data/trace_sample.json",
                 "sha256": hashlib.sha256(sample.read_bytes()).hexdigest()},
                {"kind": "command", "cmd": "python -m unittest tests.test_trace_check",
                 "exit_code": 0},
            ]}]}
        self.assertEqual(check_claims(doc, root=REPO), [])

    def test_real_repo_unversioned_doc_is_rejected(self) -> None:
        """`docs/` 被 `.gitignore` 排除：拿它当指针必须被拒（约定二）。"""
        doc = {"claims": [{"id": "C1", "text": "口径见正本", "pointers": [
            {"kind": "file", "path": "docs/留痕字段.md", "line": 1}]}]}
        self.assertIn("CITE-114", [f["code"] for f in check_claims(doc, root=REPO)])


if __name__ == "__main__":
    unittest.main()
