# -*- coding: utf-8 -*-
"""omninexus.transmit 的单测：传导输出、reason 四键、配对轴边界、最小样本。

契约：`docs/传导接口.md`（第 2–5 节）。判定线一律来自链配置，测试不放宽断言。
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import pandas as pd

from omninexus.align import AlignResult
from omninexus.transmit import AxisNotImplemented, TransmitContractError, transmit

REPO = Path(__file__).resolve().parents[1]
CHAIN01 = REPO / "chains" / "chain01.yaml"

WEEKS = pd.date_range("2021-01-04", periods=260, freq="W-MON")
LEAD_REF = {"path": "phase0/output/lead_weekly_chain01.csv"}
LAG_REF = {"path": "phase0/output/sector_weekly_chain01.csv"}


def _meta(frame: pd.DataFrame, units=("篇/周", "比率"), mismatch=1) -> dict:
    return {
        "rows": int(len(frame)),
        "grid_first": frame.index.min().date().isoformat(),
        "grid_last": frame.index.max().date().isoformat(),
        "missing_in_grid": {"lead": int(frame["lead"].isna().sum()),
                            "lag": int(frame["lag"].isna().sum())},
        "units": {"lead": units[0], "lag": units[1]},
        "units_identical": units[0] == units[1],
        "bucket_mismatch_days": mismatch,
    }


def _result(lead: pd.Series, lag: pd.Series, **kw) -> AlignResult:
    frame = pd.concat([lead.rename("lead"), lag.rename("lag")], axis=1, join="inner")
    return AlignResult(frame=frame, meta=_meta(frame, **kw))


def _lead_lag(shift: int = 3, sign: float = 1.0, periods: int = 260):
    """构造 lead 领先 lag 恰好 shift 周的数据（正相关）；sign=-1 为负相关。

    用固定种子噪声而不是斜坡：斜坡在任意滞后上相关都接近 1，argmax 只会落在 k=0，
    测不出滞后位置。
    """
    import numpy as np

    rng = np.random.default_rng(42)
    idx = pd.date_range("2021-01-04", periods=periods, freq="W-MON")
    base = pd.Series(rng.normal(size=periods), index=idx, dtype="float64")
    noise = pd.Series(rng.normal(size=periods), index=idx, dtype="float64")
    lag = base.copy()
    # 领先面掺 0.3 倍噪声：峰值相关约 0.96，既不是 1.0（能测出严格/宽松阈值差异），
    # 也不会把峰值位置带偏。
    lead = sign * (base.shift(-shift) + 0.3 * noise)
    return lead, lag


def _chain_yaml(tmp: Path, *, pass_corr: float, noise_band: float,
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


class TransmitCore(unittest.TestCase):
    """正相关 / 负相关 / 无相关：峰值滞后与强度。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="transmit_"))
        self.chain = _chain_yaml(self.tmp, pass_corr=0.3, noise_band=0.1)
        self.tbl = self.tmp / "xcorr.csv"

    def _run(self, lead, lag, chain=None, axis="time"):
        return transmit(_result(lead, lag), chain_path=chain or self.chain,
                        corr_table_path=self.tbl, lead_ref=LEAD_REF, lag_ref=LAG_REF,
                        axis=axis)

    def test_positive_lead_peak_lag_and_strength(self):
        lead, lag = _lead_lag(3)
        out = self._run(lead, lag)
        self.assertEqual(out["lag_weeks"], 3)
        self.assertGreater(out["corr"], 0.9)
        self.assertEqual(out["verdict"], "PASS")
        self.assertGreater(out["n"], 30)

    def test_negative_correlation_reported_as_negative(self):
        lead, lag = _lead_lag(3, sign=-1.0)
        out = self._run(lead, lag)
        self.assertLess(out["corr"], -0.9)
        self.assertEqual(out["lag_weeks"], 3)
        # 强负相关不得判成 PASS（判据看正向强度）
        self.assertNotEqual(out["verdict"], "PASS")

    def test_no_correlation_is_no_transmission(self):
        rng = pd.Series(range(260), index=WEEKS, dtype="float64")
        lead = pd.Series([(i * 37) % 101 for i in range(260)], index=WEEKS, dtype="float64")
        lag = pd.Series([(i * 53) % 97 for i in range(260)], index=WEEKS, dtype="float64")
        out = self._run(lead, lag)
        self.assertLess(abs(out["corr"]), 0.3)
        self.assertEqual(out["verdict"], "NO_TRANSMISSION")
        self.assertGreater(len(rng), 0)

    def test_peak_lag_moves_with_construction(self):
        for shift in (1, 5):
            lead, lag = _lead_lag(shift)
            out = self._run(lead, lag)
            self.assertEqual(out["lag_weeks"], shift)

    def test_corr_table_written_and_matches_reason(self):
        lead, lag = _lead_lag(2)
        out = self._run(lead, lag)
        self.assertTrue(self.tbl.exists())
        tbl = pd.read_csv(self.tbl, index_col=0)
        self.assertIn(out["lag_weeks"], list(tbl.index))
        self.assertAlmostEqual(float(tbl.loc[out["lag_weeks"]].iloc[0]),
                               out["reason"]["corr_support"]["corr"], places=6)


