# -*- coding: utf-8 -*-
"""A1-3 的执行面：用 omninexus/align.py 真跑两对领域，核对映射表和函数行为一致。

第一对 = chains/chain01（论文计数 × 板块周收益率，单位与口径都不同）
第二对 = chains/chain20（美股 .SOX × A 股 sh512480，同为价格周收益率）
映射表说要拒绝的组合，这里必须真的被拒。
"""
import unittest
from pathlib import Path

import pandas as pd
import yaml

from omninexus.align import (AlignContractError, BUCKET_ISO_WEEK,
                             BUCKET_ROLLING_7D, SeriesSpec, align_pair)

ROOT = Path(__file__).resolve().parent.parent


def _chain(name):
    with open(ROOT / "chains" / f"{name}.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _spec(name, unit, basis, bucket=BUCKET_ISO_WEEK,
          window_start="2024-01-01", window_end="2026-12-31"):
    return SeriesSpec(name=name, granularity="weekly", basis=basis, unit=unit,
                      window_start=window_start, window_end=window_end,
                      source_bucket=bucket)


def _papers():
    """第一对领先面：论文计数，标签是周三（起点 + 7 天口径）。"""
    idx = pd.to_datetime(["2026-02-04", "2026-02-11", "2026-02-18", "2026-02-25"])
    return pd.Series([210.0, 240.0, 180.0, 260.0], index=idx)


def _em_ret():
    """第一对滞后面：板块周收益率，标签是周日（resample("W")）。"""
    idx = pd.to_datetime(["2026-02-08", "2026-02-15", "2026-02-22", "2026-03-01"])
    return pd.Series([0.012, 0.030, -0.018, 0.005], index=idx)


def _sox_ret():
    """第二对领先面：美股指数周收益率。"""
    idx = pd.to_datetime(["2026-02-08", "2026-02-15", "2026-02-22", "2026-03-01"])
    return pd.Series([0.041, -0.027, 0.015, 0.008], index=idx)


def _a_share_ret():
    """第二对滞后面：A 股 ETF 周收益率。"""
    idx = pd.to_datetime(["2026-02-08", "2026-02-15", "2026-02-22", "2026-03-01"])
    return pd.Series([0.009, 0.021, -0.004, 0.017], index=idx)


class TestPairOneCountVsReturn(unittest.TestCase):
    """第一对：单位与口径都不同 → 变换后可对齐（只标不换）。"""

    def setUp(self):
        self.res = align_pair(
            _papers(), _em_ret(),
            _spec("papers", "篇/周", "关键词命中条数，按发表日期落桶", BUCKET_ROLLING_7D),
            _spec("sector_ret", "比率", "板块指数收盘价周收益率"))

    def test_same_grid(self):
        self.assertEqual(len(self.res.frame), 4)
        self.assertTrue(all(d.dayofweek == 0 for d in self.res.frame.index))

    def test_units_flagged_not_converted(self):
        self.assertFalse(self.res.meta["units_identical"])
        self.assertEqual(self.res.meta["units"], {"lead": "篇/周", "lag": "比率"})
        # 值一个都没被缩放：对齐层只对齐网格
        self.assertEqual(self.res.frame["lead"].tolist(), [210.0, 240.0, 180.0, 260.0])
        self.assertEqual(self.res.frame["lag"].tolist(), [0.012, 0.030, -0.018, 0.005])

    def test_bucket_mismatch_recorded(self):
        self.assertEqual(self.res.meta["bucket_mismatch_days"], 1)


class TestPairTwoIndexVsEtf(unittest.TestCase):
    """第二对：四字段全同 → 可直接对齐。"""

    def setUp(self):
        self.res = align_pair(
            _sox_ret(), _a_share_ret(),
            _spec(".SOX", "比率", "美股指数收盘价周收益率"),
            _spec("sh512480", "比率", "A股ETF收盘价周收益率"))

    def test_directly_alignable(self):
        self.assertTrue(self.res.meta["units_identical"])
        self.assertEqual(self.res.meta["bucket_mismatch_days"], 0)
        self.assertEqual(len(self.res.frame), 4)

    def test_values_line_up_week_by_week(self):
        self.assertEqual(self.res.frame["lead"].tolist(), [0.041, -0.027, 0.015, 0.008])
        self.assertEqual(self.res.frame["lag"].tolist(), [0.009, 0.021, -0.004, 0.017])

    def test_same_bucket_iso_week(self):
        self.assertEqual(self.res.meta["bucket"], BUCKET_ISO_WEEK)
        self.assertEqual(self.res.meta["source_buckets"], {"lead": "iso_week", "lag": "iso_week"})


class TestMappingTableRejections(unittest.TestCase):
    """映射表第 4 节写明「抛 AlignContractError」的组合，这里逐条真跑。"""

    def test_daily_granularity_rejected(self):
        bad = SeriesSpec(name="daily", granularity="daily", basis="收盘价",
                         unit="比率", window_start="2024-01-01",
                         window_end="2026-12-31", source_bucket=BUCKET_ISO_WEEK)
        with self.assertRaises(AlignContractError) as ctx:
            align_pair(_sox_ret(), _a_share_ret(), bad, _spec("x", "比率", "收盘价"))
        self.assertIn("不允许上采样", str(ctx.exception))

    def test_duplicate_week_rejected(self):
        lead = pd.concat([
            pd.Series([1.0], index=pd.to_datetime(["2026-02-03"])),
            pd.Series([2.0], index=pd.to_datetime(["2026-02-05"])),
        ])
        with self.assertRaises(AlignContractError) as ctx:
            align_pair(lead, _a_share_ret(), _spec("dup", "比率", "收盘价"),
                       _spec("x", "比率", "收盘价"))
        self.assertIn("重复标签", str(ctx.exception))

    def test_no_overlap_rejected(self):
        early = pd.Series([1.0], index=pd.to_datetime(["2026-01-05"]))
        late = pd.Series([1.0], index=pd.to_datetime(["2026-06-07"]))
        with self.assertRaises(AlignContractError) as ctx:
            align_pair(early, late, _spec("a", "比率", "x"), _spec("b", "比率", "x"))
        self.assertIn("没有交集", str(ctx.exception))

    def test_missing_field_rejected(self):
        bad = _spec("no-unit", "", "收盘价")
        with self.assertRaises(AlignContractError) as ctx:
            align_pair(_sox_ret(), _a_share_ret(), bad, _spec("b", "比率", "收盘价"))
        self.assertIn("unit", str(ctx.exception))


class TestChainsBehindTheTable(unittest.TestCase):
    """映射表引用的出处必须真的在配置里，不能只写在文档里。"""

    def test_chain01_shape(self):
        c = _chain("chain01")
        self.assertEqual(c["lead"]["source"], "openalex")
        self.assertEqual(c["lag"]["source"], "em_sector")
        self.assertEqual(c["lead"]["params"]["keywords"][0], "large language model")

    def test_chain20_shape(self):
        c = _chain("chain20")
        self.assertEqual(c["lead"]["source"], "us_index")
        self.assertEqual(c["lag"]["source"], "index_proxy")
        # R2：登记口径是固定指数，禁止降到同主题板块
        self.assertIs(c["lag"]["params"]["try_em"], False)

    def test_chain20_k0_not_tradable(self):
        """R1：k=0 在滞后范围里，但不在通过窗口里——同周同位只作前视诊断。"""
        c = _chain("chain20")
        self.assertEqual(c["judgement"]["lag_range"][0], 0)
        self.assertEqual(c["judgement"]["pass_window"][0], 1)


if __name__ == "__main__":
    unittest.main()
