# -*- coding: utf-8 -*-
"""omninexus.gap 的单测：应有值、当前值、差、预测区间。

口径：`docs/落差口径.md`（第 3 节拟合、第 4 节窗口与最小样本、第 5 节字段、第 6 节区间）。
两件事分开验：
- 公式：窗口内的 OLS 与预测区间用独立写法（polyfit + 残差）复算，不放宽断言；
- 边界：`k=None`、窗口不足、目标周缺失、输入契约与 chain01 只读核对（第 7 节）。
"""
from __future__ import annotations

import math
import unittest
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd

from omninexus.align import (BUCKET_ISO_WEEK, BUCKET_ROLLING_7D, AlignResult,
                             SeriesSpec, align_pair)
from omninexus.core import roll_z
from omninexus.gap import GapContractError, gap

REPO = Path(__file__).resolve().parents[1]
LEAD_CSV = REPO / "phase0" / "output" / "openalex_weekly.csv"
LAG_CSV = REPO / "phase0" / "output" / "sector_weekly.csv"

WINDOW = 52
K = 3
UNITS = {"lead": "篇/周", "lag": "比率"}


def _meta(frame: pd.DataFrame) -> dict:
    return {
        "rows": int(len(frame)),
        "grid_first": frame.index.min().date().isoformat(),
        "grid_last": frame.index.max().date().isoformat(),
        "missing_in_grid": {"lead": int(frame["lead"].isna().sum()),
                            "lag": int(frame["lag"].isna().sum())},
        "units": dict(UNITS),
        "units_identical": False,
        "bucket_mismatch_days": 1,
    }


def _result(lead: pd.Series, lag: pd.Series) -> AlignResult:
    frame = pd.concat([lead.rename("lead"), lag.rename("lag")], axis=1, join="inner")
    return AlignResult(frame=frame, meta=_meta(frame))


def _transmit(k: int | None = K, verdict: str = "GREY") -> dict:
    return {"chain_id": "fixture", "lag_weeks": k, "verdict": verdict}


def _series(periods: int = 300) -> tuple[pd.Series, pd.Series]:
    """lag[t] 由 lead[t-K] 生成：正相关、有噪声，峰值滞后可测为 K。"""
    rng = np.random.default_rng(7)
    idx = pd.date_range("2021-01-04", periods=periods, freq="W-MON")
    base = pd.Series(rng.normal(size=periods), index=idx)
    noise = pd.Series(rng.normal(size=periods), index=idx)
    lead = base
    lag = 0.7 * base.shift(K) + noise
    return lead, lag


def _window_pairs(frame: pd.DataFrame, t: int, k: int = K) -> pd.DataFrame:
    lead_z, lag_z = roll_z(frame["lead"]), roll_z(frame["lag"])
    pair = pd.concat([lead_z.shift(k).rename("x"), lag_z.rename("y")], axis=1)
    return pair.iloc[t - WINDOW:t].dropna()


def _reference(lead: pd.Series, lag: pd.Series, t: int, k: int = K) -> dict:
    """独立复算第 3.3 与 6.1 节：polyfit 拟合，残差算预测区间。"""
    frame = pd.concat([lead.rename("lead"), lag.rename("lag")], axis=1, join="inner")
    win = _window_pairs(frame, t, k)
    x, y = win["x"].to_numpy(), win["y"].to_numpy()
    b, a = np.polyfit(x, y, 1)
    m = len(win)
    x_t = float(roll_z(frame["lead"]).iloc[t - k])
    y_t = float(roll_z(frame["lag"]).iloc[t])
    expected = a + b * x_t
    s_e = math.sqrt(float(((y - (a + b * x)) ** 2).sum()) / (m - 2))
    se_pred = s_e * math.sqrt(1.0 + 1.0 / m + (x_t - x.mean()) ** 2 / float(((x - x.mean()) ** 2).sum()))
    half = NormalDist().inv_cdf(0.975) * se_pred
    return {"expected": expected, "actual": y_t, "gap": y_t - expected,
            "slope": b, "intercept": a, "n_fit": m, "se_pred": se_pred,
            "low": expected - half, "high": expected + half}


def _row(out: dict, week: str) -> dict:
    for row in out["rows"]:
        if row["week"] == week:
            return row
    raise AssertionError(f"rows 里没有 {week}")