class TransmitReason(unittest.TestCase):
    """reason 四键必须齐备，且每键都能指到文件与行。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="transmit_reason_"))
        self.chain = _chain_yaml(self.tmp, pass_corr=0.3, noise_band=0.1)
        lead, lag = _lead_lag(3)
        self.out = transmit(_result(lead, lag), chain_path=self.chain,
                            corr_table_path=self.tmp / "xcorr.csv",
                            lead_ref=LEAD_REF, lag_ref=LAG_REF)

    def test_four_keys_present_and_non_empty(self):
        reason = self.out["reason"]
        for key in ("corr_support", "rule_support", "data_support", "alternatives"):
            self.assertIn(key, reason)
            self.assertTrue(reason[key], f"{key} 不许为空")

    def test_corr_support_points_to_peak(self):
        cs = self.out["reason"]["corr_support"]
        self.assertEqual(cs["k"], self.out["lag_weeks"])
        self.assertEqual(cs["corr"], self.out["corr"])
        self.assertEqual(cs["n"], self.out["n"])

    def test_rule_support_carries_file_and_line(self):
        rs = self.out["reason"]["rule_support"]
        self.assertTrue(rs["file"].endswith(".yaml"))
        keys = {item["key"] for item in rs["items"]}
        self.assertEqual(keys, {"judgement.pass_corr", "judgement.noise_band",
                                "judgement.lag_range", "judgement.pass_window"})
        for item in rs["items"]:
            self.assertIsInstance(item["line"], int)
            self.assertGreater(item["line"], 0)

    def test_data_support_has_path_rows_and_span(self):
        ds = self.out["reason"]["data_support"]
        for side, ref in (("lead", LEAD_REF), ("lag", LAG_REF)):
            self.assertEqual(ds[side]["path"], ref["path"])
            self.assertGreater(ds[side]["rows"], 0)
            self.assertLessEqual(ds[side]["first"], ds[side]["last"])

    def test_alternatives_are_two_other_lags(self):
        alts = self.out["reason"]["alternatives"]
        self.assertEqual(len(alts), 2)
        for item in alts:
            self.assertNotEqual(item["k"], self.out["lag_weeks"])
            self.assertIn("corr", item)
            self.assertIn("n", item)


class TransmitAxis(unittest.TestCase):
    """配对轴：只允许 time，其余必须显式报错。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="transmit_axis_"))
        self.chain = _chain_yaml(self.tmp, pass_corr=0.3, noise_band=0.1)
        lead, lag = _lead_lag(3)
        self.result = _result(lead, lag)

    def _call(self, axis):
        return transmit(self.result, chain_path=self.chain,
                        corr_table_path=self.tmp / "xcorr.csv",
                        lead_ref=LEAD_REF, lag_ref=LAG_REF, axis=axis)

    def test_time_axis_is_default_and_ok(self):
        out = self._call("time")
        self.assertEqual(out["axis"], "time")

    def test_other_axes_raise_with_message(self):
        for axis in ("entity", "event", "ordinal", "space"):
            with self.assertRaises(AxisNotImplemented) as ctx:
                self._call(axis)
            msg = str(ctx.exception)
            self.assertIn("尚未实现", msg)
            self.assertIn(axis, msg)
            self.assertIsInstance(ctx.exception, NotImplementedError)

    def test_unknown_axis_also_raises(self):
        with self.assertRaises(AxisNotImplemented):
            self._call("whatever")


