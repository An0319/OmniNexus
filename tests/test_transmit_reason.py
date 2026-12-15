# -*- coding: utf-8 -*-
"""omninexus.transmit 的「为什么」与「多确定」：`reason` 四键 + `ci` 置信说明。

契约：`docs/传导接口.md` 第 3 节（reason 四键）与第 6 节（ci 的口径、理由、失效条件）。
本文件只验证「描述与实现一致」：区间端点按第 6.2 节公式独立复算，
失效条件按第 6.4 节逐条构造反例。判定线一律来自链配置，断言不放宽。
"""
from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path
from statistics import NormalDist

import pandas as pd

from omninexus.align import AlignResult
from omninexus.transmit import TransmitContractError, transmit

REPO = Path(__file__).resolve().parents[1]

LEAD_REF = {"path": "phase0/output/lead_weekly_chain01.csv"}
LAG_REF = {"path": "phase0/output/sector_weekly_chain01.csv"}


def _meta(frame: pd.DataFrame) -> dict:
    return {
        "rows": int(len(frame)),
        "grid_first": frame.index.min().date().isoformat(),
        "grid_last": frame.index.max().date().isoformat(),
        "missing_in_grid": {"lead": int(frame["lead"].isna().sum()),
                            "lag": int(frame["lag"].isna().sum())},
        "units": {"lead": "篇/周", "lag": "比率"},
        "units_identical": False,
        "bucket_mismatch_days": 1,
    }


def _result(lead: pd.Series, lag: pd.Series) -> AlignResult:
    frame = pd.concat([lead.rename("lead"), lag.rename("lag")], axis=1, join="inner")
    return AlignResult(frame=frame, meta=_meta(frame))


def _chain_yaml(tmp: Path, *, pass_corr: float = 0.3, noise_band: float = 0.1,
                lag_range=(0, 8), pass_window=(1, 4)) -> Path:
    tag = f"{pass_corr}_{noise_band}".replace(".", "p")
    p = tmp / f"chain_{tag}.yaml"
    p.write_text(
        "chain_id: fixture\n"
        "judgement:\n"
        f"  pass_corr: {pass_corr}\n"
        f"  noise_band: {noise_band}\n"
        f"  lag_range: [{lag_range[0]}, {lag_range[1]}]\n"
        f"  pass_window: [{pass_window[0]}, {pass_window[1]}]\n",
        encoding="utf-8")
    return p


def _iid_lead_lag(shift: int = 3, periods: int = 260):
    """白噪声底：lead 领先 lag 正好 shift 周，两条序列各自一阶自相关接近 0。"""
    import numpy as np

    rng = np.random.default_rng(42)
    idx = pd.date_range("2021-01-04", periods=periods, freq="W-MON")
    base = pd.Series(rng.normal(size=periods), index=idx, dtype="float64")
    noise = pd.Series(rng.normal(size=periods), index=idx, dtype="float64")
    return base.shift(-shift) + 0.3 * noise, base


def _ar1_lead_lag(shift: int = 3, periods: int = 260, phi: float = 0.9):
    """AR(1) 底（φ=0.9）：领先结构同上，但两条序列经 `roll_z` 后仍高度自相关。

    用 AR(1) 而不是随机游走：随机游走在 `roll_z` 后自相关同样很高（实测 rho1≈0.94），
    但它的相关系数被推到 0.994，接近 Fisher z 的边界，r 轴区间反而变窄，
    会把「有效样本量缩水」的信号盖掉。φ=0.9 的 AR(1) 让两条序列的 |corr| 都留在
    0.95–0.99 这段可比的区间里，宽度差异才只反映 n_eff（详见错账 ERR-072）。
    """
    import numpy as np

    rng = np.random.default_rng(42)
    idx = pd.date_range("2021-01-04", periods=periods, freq="W-MON")
    eps = rng.normal(size=periods)
    base = np.zeros(periods)
    for i in range(1, periods):
        base[i] = phi * base[i - 1] + eps[i]
    base = pd.Series(base, index=idx, dtype="float64")
    noise = pd.Series(rng.normal(size=periods), index=idx, dtype="float64")
    return base.shift(-shift) + 0.3 * noise, base