class GapOutputShape(unittest.TestCase):
    """口径第 5 节：顶层字段与逐周字段必须齐全，且能对上。"""

    @classmethod
    def setUpClass(cls):
        lead, lag = _series()
        cls.result = _result(lead, lag)
        cls.out = gap(cls.result, _transmit(), metric="周收益率")

    def test_top_level_fields(self):
        for key in ("status", "chain_id", "metric", "k", "verdict", "window", "grid",
                    "units", "n_min_weeks", "rows", "latest", "reason"):
            self.assertIn(key, self.out)
        self.assertEqual(self.out["status"], "ok")
        self.assertEqual(self.out["chain_id"], "fixture")
        self.assertEqual(self.out["metric"], "周收益率")
        self.assertEqual(self.out["k"], K)
        self.assertEqual(self.out["verdict"], "GREY")
        self.assertEqual(self.out["window"], {"weeks": 52, "min_pairs": 31, "rule": ">30"})
        self.assertEqual(self.out["n_min_weeks"], 57 + K)
        self.assertEqual(self.out["grid"], {
            "first": self.result.meta["grid_first"],
            "last": self.result.meta["grid_last"],
            "rows": self.result.meta["rows"]})
        self.assertEqual(self.out["units"], UNITS)
        self.assertEqual(self.out["reason"], {})

    def test_rows_non_empty_and_latest_is_last(self):
        self.assertTrue(self.out["rows"])
        self.assertEqual(self.out["latest"], self.out["rows"][-1])
        weeks = [r["week"] for r in self.out["rows"]]
        self.assertEqual(weeks, sorted(weeks))

    def test_every_row_has_contract_fields(self):
        for row in self.out["rows"]:
            for key in ("week", "expected", "actual", "gap", "ci", "n_fit",
                        "slope", "intercept", "se_pred", "r2"):
                self.assertIn(key, row)
            self.assertEqual(set(row["ci"]), {"low", "high"})
            self.assertGreater(row["n_fit"], 30)
            self.assertLessEqual(row["n_fit"], 52)
            self.assertGreaterEqual(row["r2"], 0.0)
            self.assertLessEqual(row["r2"], 1.0)

    def test_gap_is_actual_minus_expected(self):
        for row in self.out["rows"]:
            self.assertAlmostEqual(row["gap"], row["actual"] - row["expected"], places=6)

    def test_ci_is_centered_on_expected_and_uses_prediction_se(self):
        for row in self.out["rows"]:
            self.assertAlmostEqual((row["ci"]["low"] + row["ci"]["high"]) / 2.0,
                                   row["expected"], places=5)
            half = NormalDist().inv_cdf(0.975) * row["se_pred"]
            self.assertAlmostEqual(row["ci"]["high"] - row["expected"], half, places=5)
            self.assertAlmostEqual(row["expected"] - row["ci"]["low"], half, places=5)

    def test_week_labels_are_iso_dates_on_grid(self):
        grid = set(pd.date_range(self.result.meta["grid_first"],
                                 self.result.meta["grid_last"], freq="W-MON").date)
        for row in self.out["rows"]:
            self.assertIn(pd.Timestamp(row["week"]).date(), grid)


class GapFormula(unittest.TestCase):
    """口径第 3.3 / 6.1 节：拟合与区间按独立写法复算。"""

    @classmethod
    def setUpClass(cls):
        cls.lead, cls.lag = _series()
        cls.result = _result(cls.lead, cls.lag)
        cls.out = gap(cls.result, _transmit(), metric="周收益率")

    def _row_at(self, t: int) -> dict:
        return _row(self.out, self.result.frame.index[t].date().isoformat())

    def test_expected_matches_independent_ols(self):
        for t in (59, 120, 200, 299):
            ref = _reference(self.lead, self.lag, t)
            row = self._row_at(t)
            self.assertEqual(row["n_fit"], ref["n_fit"])
            self.assertAlmostEqual(row["expected"], ref["expected"], places=5)
            self.assertAlmostEqual(row["actual"], ref["actual"], places=6)
            self.assertAlmostEqual(row["gap"], ref["gap"], places=5)
            self.assertAlmostEqual(row["slope"], ref["slope"], places=5)
            self.assertAlmostEqual(row["intercept"], ref["intercept"], places=5)

    def test_prediction_interval_matches_independent_formula(self):
        for t in (59, 200, 299):
            ref = _reference(self.lead, self.lag, t)
            row = self._row_at(t)
            self.assertAlmostEqual(row["se_pred"], ref["se_pred"], places=5)
            self.assertAlmostEqual(row["ci"]["low"], ref["low"], places=5)
            self.assertAlmostEqual(row["ci"]["high"], ref["high"], places=5)

    def test_r2_matches_window_correlation_squared(self):
        for t in (59, 200):
            row = self._row_at(t)
            win = _window_pairs(self.result.frame, t)
            r2 = float(win["x"].corr(win["y"])) ** 2
            self.assertAlmostEqual(row["r2"], r2, places=5)

    def test_window_excludes_target_week(self):
        t = 150
        week = self.result.frame.index[t].date().isoformat()
        before = _row(self.out, week)
        frame = self.result.frame.copy()
        frame.iloc[t, frame.columns.get_loc("lag")] += 5.0
        after = gap(AlignResult(frame=frame, meta=_meta(frame)), _transmit(),
                    metric="周收益率")
        changed = _row(after, week)
        self.assertAlmostEqual(changed["expected"], before["expected"], places=6)
        self.assertNotAlmostEqual(changed["actual"], before["actual"], places=6)
        self.assertNotAlmostEqual(changed["gap"], before["gap"], places=6)

    def test_fit_window_is_previous_52_weeks(self):
        for t in (100, 250):
            row = self._row_at(t)
            win = _window_pairs(self.result.frame, t)
            self.assertEqual(row["n_fit"], len(win))
            self.assertEqual(row["n_fit"], 52)

    def test_first_row_waits_for_enough_pairs(self):
        # 首个可算周：窗口内成对样本 > 30 落在位置 t ≥ 56 + k（等号由本构造决定）
        first = self.out["rows"][0]["week"]
        self.assertEqual(first, self.result.frame.index[56 + K].date().isoformat())
        self.assertEqual(len(self.out["rows"]), 300 - (56 + K))

    def test_short_window_weeks_are_skipped(self):
        weeks = {r["week"] for r in self.out["rows"]}
        for t in range(WINDOW, 56 + K):
            self.assertNotIn(self.result.frame.index[t].date().isoformat(), weeks)


