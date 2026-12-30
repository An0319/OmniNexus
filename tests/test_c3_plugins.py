# -*- coding: utf-8 -*-
"""C3 清单外插件品类演练：判据/因子契约、面板契约与校验器自检。"""
from __future__ import annotations

import ast
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
for entry in (str(ROOT), str(TESTS_DIR), str(ROOT / "phase0" / "timeline")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import check_plugin_contracts as checker  # noqa: E402
import check_ruleset_samples as samples_runner  # noqa: E402
import plugin_host  # noqa: E402

VALIDATOR = TESTS_DIR / "check_plugin_contracts.py"
BAD_DIR = "tests/fixtures/plugin_contract_samples"


def run_validator(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(VALIDATOR), *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )


class TestPluginContractValidator(unittest.TestCase):
    def test_all_plugins_pass_with_r24_host_check(self):
        proc = run_validator()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        out = proc.stdout
        for name in (
            "plugins/example_judge.json",
            "plugins/example_factor.json",
            "plugins/example_panel.json",
            "plugins/example_operator_a.json",
            "plugins/example_operator_b.json",
        ):
            self.assertIn("[OK] %s" % name, out)
        self.assertIn("R24 host check ok", out)

    def test_bad_fixtures_are_rejected(self):
        cases = {
            "bad_judge.json": ["判据副本键", "解析不到"],
            "bad_factor.json": ["契约外字段", "路径不存在", "类型必须在"],
            "bad_panel.json": ["面板不得携带判定线", "min_w"],
            "bad_operator.json": [
                "$.permissions.write",
                "$.permissions.network",
                "$.command[0]",
                "$.timeout_s",
                "$.failure_policy.timeout",
            ],
        }
        for filename, needles in cases.items():
            rel = "%s/%s" % (BAD_DIR, filename)
            with self.subTest(fixture=filename):
                proc = run_validator("--plugin", rel)
                self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
                for needle in needles:
                    self.assertIn(needle, proc.stdout)
                self.assertIn("[FAIL] " + rel, proc.stdout)

    def test_r24_detector_catches_language_branch(self):
        validator = checker.Validator()
        tree = ast.parse("def judge(lang, text):\n    if lang == 'zh':\n        return ['降准']\n    return ['rate cut']\n")
        validator._check_condition_language_branch("synthetic.py", tree, "$")
        self.assertTrue(any("R24" in reason for _f, _p, reason in validator.failures))

    def test_r24_timeline_judgement_functions_are_language_free(self):
        validator = checker.Validator()
        validator._timeline_judgement_language_free("plugins/example_judge.json")
        self.assertEqual(validator.failures, [])


class TestJudgeFactorDrills(unittest.TestCase):
    def test_judge_plugin_binds_decisions_to_ruleset_items(self):
        spec, ruleset_rel, ruleset_data, rs = plugin_host.load_judge_ruleset("plugins/example_judge.json")
        self.assertEqual(spec["kind"], "judge")
        self.assertEqual(ruleset_rel, "phase0/timeline/rulesets/zh.json")
        failures, checked = samples_runner.validate_samples(rs)
        self.assertEqual(failures, [])
        self.assertGreater(checked, 0)
        provenance = plugin_host.judge_provenance("plugins/example_judge.json")
        self.assertEqual(provenance["ruleset"], ruleset_rel)
        self.assertEqual(provenance["entry"], "phase0/timeline/timeline.py:build_event")
        decisions = {item["decision"]: item for item in provenance["decisions"]}
        self.assertIn("filter_reject", decisions)
        reads = [read["path"] for read in decisions["filter_reject"]["reads"]]
        self.assertEqual(reads, ["filters[].key", "filters[].pattern", "reject_codes"])
        for decision in provenance["decisions"]:
            self.assertEqual(decision["ruleset"], ruleset_rel)
            for read in decision["reads"]:
                self.assertGreater(read["count"], 0)
        # 实际跑一条规则集正例：判定走声明绑定的规则集，不改内核
        sample = next(s for s in ruleset_data["samples"]["positive"] if s["expect"].get("is_event") is True)
        event, reason, _prov = plugin_host.evaluate_judge(
            "plugins/example_judge.json",
            samples_runner.sample_item(sample["text"]),
            samples_runner.START,
            samples_runner.END,
        )
        self.assertIsNotNone(event)
        self.assertIsNone(reason)
        self.assertEqual(event["action"], sample["expect"]["action"])

    def test_factor_plugin_examples_and_purity(self):
        results = plugin_host.run_factor_examples("plugins/example_factor.json")
        self.assertGreaterEqual(len(results), 2)
        for item in results:
            self.assertTrue(item["ok"], item)
        first = plugin_host.run_factor("plugins/example_factor.json", {"values": [1, 2, 3, 4]}, {"window": 2})
        second = plugin_host.run_factor("plugins/example_factor.json", {"values": [1, 2, 3, 4]}, {"window": 2})
        self.assertTrue(first["ok"])
        self.assertEqual(first["result"], {"values": [1.5, 2.5, 3.5], "n": 3})
        self.assertEqual(first, second)
        defaulted = plugin_host.run_factor("plugins/example_factor.json", {"values": [1, 2, 3]})
        self.assertTrue(defaulted["ok"])
        self.assertEqual(defaulted["result"], {"values": [2.0], "n": 1})
        bad = plugin_host.run_factor("plugins/example_factor.json", {"values": [1, 2, 3]}, {"window": 0})
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["error_code"], "FACTOR_ERROR")

    def test_panel_declaration_is_declarative_and_loaded_by_glob(self):
        decl = json.loads((ROOT / "plugins" / "example_panel.json").read_text(encoding="utf-8"))
        self.assertEqual(decl["kind"], "panel")
        self.assertEqual(decl["id"], "example_panel")
        self.assertIn(decl["surface"], {"home", "judgments", "any"})
        self.assertEqual(decl["content"]["type"], "list")
        loader_ts = (ROOT / "desktop" / "ui" / "src" / "layout" / "pluginPanels.ts").read_text(encoding="utf-8")
        self.assertIn("import.meta.glob('../../../../plugins/*.json'", loader_ts)


if __name__ == "__main__":
    unittest.main()
