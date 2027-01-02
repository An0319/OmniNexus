# -*- coding: utf-8 -*-
"""C6-2 / C6-3 演练：AI 操作员只读任务、失败闭合与换操作员不改内核。"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from omninexus import ai_operator  # noqa: E402
from phase0.timeline import plugin_state  # noqa: E402

TARGET = "data/align_check.csv"
TASK = {
    "task_id": "c3-readonly-stats",
    "op": "file_stats",
    "path": TARGET,
    "read_only": True,
}
OPERATOR_A = "plugins/example_operator_a.json"
OPERATOR_B = "plugins/example_operator_b.json"
FIXTURE_OPS = "tests/fixtures/operator_samples"


class TestAiOperatorDrill(unittest.TestCase):
    def test_swap_operator_returns_same_task_result(self):
        result_a = ai_operator.run_task(OPERATOR_A, TASK)
        result_b = ai_operator.run_task(OPERATOR_B, TASK)
        self.assertTrue(result_a["ok"], result_a)
        self.assertTrue(result_b["ok"], result_b)
        self.assertEqual(result_a["operator_id"], "example_operator_a")
        self.assertEqual(result_b["operator_id"], "example_operator_b")
        self.assertEqual(result_a["task_id"], TASK["task_id"])
        self.assertEqual(result_a["result"], result_b["result"])
        raw = (ROOT / TARGET).read_bytes()
        expected_lines = raw.count(b"\n") + (1 if raw and not raw.endswith(b"\n") else 0)
        self.assertEqual(result_a["result"]["bytes"], len(raw))
        self.assertEqual(result_a["result"]["lines"], expected_lines)
        self.assertEqual(result_a["result"]["sha256"], hashlib.sha256(raw).hexdigest())

    def test_read_only_permission_is_enforced_before_spawn(self):
        cases = [
            {key: value for key, value in TASK.items() if key != "read_only"},
            {**TASK, "read_only": False},
            {**TASK, "write": True},
            {**TASK, "network": True},
            {**TASK, "path": "phase0/timeline/rulesets/zh.json"},
            {**TASK, "path": "../outside.txt"},
        ]
        for task in cases:
            with self.subTest(task=task):
                result = ai_operator.run_task(OPERATOR_A, task)
                self.assertFalse(result["ok"])
                self.assertEqual(result["error_code"], "OP_PERMISSION_DENIED")
                self.assertEqual(result["operator_id"], "example_operator_a")

    def test_load_failures_are_fail_closed(self):
        missing = ai_operator.run_task("plugins/no_such_operator.json", TASK)
        self.assertFalse(missing["ok"])
        self.assertEqual(missing["error_code"], "OP_LOAD")
        bad = ai_operator.run_task("tests/fixtures/plugin_contract_samples/bad_operator.json", TASK)
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["error_code"], "OP_LOAD")

    def test_protocol_and_state_table_are_enforced(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            state_path = tmp_dir / "plugin-state.json"
            decl = json.loads((ROOT / OPERATOR_A).read_text(encoding="utf-8"))
            bad_protocol = dict(decl, protocol="mnx-plugin/0")
            bad_path = tmp_dir / "example_operator_a.json"
            bad_path.write_text(json.dumps(bad_protocol, ensure_ascii=False), encoding="utf-8")
            rejected = ai_operator.run_task(bad_path, TASK, state_path=state_path)
            self.assertFalse(rejected["ok"])
            self.assertEqual(rejected["error_code"], plugin_state.PLUGIN_PROTOCOL_UNSUPPORTED)
            plugin_state.set_plugin_enabled("example_operator_a", False, state_path)
            disabled = ai_operator.run_task(OPERATOR_A, TASK, state_path=state_path)
            self.assertFalse(disabled["ok"])
            self.assertEqual(disabled["error_code"], plugin_state.PLUGIN_DISABLED)
            other = ai_operator.run_task(OPERATOR_B, TASK, state_path=state_path)
            self.assertTrue(other["ok"], other)

    def test_runtime_failure_policies(self):
        bad_exit = ai_operator.run_task(FIXTURE_OPS + "/op_bad_exit.json", TASK)
        self.assertFalse(bad_exit["ok"])
        self.assertEqual(bad_exit["error_code"], "OP_NONZERO_EXIT")
        self.assertIn("3", bad_exit["message"])

        bad_json = ai_operator.run_task(FIXTURE_OPS + "/op_bad_json.json", TASK)
        self.assertFalse(bad_json["ok"])
        self.assertEqual(bad_json["error_code"], "OP_INVALID_JSON")

        bad_output = ai_operator.run_task(FIXTURE_OPS + "/op_bad_output.json", TASK)
        self.assertFalse(bad_output["ok"])
        self.assertEqual(bad_output["error_code"], "OP_BAD_OUTPUT")

        slow = ai_operator.run_task(FIXTURE_OPS + "/op_slow.json", TASK)
        self.assertFalse(slow["ok"])
        self.assertEqual(slow["error_code"], "OP_TIMEOUT")

    def test_cli_swap_uses_same_core(self):
        outputs = []
        for operator in (OPERATOR_A, OPERATOR_B):
            proc = subprocess.run(
                [
                    sys.executable, "-m", "omninexus.ai_operator",
                    "--operator", operator,
                    "--task", json.dumps(TASK, ensure_ascii=False),
                ],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=60,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            outputs.append(json.loads(proc.stdout))
        self.assertEqual(outputs[0]["result"], outputs[1]["result"])
        self.assertNotEqual(outputs[0]["operator_id"], outputs[1]["operator_id"])


if __name__ == "__main__":
    unittest.main()
