# -*- coding: utf-8 -*-
"""omninexus.align 的单测（A1-2 完成判据的执行面）。

覆盖：不同单位的两条序列落到同一周网格 / 缺字段报错 / 空序列报错 / 缺失周保留为 NaN /
粒度非周频拒绝 / 同周重复点拒绝 / 时间窗裁剪 / 桶边界偏差入账 / 无交集报错。
"""
import unittest

import pandas as pd

from omninexus.align import (AlignContractError, BUCKET_ISO_WEEK,
                             BUCKET_ROLLING_7D, SeriesSpec, align_pair)


def _spec(**kw):
    base = dict(
        name="s",
        granularity="weekly",
        basis="测试口径",
        unit="篇/周",
        window_start="2026-01-01",
        window_end="2026-12-31",
        source_bucket=BUCKET_ISO_WEEK,
    )
    base.update(kw)
    return SeriesSpec(**base)


def _papers():
    """论文计数：标签是周三（模拟 OpenAlex 的起点 + 7 天口径）。"""
    idx = pd.to_datetime(["2026-03-04", "2026-03-11", "2026-03-18"])
    return pd.Series([100.0, 120.0, 90.0], index=idx, name="papers")


def _returns():
    """周收益率：标签是周日（模拟 resample("W") 的周末标签）。"""
    idx = pd.to_datetime(["2026-03-08", "2026-03-15", "2026-03-22"])
    return pd.Series([0.01, -0.02, 0.03], index=idx, name="ret")


class TestAlignGrid(unittest.TestCase):
    def test_two_units_share_one_grid(self):
        res = align_pair(_papers(), _returns(),
                         _spec(name="papers", unit="篇/周"),
                         _spec(name="ret", unit="比率", source_bucket=BUCKET_ROLLING_7D))
        self.assertEqual(len(res.frame), 3)
        # 标签全部落在周一
        self.assertTrue(all(d.dayofweek == 0 for d in res.frame.index))
        # 周三与前一个周日归到同一周一，逐周对上
        self.assertEqual(list(res.frame.index.strftime("%Y-%m-%d")),
                         ["2026-03-02", "2026-03-09", "2026-03-16"])
        self.assertEqual(res.frame["lead"].tolist(), [100.0, 120.0, 90.0])
        self.assertEqual(res.frame["lag"].tolist(), [0.01, -0.02, 0.03])
        # 单位没有被偷偷换算
        self.assertEqual(res.meta["units"], {"lead": "篇/周", "lag": "比率"})
        self.assertFalse(res.meta["units_identical"])

    def test_bucket_mismatch_is_recorded(self):
        res = align_pair(_papers(), _returns(),
                         _spec(source_bucket=BUCKET_ROLLING_7D),
                         _spec(source_bucket=BUCKET_ISO_WEEK))
        self.assertEqual(res.meta["bucket"], BUCKET_ISO_WEEK)
        self.assertEqual(res.meta["bucket_mismatch_days"], 1)
        self.assertIn("未重新分桶", res.meta["bucket_note"])

    def test_both_iso_week_no_mismatch(self):
        res = align_pair(_papers(), _returns(), _spec(), _spec())
        self.assertEqual(res.meta["bucket_mismatch_days"], 0)


class TestContractErrors(unittest.TestCase):
    def test_missing_field_raises(self):
        for fld in ("granularity", "basis", "unit", "window_start", "window_end", "source_bucket"):
            with self.subTest(field=fld):
                bad = _spec(**{fld: ""})
                with self.assertRaises(AlignContractError) as ctx:
                    align_pair(_papers(), _returns(), bad, _spec())
                self.assertIn(fld, str(ctx.exception))

    def test_none_spec_raises(self):
        with self.assertRaises(AlignContractError):
            align_pair(_papers(), _returns(), None, _spec())

    def test_non_weekly_granularity_rejected(self):
        with self.assertRaises(AlignContractError) as ctx:
            align_pair(_papers(), _returns(), _spec(granularity="daily"), _spec())
        self.assertIn("不允许上采样", str(ctx.exception))

    def test_unknown_bucket_rejected(self):
        with self.assertRaises(AlignContractError):
            align_pair(_papers(), _returns(), _spec(source_bucket="monthly"), _spec())

    def test_bad_window_rejected(self):
        with self.assertRaises(AlignContractError):
            align_pair(_papers(), _returns(),
                       _spec(window_start="2026-12-31", window_end="2026-01-01"), _spec())


class TestSeriesEdgeCases(unittest.TestCase):
    def test_empty_series_raises(self):
        empty = pd.Series([], index=pd.DatetimeIndex([]), dtype="float64")
        with self.assertRaises(AlignContractError) as ctx:
            align_pair(empty, _returns(), _spec(), _spec())
        self.assertIn("空序列", str(ctx.exception))

    def test_missing_weeks_kept_as_nan(self):
        lead = _papers().copy()
        lead.loc[pd.Timestamp("2026-03-11")] = float("nan")
        res = align_pair(lead, _returns(), _spec(), _spec())
        self.assertEqual(len(res.frame), 3)
        self.assertEqual(res.meta["missing_in_grid"]["lead"], 1)
        self.assertEqual(res.meta["missing_in_grid"]["lag"], 0)
        self.assertTrue(pd.isna(res.frame["lead"].iloc[1]))
        # 不插补：缺失仍是缺失
        self.assertEqual(res.frame["lead"].notna().sum(), 2)

    def test_window_trims_outside_points(self):
        lead = pd.concat([_papers(), pd.Series([1.0], index=pd.to_datetime(["2027-01-06"]))])
        res = align_pair(lead, _returns(), _spec(window_end="2026-12-31"), _spec())
        self.assertEqual(res.meta["series"]["lead"]["dropped_outside_window"], 1)

    def test_duplicate_week_rejected(self):
        lead = pd.concat([
            pd.Series([10.0], index=pd.to_datetime(["2026-03-03"])),
            pd.Series([20.0], index=pd.to_datetime(["2026-03-05"])),
        ])
        with self.assertRaises(AlignContractError) as ctx:
            align_pair(lead, _returns(), _spec(), _spec())
        self.assertIn("重复标签", str(ctx.exception))

    def test_non_datetime_index_rejected(self):
        bad = pd.Series([1.0, 2.0], index=[1, 2])
        with self.assertRaises(AlignContractError):
            align_pair(bad, _returns(), _spec(), _spec())

    def test_no_overlap_raises(self):
        late = pd.Series([0.1], index=pd.to_datetime(["2026-06-07"]))
        early_lead = pd.Series([1.0], index=pd.to_datetime(["2026-01-05"]))
        with self.assertRaises(AlignContractError) as ctx:
            align_pair(early_lead, late,
                       _spec(window_start="2025-01-01", window_end="2026-03-31"),
                       _spec(window_start="2026-05-01", window_end="2026-12-31"))
        self.assertIn("没有交集", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