class GapNoBaseline(unittest.TestCase):
    """边界：无滞后、窗口不足、目标周缺失、k 越界。"""

    def setUp(self):
        self.lead, self.lag = _series()

    def test_missing_lag_gives_no_lag_reason(self):
        out = gap(_result(self.lead, self.lag), _transmit(k=None), metric="周收益率")
        self.assertEqual(out["status"], "no_baseline")
        self.assertEqual(out["rows"], [])
        self.assertIsNone(out["latest"])
        self.assertIsNone(out["k"])
        self.assertIsNone(out["n_min_weeks"])
        self.assertEqual(out["reason"]["code"], "NO_LAG")
        self.assertEqual(out["reason"]["required"], "lag_weeks")
        self.assertIsNone(out["reason"]["actual"])
        self.assertTrue(out["reason"]["message"])

    def test_short_series_has_no_window(self):
        lead, lag = _series(periods=59)  # 窗口最多凑到 30 条成对样本，够不着 >30
        out = gap(_result(lead, lag), _transmit(), metric="周收益率")
        self.assertEqual(out["status"], "no_baseline")
        self.assertEqual(out["reason"]["code"], "NO_WINDOW")
        self.assertEqual(out["reason"]["required"], 31)
        self.assertLessEqual(out["reason"]["actual"], 30)
        self.assertTrue(out["reason"]["message"])

    def test_all_targets_missing_gives_no_target(self):
        idx = pd.date_range("2021-01-04", periods=200, freq="W-MON")
        lead = pd.Series(range(200), index=idx, dtype="float64")
        lag = pd.Series([float(i) if i <= 58 else float("nan") for i in range(200)], index=idx)
        out = gap(_result(lead, lag), _transmit(), metric="周收益率")
        self.assertEqual(out["status"], "no_baseline")
        self.assertEqual(out["rows"], [])
        self.assertEqual(out["reason"]["code"], "NO_TARGET")
        self.assertGreater(out["reason"]["actual"], 0)
        self.assertTrue(out["reason"]["message"])

    def test_lag_beyond_series_raises(self):
        result = _result(self.lead, self.lag)
        with self.assertRaises(GapContractError):
            gap(result, _transmit(k=len(result.frame)), metric="周收益率")

    def test_negative_lag_raises(self):
        with self.assertRaises(GapContractError):
            gap(_result(self.lead, self.lag), _transmit(k=-1), metric="周收益率")


