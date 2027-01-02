# -*- coding: utf-8 -*-
"""C3 清单外插件品类演练：判据/因子契约、面板契约与校验器自检。"""
from __future__ import annotations

import ast
import json
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
for entry in (str(ROOT), str(TESTS_DIR), str(ROOT / "phase0" / "timeline")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import check_plugin_contracts as checker  # noqa: E402
import check_ruleset_samples as samples_runner  # noqa: E402
import plugin_host  # noqa: E402
from omninexus import plugin_state  # noqa: E402
import timeline  # noqa: E402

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
            "bad_protocol_judge.json": ["$.protocol", "PLUGIN_PROTOCOL_UNSUPPORTED"],
            "bad_missing_required.json": ["$.ruleset", "缺少必填字段"],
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


class TestPluginProtocolStateIsolation(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.state_path = Path(self._tmp.name) / "plugin-state.json"

    def tearDown(self):
        self._tmp.cleanup()

    def test_bad_fixtures_are_blocked_or_isolated_whole_chain_still_ok(self):
        run = plugin_host.PluginRun(state_path=self.state_path, timeout_s=2.0)
        protocol = run.gate("%s/bad_protocol_judge.json" % BAD_DIR, "judge")
        self.assertFalse(protocol["ok"])
        self.assertEqual(protocol["error_code"], plugin_state.PLUGIN_PROTOCOL_UNSUPPORTED)
        missing = run.gate("%s/bad_missing_required.json" % BAD_DIR, "judge")
        self.assertFalse(missing["ok"])
        self.assertEqual(missing["error_code"], plugin_state.PLUGIN_CONTRACT_INVALID)
        runtime = run.run_factor("%s/bad_runtime_factor.json" % BAD_DIR, {"values": [1, 2, 3]}, {"window": 2})
        self.assertFalse(runtime["ok"])
        self.assertEqual(runtime["error_code"], plugin_state.PLUGIN_RUNTIME_ERROR)
        rejects_before = len(run.rejects)
        retried = run.run_factor("%s/bad_runtime_factor.json" % BAD_DIR, {"values": [1, 2, 3]}, {"window": 2})
        self.assertTrue(retried.get("skipped"))
        self.assertEqual(len(run.rejects), rejects_before)
        good_factor = run.run_factor("plugins/example_factor.json", {"values": [1, 2, 3, 4]}, {"window": 2})
        self.assertTrue(good_factor["ok"], good_factor)
        sample = next(
            s for s in json.loads((ROOT / "phase0" / "timeline" / "rulesets" / "zh.json").read_text(encoding="utf-8"))["samples"]["positive"]
            if s["expect"].get("is_event") is True
        )
        good_judge = run.run_judge(
            "plugins/example_judge.json",
            samples_runner.sample_item(sample["text"]),
            samples_runner.START,
            samples_runner.END,
        )
        self.assertTrue(good_judge["ok"], good_judge)
        good_panel = run.run_panel("plugins/example_panel.json")
        self.assertTrue(good_panel["ok"], good_panel)
        result = run.result()
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["plugins"]["bad_protocol_judge"]["status"], "failed")
        self.assertEqual(result["plugins"]["bad_missing_required"]["status"], "failed")
        self.assertEqual(result["plugins"]["bad_runtime_factor"]["status"], "failed")
        self.assertEqual(result["plugins"]["example_factor"]["status"], "ok")
        self.assertEqual(result["plugins"]["example_judge"]["status"], "ok")
        for reject in result["rejects"]:
            self.assertTrue(reject["plugin_id"])
            self.assertTrue(reject["message"])
        self.assertTrue(any(r["plugin_id"] == "bad_protocol_judge" and r["error_code"] == plugin_state.PLUGIN_PROTOCOL_UNSUPPORTED for r in result["rejects"]))
        self.assertTrue(any(r["plugin_id"] == "bad_missing_required" and r["error_code"] == plugin_state.PLUGIN_CONTRACT_INVALID for r in result["rejects"]))
        self.assertTrue(any(r["plugin_id"] == "bad_runtime_factor" and r["error_code"] == plugin_state.PLUGIN_RUNTIME_ERROR for r in result["rejects"]))

    def test_timeout_is_isolated_with_default_written_in_contract(self):
        with unittest.mock.patch.object(
            plugin_host, "_load_factor_module",
            return_value=lambda inputs, params: time.sleep(0.5),
        ):
            out = plugin_host.run_factor(
                "plugins/example_factor.json", {"values": [1, 2, 3]}, {"window": 2},
                timeout_s=0.05, state_path=self.state_path,
            )
        self.assertFalse(out["ok"])
        self.assertEqual(out["error_code"], plugin_state.PLUGIN_TIMEOUT)
        contract = (ROOT / "contracts" / "plugin_judge_factor.md").read_text(encoding="utf-8")
        self.assertIn(str(plugin_state.DEFAULT_CALL_TIMEOUT_S), contract)

    def test_disable_builtin_plugin_removes_capability_and_keeps_others(self):
        plugin_state.set_plugin_enabled("example_factor", False, self.state_path)
        disabled = plugin_host.run_factor(
            "plugins/example_factor.json", {"values": [1, 2, 3]}, {"window": 2},
            state_path=self.state_path,
        )
        self.assertFalse(disabled["ok"])
        self.assertEqual(disabled["error_code"], plugin_state.PLUGIN_DISABLED)
        good_judge = plugin_host.load_plugin("plugins/example_judge.json", state_path=self.state_path)
        self.assertEqual(good_judge[0]["id"], "example_judge")
        plugin_state.set_plugin_enabled("cninfo", False, self.state_path)
        metas, errors = timeline.source_meta_registry(state_path=self.state_path)
        self.assertNotIn("cninfo", metas)
        self.assertIn("bse", metas)
        self.assertEqual(errors, {})
        registry, _errors = timeline.load_source_registry(state_path=self.state_path)
        self.assertNotIn("cninfo", registry)
        self.assertIn("bse", registry)
        listed = timeline.list_sources(state_path=self.state_path)
        self.assertNotIn("cninfo", [row["id"] for row in listed])
        self.assertIn("bse", [row["id"] for row in listed])

    def test_source_protocol_gate_isolates_bad_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            src_dir = Path(tmp)
            good = json.loads((ROOT / "phase0" / "timeline" / "sources" / "bse.json").read_text(encoding="utf-8"))
            (src_dir / "bse.json").write_text(json.dumps(good, ensure_ascii=False), encoding="utf-8")
            bad = json.loads(json.dumps(good))
            bad["id"] = "bad_protocol_source"
            bad["protocol"] = "mnx-plugin/0"
            (src_dir / "bad_protocol_source.json").write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
            with unittest.mock.patch.object(timeline, "SOURCES_DIR", src_dir):
                metas, errors = timeline.source_meta_registry(state_path=self.state_path)
                self.assertIn("bse", metas)
                self.assertNotIn("bad_protocol_source", metas)
                self.assertIn(plugin_state.PLUGIN_PROTOCOL_UNSUPPORTED, errors["bad_protocol_source"])
                registry, reg_errors = timeline.load_source_registry(state_path=self.state_path)
                self.assertIn("bse", registry)
                self.assertIn(plugin_state.PLUGIN_PROTOCOL_UNSUPPORTED, reg_errors["bad_protocol_source"])
                with self.assertRaises(timeline.SourceLoadError):
                    registry["bad_protocol_source"]("q", None, None, 1)

    def test_panel_failure_does_not_affect_data_chain(self):
        run = plugin_host.PluginRun(state_path=self.state_path)
        panel = run.run_panel("%s/bad_panel.json" % BAD_DIR)
        self.assertFalse(panel["ok"])
        self.assertEqual(panel["error_code"], plugin_state.PLUGIN_CONTRACT_INVALID)
        self.assertEqual(run.result()["status"], "ok")
        out_dir = Path(self._tmp.name) / "out"
        proc = subprocess.run(
            [
                sys.executable, str(ROOT / "phase0" / "timeline" / "timeline.py"),
                "--replay", str(ROOT / "tests" / "fixtures" / "sources" / "arxiv" / "snapshot.json"),
                "--lang", "en", "--start", "2026-12-01", "--end", "2026-12-31",
                "--out-dir", str(out_dir),
            ],
            cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", timeout=120,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        payload = json.loads((out_dir / "events.json").read_text(encoding="utf-8"))
        self.assertEqual(payload["status"], "ok")
        events = payload["events"]
        rejects = payload["rejects"]
        stats = payload["meta"]["stats"]
        self.assertGreaterEqual(len(events), 5, "arxiv 夹具 5 条应全部被接受，链才走通")
        self.assertEqual(stats["events"], len(events))
        self.assertGreaterEqual(stats["events"], 5)
        self.assertEqual(stats["reject_reasons"], {})
        self.assertEqual(rejects, [])
        self.assertEqual(payload["meta"]["sources_stats"]["arxiv"]["accepted"], len(events))
        self.assertEqual(payload["meta"]["sources_stats"]["arxiv"]["rejected"], 0)


if __name__ == "__main__":
    unittest.main()