class TransmitSample(unittest.TestCase):
    """最小样本：不足时 NO_DATA，且不许缩短 lag_range。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="transmit_sample_"))
        self.chain = _chain_yaml(self.tmp, pass_corr=0.3, noise_band=0.1)

    def test_insufficient_sample_returns_no_data(self):
        lead, lag = _lead_lag(3, periods=60)  # 60 < 52+30+8 = 90
        out = transmit(_result(lead, lag), chain_path=self.chain,
                       corr_table_path=self.tmp / "xcorr.csv",
                       lead_ref=LEAD_REF, lag_ref=LAG_REF)
        self.assertEqual(out["verdict"], "NO_DATA")
        self.assertEqual(out["lag_range"], [0, 8], "不许为了出结论缩短滞后范围")
        self.assertEqual(out["min_weeks_required"], 90)
        self.assertEqual(out["reason"]["shortfall"]["actual"], out["weeks_available"])

    def test_no_data_still_has_four_reason_keys(self):
        lead, lag = _lead_lag(3, periods=60)
        out = transmit(_result(lead, lag), chain_path=self.chain,
                       corr_table_path=self.tmp / "xcorr.csv",
                       lead_ref=LEAD_REF, lag_ref=LAG_REF)
        for key in ("corr_support", "rule_support", "data_support", "alternatives"):
            self.assertIn(key, out["reason"])


class TransmitThresholds(unittest.TestCase):
    """判定线必须来自 yaml：换配置，结论跟着变；缺键直接报错。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="transmit_yaml_"))
        lead, lag = _lead_lag(3)
        self.result = _result(lead, lag)

    def _run(self, chain):
        return transmit(self.result, chain_path=chain,
                        corr_table_path=self.tmp / "xcorr.csv",
                        lead_ref=LEAD_REF, lag_ref=LAG_REF)

    def test_lenient_and_strict_yamls_give_different_verdicts(self):
        lenient = self._run(_chain_yaml(self.tmp, pass_corr=0.3, noise_band=0.1))
        strict = self._run(_chain_yaml(self.tmp, pass_corr=0.98, noise_band=0.1))
        self.assertEqual(lenient["verdict"], "PASS")
        self.assertNotEqual(strict["verdict"], "PASS")
        self.assertEqual(lenient["noise_band"], 0.1)
        self.assertEqual(strict["noise_band"], 0.1)

    def test_noise_band_comes_from_yaml(self):
        a = self._run(_chain_yaml(self.tmp, pass_corr=0.3, noise_band=0.1))
        b = self._run(_chain_yaml(self.tmp, pass_corr=0.3, noise_band=0.05))
        self.assertEqual(a["noise_band"], 0.1)
        self.assertEqual(b["noise_band"], 0.05)

    def test_missing_judgement_key_raises(self):
        p = self.tmp / "broken.yaml"
        p.write_text("chain_id: broken\njudgement:\n  pass_corr: 0.3\n"
                     "  lag_range: [0, 8]\n  pass_window: [1, 4]\n", encoding="utf-8")
        with self.assertRaises(TransmitContractError) as ctx:
            self._run(p)
        self.assertIn("noise_band", str(ctx.exception))

    def test_real_chain01_config_is_readable(self):
        out = transmit(self.result, chain_path=CHAIN01,
                       corr_table_path=self.tmp / "xcorr01.csv",
                       lead_ref=LEAD_REF, lag_ref=LAG_REF)
        self.assertEqual(out["chain_id"], "chain01")
        self.assertEqual(out["lag_range"], [0, 8])
        self.assertTrue(out["reason"]["rule_support"]["file"].endswith("chain01.yaml"))


class TransmitInputContract(unittest.TestCase):
    """输入只接 AlignResult；meta 缺字段拒收；单位不同要如实带出。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="transmit_in_"))
        self.chain = _chain_yaml(self.tmp, pass_corr=0.3, noise_band=0.1)

    def test_dataframe_input_rejected(self):
        lead, lag = _lead_lag(3)
        frame = pd.concat([lead.rename("lead"), lag.rename("lag")], axis=1)
        with self.assertRaises(TransmitContractError) as ctx:
            transmit(frame, chain_path=self.chain, corr_table_path=self.tmp / "x.csv",
                     lead_ref=LEAD_REF, lag_ref=LAG_REF)
        self.assertIn("AlignResult", str(ctx.exception))

    def test_missing_meta_key_rejected(self):
        lead, lag = _lead_lag(3)
        frame = pd.concat([lead.rename("lead"), lag.rename("lag")], axis=1, join="inner")
        meta = _meta(frame)
        meta.pop("rows")
        with self.assertRaises(TransmitContractError) as ctx:
            transmit(AlignResult(frame=frame, meta=meta), chain_path=self.chain,
                     corr_table_path=self.tmp / "x.csv",
                     lead_ref=LEAD_REF, lag_ref=LAG_REF)
        self.assertIn("rows", str(ctx.exception))

    def test_missing_data_ref_rejected(self):
        lead, lag = _lead_lag(3)
        with self.assertRaises(TransmitContractError) as ctx:
            transmit(_result(lead, lag), chain_path=self.chain,
                     corr_table_path=self.tmp / "x.csv",
                     lead_ref={"note": "没有 path"}, lag_ref=LAG_REF)
        self.assertIn("path", str(ctx.exception))

    def test_units_identical_false_is_carried_out(self):
        lead, lag = _lead_lag(3)
        out = transmit(_result(lead, lag), chain_path=self.chain,
                       corr_table_path=self.tmp / "x.csv",
                       lead_ref=LEAD_REF, lag_ref=LAG_REF)
        self.assertFalse(out["units_identical"])
        self.assertEqual(out["units"], {"lead": "篇/周", "lag": "比率"})
        self.assertEqual(out["bucket_mismatch_days"], 1)


if __name__ == "__main__":
    unittest.main()