class GapContract(unittest.TestCase):
    """输入只接 AlignResult 与 transmit 输出；缺字段直接拒收。"""

    def setUp(self):
        self.lead, self.lag = _series()

    def test_dataframe_input_rejected(self):
        frame = pd.concat([self.lead.rename("lead"), self.lag.rename("lag")], axis=1)
        with self.assertRaises(GapContractError) as ctx:
            gap(frame, _transmit(), metric="周收益率")
        self.assertIn("AlignResult", str(ctx.exception))

    def test_missing_meta_key_rejected(self):
        frame = pd.concat([self.lead.rename("lead"), self.lag.rename("lag")],
                          axis=1, join="inner")
        meta = _meta(frame)
        meta.pop("grid_first")
        with self.assertRaises(GapContractError) as ctx:
            gap(AlignResult(frame=frame, meta=meta), _transmit(), metric="周收益率")
        self.assertIn("grid_first", str(ctx.exception))

    def test_missing_transmit_keys_rejected(self):
        for missing in ("chain_id", "lag_weeks", "verdict"):
            payload = _transmit()
            payload.pop(missing)
            with self.assertRaises(GapContractError) as ctx:
                gap(_result(self.lead, self.lag), payload, metric="周收益率")
            self.assertIn(missing, str(ctx.exception))

    def test_non_int_lag_rejected(self):
        with self.assertRaises(GapContractError):
            gap(_result(self.lead, self.lag), _transmit(k="7"), metric="周收益率")


class GapChain01(unittest.TestCase):
    """口径第 7 节只读核对：259 周、k=7、186 个可算周、8 个目标缺失、13 个窗口不足。"""

    @classmethod
    def setUpClass(cls):
        if not (LEAD_CSV.exists() and LAG_CSV.exists()):
            raise AssertionError(
                f"缺少只读核对所需缓存：{LEAD_CSV} / {LAG_CSV}（两份文件在白名单内，"
                "缺失即无法按口径第 7 节核对，不得静默跳过）")
        lead_raw = pd.read_csv(LEAD_CSV, index_col=0, parse_dates=True)["paper_count"]
        lag_raw = pd.read_csv(LAG_CSV, index_col=0, parse_dates=True)

        def spec(name, unit, series, bucket):
            return SeriesSpec(
                name=name, granularity="weekly", basis="fixture", unit=unit,
                window_start=series.index.min().date().isoformat(),
                window_end=series.index.max().date().isoformat(),
                source_bucket=bucket)

        cls.result = align_pair(
            lead_raw, lag_raw["ret"],
            spec("论文计数", "篇/周", lead_raw, BUCKET_ROLLING_7D),
            spec("周收益率", "比率", lag_raw["ret"], BUCKET_ISO_WEEK))
        cls.out = gap(cls.result,
                      {"chain_id": "chain01", "lag_weeks": 7,
                       "verdict": "NO_TRANSMISSION"},
                      metric="周收益率")

    def test_grid_and_lag(self):
        self.assertEqual(self.out["grid"]["rows"], 259)
        self.assertEqual(self.out["grid"]["first"], "2021-10-04")
        self.assertEqual(self.out["grid"]["last"], "2026-09-14")
        self.assertEqual(self.out["k"], 7, "k 只取 transmit 输出，不在落差层重挑")
        self.assertEqual(self.out["verdict"], "NO_TRANSMISSION")
        self.assertEqual(self.out["n_min_weeks"], 64)

    def test_rows_count_and_span(self):
        self.assertEqual(self.out["status"], "ok")
        self.assertEqual(len(self.out["rows"]), 186)
        self.assertEqual(self.out["rows"][0]["week"], "2023-01-02")
        self.assertEqual(self.out["rows"][-1]["week"], "2026-09-14")

    def test_skipped_weeks_match_documented_counts(self):
        frame = self.result.frame
        lead_z, lag_z = roll_z(frame["lead"]), roll_z(frame["lag"])
        pair = pd.concat([lead_z.shift(7).rename("x"), lag_z.rename("y")], axis=1)
        short = target = ok = 0
        for t in range(WINDOW, len(frame)):
            window = pair.iloc[t - WINDOW:t].dropna()
            if len(window) <= 30:
                short += 1
            elif pd.isna(lead_z.iloc[t - 7]) or pd.isna(lag_z.iloc[t]):
                target += 1
            else:
                ok += 1
        self.assertEqual((short, target, ok), (13, 8, 186))
        self.assertEqual(52 + short + target + ok, 259)

    def test_first_row_matches_independent_fit(self):
        frame = self.result.frame
        t = 65  # 2023-01-02 在 259 周网格上的位置
        self.assertEqual(frame.index[t].date().isoformat(), "2023-01-02")
        win = _window_pairs(frame, t, k=7)
        x, y = win["x"].to_numpy(), win["y"].to_numpy()
        b, a = np.polyfit(x, y, 1)
        x_t = float(roll_z(frame["lead"]).iloc[t - 7])
        expected = a + b * x_t
        row = _row(self.out, "2023-01-02")
        self.assertEqual(row["n_fit"], len(win))
        self.assertAlmostEqual(row["expected"], expected, places=5)
        self.assertAlmostEqual(row["gap"], row["actual"] - expected, places=5)


if __name__ == "__main__":
    unittest.main()