class ConfidenceFields(unittest.TestCase):
    """`ci` 字段的形状、方向与自洽性（契约 6.1）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="transmit_ci_"))
        self.chain = _chain_yaml(self.tmp)
        self.lead, self.lag = _iid_lead_lag(3)
        self.out = transmit(_result(self.lead, self.lag), chain_path=self.chain,
                            corr_table_path=self.tmp / "xcorr.csv",
                            lead_ref=LEAD_REF, lag_ref=LAG_REF)

    def test_all_ci_keys_present(self):
        ci = self.out["ci"]
        for key in ("status", "level", "low", "high", "method", "n", "n_eff",
                    "rho1", "selection"):
            self.assertIn(key, ci, f"ci 缺键 {key}")

    def test_ci_brackets_peak_corr_and_stays_in_range(self):
        ci = self.out["ci"]
        self.assertEqual(ci["status"], "ok")
        self.assertLessEqual(ci["low"], self.out["corr"])
        self.assertLessEqual(self.out["corr"], ci["high"])
        self.assertGreaterEqual(ci["low"], -1.0)
        self.assertLessEqual(ci["high"], 1.0)
        self.assertLess(ci["low"], ci["high"])

    def test_ci_n_is_the_same_count_as_top_level_and_reason(self):
        self.assertEqual(self.out["ci"]["n"], self.out["n"])
        self.assertEqual(self.out["ci"]["n"], self.out["reason"]["corr_support"]["n"])

    def test_n_eff_never_exceeds_n(self):
        ci = self.out["ci"]
        self.assertGreater(ci["n_eff"], 0)
        self.assertLessEqual(ci["n_eff"], ci["n"])

    def test_rho1_reported_for_both_sides_and_bounded(self):
        rho1 = self.out["ci"]["rho1"]
        for side in ("lead", "lag"):
            self.assertIsInstance(rho1[side], float)
            self.assertGreaterEqual(rho1[side], -1.0)
            self.assertLessEqual(rho1[side], 1.0)

    def test_selection_is_marked_pointwise(self):
        self.assertIn("未按", self.out["ci"]["selection"])
        self.assertIn("pointwise", self.out["ci"]["selection"])

    def test_method_is_fisher_z_with_effective_n(self):
        self.assertIn("fisher_z", self.out["ci"]["method"])
        self.assertIn("AR(1)", self.out["ci"]["method"])

    def test_ci_recomputable_from_reported_fields(self):
        """按契约 6.2 的公式独立复算：拿 out 里的 corr / n / rho1 就该算出同一对端点。"""
        ci = self.out["ci"]
        prod = ci["rho1"]["lead"] * ci["rho1"]["lag"]
        n_eff = min(ci["n"] * (1 - prod) / (1 + prod), ci["n"])
        half = NormalDist().inv_cdf(1 - (1 - ci["level"]) / 2) / math.sqrt(n_eff - 3)
        z = math.atanh(self.out["corr"])  # |corr| < 1，无需按 6.2 第 1 步夹边
        self.assertAlmostEqual(math.tanh(z - half), ci["low"], delta=2e-3)
        self.assertAlmostEqual(math.tanh(z + half), ci["high"], delta=2e-3)


class ConfidenceLevel(unittest.TestCase):
    """置信水平是描述口径：可覆盖、不改判定线；`ci` 不随 `pass_corr` 变（契约 6.4 第 6 条）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="transmit_lvl_"))
        self.lead, self.lag = _iid_lead_lag(3)

    def _run(self, chain, **kw):
        return transmit(_result(self.lead, self.lag), chain_path=chain,
                        corr_table_path=self.tmp / "xcorr.csv",
                        lead_ref=LEAD_REF, lag_ref=LAG_REF, **kw)

    def test_higher_level_gives_wider_interval(self):
        narrow = self._run(_chain_yaml(self.tmp), ci_level=0.90)
        wide = self._run(_chain_yaml(self.tmp), ci_level=0.99)
        self.assertLess(narrow["ci"]["high"] - narrow["ci"]["low"],
                        wide["ci"]["high"] - wide["ci"]["low"])
        self.assertEqual(narrow["corr"], wide["corr"], "同一份数据，点估计不许变")

    def test_level_is_carried_in_output(self):
        self.assertEqual(self._run(_chain_yaml(self.tmp))["ci"]["level"], 0.95)

    def test_level_out_of_range_rejected(self):
        for bad in (0.0, 1.0, 1.5, -0.1):
            with self.assertRaises(TransmitContractError) as ctx:
                self._run(_chain_yaml(self.tmp), ci_level=bad)
            self.assertIn("ci_level", str(ctx.exception))

    def test_ci_does_not_move_with_judgement_lines(self):
        lenient = self._run(_chain_yaml(self.tmp, pass_corr=0.3))
        strict = self._run(_chain_yaml(self.tmp, pass_corr=0.98))
        self.assertEqual(lenient["verdict"], "PASS")
        self.assertNotEqual(strict["verdict"], "PASS")
        self.assertEqual(lenient["ci"], strict["ci"], "ci 是数据的性质，不随判定线变")


