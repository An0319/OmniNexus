# -*- coding: utf-8 -*-
"""omninexus.align —— 把两条不同单位的周频序列落到同一周网格。

定位：**旁路校验器**——只做对照与留痕，不参与任何链的运行时判定；既有链继续走
`run_chain` 的原路径（先标准化、后成对）。定案与前置条件见 `docs/对齐接入记录.md` 第 7 节。

本层只做调度、IO、时间解析与对齐，不含任何判据（R24）：这里不判断「有没有传导」，
也不按语言或品类分支；判据属于规则集，不在本模块。

口径 owner：`docs/对齐口径.md`（四字段契约 + 第 3.4 节桶边界决定）。本模块是 A1-2 的产出，
只新增文件，不改 `omninexus/core.py` / `omninexus/sources.py` 的既有行为；标签归一直接复
用 `core.align_weekday`，不另写一份。

桶边界决定（A1-2 定案；写在这里就是为了不静默）
------------------------------------------------
两个候选：
  A. 自然周桶——`core.to_weekly` 用 `resample("W")` 取周末最后值，桶是 [周一 … 周日]；
  B. 起点七天桶——`sources.fetch_openalex_weekly` 用 `start = end - 7 天` 取数，桶是
     [start, start+7)。

选定 **A：统一到 ISO 周，标签取该周周一**，且**不把任何一条序列重新分桶**。理由：
  1. 两条输入都已是周频聚合值，日内信息在取数侧就丢了。拿聚合值去按另一种边界重分桶，
     等于凭空造出精度，属于假对齐。
  2. 选 B 就得把价格侧从「自然周最后值」改成「起点 + 7 天」滚动窗口，那必须改
     `core.to_weekly` 的既有行为；本轮只许新增文件，且那会动到已判定三条链的历史口径。
  3. 自然周是交易日历上唯一有稳定语义的周边界（周末休市），B 的边界会随抓取当天漂移。

代价（必须声明，不许静默）：来源桶为 B 的序列（OpenAlex 周计数）与 ISO 周对齐后，同一标签
背后的实际区间边界最多相差 1 天；极端情况下相邻两周的计数会被压到同一个 ISO 周标签上。
本模块把这个偏差写进 `AlignResult.meta["bucket_mismatch_days"]`，并要求调用方在 spec 里
显式声明 `source_bucket`——不声明直接报错，不给默认值。
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .core import align_weekday

GRANULARITY_WEEKLY = "weekly"

BUCKET_ISO_WEEK = "iso_week"
BUCKET_ROLLING_7D = "rolling_7d_from_start"
BUCKETS = (BUCKET_ISO_WEEK, BUCKET_ROLLING_7D)

# 两个桶在标签对齐后的最大边界偏差（天）。B 桶比 A 桶最多早/晚一天。
BUCKET_MISMATCH_DAYS = {BUCKET_ISO_WEEK: 0, BUCKET_ROLLING_7D: 1}

SPEC_FIELDS = ("granularity", "basis", "unit", "window_start", "window_end", "source_bucket")


class AlignContractError(ValueError):
    """四字段契约不完整、或序列本身不符合契约时抛出。"""


@dataclass(frozen=True)
class SeriesSpec:
    """一条序列的四字段契约。任何一格为空都不许进对齐。"""

    name: str
    granularity: str          # 粒度：本层只接 "weekly"
    basis: str                # 口径：数是怎么算出来的
    unit: str                 # 单位：量纲
    window_start: str         # 时间窗起点，ISO 日期
    window_end: str           # 时间窗终点，ISO 日期
    source_bucket: str        # 来源桶：iso_week 或 rolling_7d_from_start


@dataclass
class AlignResult:
    frame: pd.DataFrame
    meta: dict = field(default_factory=dict)


def _require_spec(spec: SeriesSpec, side: str) -> None:
    if not isinstance(spec, SeriesSpec):
        raise AlignContractError(f"{side} 缺少四字段契约（SeriesSpec），不许给默认值")
    missing = [f for f in SPEC_FIELDS if not str(getattr(spec, f, "") or "").strip()]
    if missing:
        raise AlignContractError(f"{side} 契约缺字段：{', '.join(missing)}（见 docs/对齐口径.md 第 1 节）")
    if spec.granularity != GRANULARITY_WEEKLY:
        raise AlignContractError(
            f"{side} 粒度为 {spec.granularity!r}：本层只接周频，不允许上采样后当周频证据"
            "（见 docs/对齐口径.md 2.2）")
    if spec.source_bucket not in BUCKETS:
        raise AlignContractError(
            f"{side} 的 source_bucket={spec.source_bucket!r} 不在 {BUCKETS} 之内")
    try:
        start = pd.Timestamp(spec.window_start)
        end = pd.Timestamp(spec.window_end)
    except (ValueError, TypeError) as exc:
        raise AlignContractError(f"{side} 时间窗不是可解析日期：{exc}") from exc
    if start > end:
        raise AlignContractError(f"{side} 时间窗起点晚于终点：{spec.window_start} > {spec.window_end}")


def _normalize(series: pd.Series, spec: SeriesSpec, side: str) -> tuple[pd.Series, dict]:
    _require_spec(spec, side)
    if not isinstance(series, pd.Series):
        raise AlignContractError(f"{side} 不是 pandas.Series")
    if series.empty:
        raise AlignContractError(f"{side} 是空序列：没有可对齐的点")
    if not isinstance(series.index, pd.DatetimeIndex):
        raise AlignContractError(f"{side} 索引不是日期索引，无法按周对齐")

    start = pd.Timestamp(spec.window_start)
    end = pd.Timestamp(spec.window_end)
    in_window = series[(series.index >= start) & (series.index <= end)]
    dropped_outside = int(len(series) - len(in_window))
    if in_window.empty:
        raise AlignContractError(f"{side} 在声明的时间窗 {spec.window_start}~{spec.window_end} 内没有点")

    out = in_window.copy()
    out.index = align_weekday(pd.DatetimeIndex(out.index))
    if out.index.has_duplicates:
        dup = sorted({d.date().isoformat() for d in out.index[out.index.duplicated()]})
        raise AlignContractError(
            f"{side} 归一到 ISO 周后出现重复标签 {dup[:3]}：同一周有两个点，合桶规则未定义，不许自动取平均")
    out = out.sort_index()
    info = {
        "points": int(len(out)),
        "dropped_outside_window": dropped_outside,
        "missing_weeks": int(out.isna().sum()),
        "first": out.index.min().date().isoformat(),
        "last": out.index.max().date().isoformat(),
    }
    return out, info


def align_pair(lead: pd.Series, lag: pd.Series,
               lead_spec: SeriesSpec, lag_spec: SeriesSpec) -> AlignResult:
    """把两条周频序列对齐到同一周网格（标签取该周周一），只保留共同周。

    - 不做单位换算、不做标准化、不做任何统计：单位不同这件事写进 meta，由调用方按
      `docs/对齐口径.md` 2.2 决定允许的变换。
    - 缺失周保留为 NaN，不插补；缺失个数写进 meta。
    """
    lead_w, lead_info = _normalize(lead, lead_spec, "lead")
    lag_w, lag_info = _normalize(lag, lag_spec, "lag")

    frame = pd.concat([lead_w.rename("lead"), lag_w.rename("lag")], axis=1, join="inner")
    if frame.empty:
        raise AlignContractError(
            f"两个时间窗没有交集：lead {lead_info['first']}~{lead_info['last']}，"
            f"lag {lag_info['first']}~{lag_info['last']}")

    mismatch = max(BUCKET_MISMATCH_DAYS[lead_spec.source_bucket],
                   BUCKET_MISMATCH_DAYS[lag_spec.source_bucket])
    meta = {
        "bucket": BUCKET_ISO_WEEK,
        "source_buckets": {"lead": lead_spec.source_bucket, "lag": lag_spec.source_bucket},
        "bucket_mismatch_days": mismatch,
        "bucket_note": (
            "已统一为 ISO 周标签（周一）；未重新分桶。"
            f"最大边界偏差 {mismatch} 天，来源见 docs/对齐口径.md 3.4"
        ),
        "rows": int(len(frame)),
        "grid_first": frame.index.min().date().isoformat(),
        "grid_last": frame.index.max().date().isoformat(),
        "missing_in_grid": {
            "lead": int(frame["lead"].isna().sum()),
            "lag": int(frame["lag"].isna().sum()),
        },
        "rows_dropped_no_overlap": {
            "lead": int(len(lead_w) - len(frame)),
            "lag": int(len(lag_w) - len(frame)),
        },
        "units": {"lead": lead_spec.unit, "lag": lag_spec.unit},
        "units_identical": lead_spec.unit == lag_spec.unit,
        "granularity": {"lead": lead_spec.granularity, "lag": lag_spec.granularity},
        "series": {"lead": lead_info, "lag": lag_info},
    }
    return AlignResult(frame=frame, meta=meta)