class ConfidenceFailureModes(unittest.TestCase):
    """契约 6.4 的失效条件：算不出来要如实说，不许猜数、不许悄悄退化成按 n 算。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="transmit_fail_"))
        self.chain = _chain_yaml(self.tmp)

    def _run(self, lead, lag):
        return transmit(_result(lead, lag), chain_path=self.chain,
                        corr_table_path=self.tmp / "xcorr.csv",
                        lead_ref=LEAD_REF, lag_ref=LAG_REF)

    def test_autocorrelated_series_shrinks_effective_n(self):
        iid = self._run(*_iid_lead_lag(3))
        ar1 = self._run(*_ar1_lead_lag(3))
        self.assertEqual(iid["ci"]["status"], "ok")
        self.assertEqual(ar1["ci"]["status"], "ok")
        self.assertLess(ar1["ci"]["n_eff"], iid["ci"]["n_eff"],
                        "自相关序列的有效样本量必须明显变小")
        self.assertLess(ar1["ci"]["n_eff"], 0.5 * ar1["ci"]["n"],
                        "φ=0.9 的 AR(1) 至少折掉一半有效样本")
        # 比较必须在 z 轴（atanh）上做：n_eff 直接进的是 z 轴半宽，回变换后 r 轴宽度
        # 还要乘 (1-r²)，强相关时会反而变窄（契约 6.4 第 4 条），那是另一件事。
        def z_width(out):
            return math.atanh(out["ci"]["high"]) - math.atanh(out["ci"]["low"])

        self.assertGreater(z_width(ar1), z_width(iid))

    def test_nearly_perfect_autocorrelation_is_not_estimable(self):
        import numpy as np
        idx = pd.date_range("2021-01-04", periods=260, freq="W-MON")
        ramp = pd.Series(np.arange(260, dtype="float64"), index=idx)
        out = self._run(ramp, ramp)
        ci = out["ci"]
        self.assertEqual(ci["status"], "not_estimable")
        self.assertIsNone(ci["low"])
        self.assertIsNone(ci["high"])
        self.assertTrue(ci["status_note"])
        self.assertIn("n_eff", ci["status_note"])
        # 区间算不出来不等于判定作废：verdict 仍由 yaml 判定线给出
        self.assertIn(out["verdict"], {"PASS", "GREY", "NO_TRANSMISSION"})

    def test_no_data_ci_is_null_with_reason(self):
        lead, lag = _iid_lead_lag(3, periods=60)
        out = self._run(lead, lag)
        self.assertEqual(out["verdict"], "NO_DATA")
        self.assertEqual(out["ci"]["status"], "not_estimable")
        self.assertIsNone(out["ci"]["low"])
        self.assertIsNone(out["ci"]["high"])
        self.assertIn("样本不足", out["ci"]["status_note"])


class ReasonShape(unittest.TestCase):
    """`reason` 仍是四键：置信说明走顶层 `ci`，不塞第五键（契约第 3 节 A2-3 定案）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="transmit_shape_"))
        self.chain = _chain_yaml(self.tmp)
        self.out = transmit(_result(*_iid_lead_lag(3)), chain_path=self.chain,
                            corr_table_path=self.tmp / "xcorr.csv",
                            lead_ref=LEAD_REF, lag_ref=LAG_REF)

    def test_reason_has_exactly_four_keys(self):
        self.assertEqual(set(self.out["reason"]),
                         {"corr_support", "rule_support", "data_support", "alternatives"})

    def test_no_reason_note_added(self):
        self.assertNotIn("note", self.out["reason"])

    def test_lag_weeks_corr_n_noise_band_all_present(self):
        """A2-3 判据原文点名的五个字段，逐个在顶层可读。"""
        for key in ("lag_weeks", "corr", "reason", "n", "noise_band"):
            self.assertIn(key, self.out)
        self.assertIsInstance(self.out["lag_weeks"], int)
        self.assertIsInstance(self.out["corr"], float)
        self.assertIsInstance(self.out["n"], int)
        self.assertIsInstance(self.out["noise_band"], float)


if __name__ == "__main__":
    unittest.main()
