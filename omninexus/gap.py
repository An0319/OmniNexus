# -*- coding: utf-8 -*-
"""omninexus.gap —— 落差：当前值、应有值、差、区间。

口径 owner：`docs/落差口径.md`（基线方法、窗口、最小样本、预测区间公式与失效条件）。
本模块只做装配与计算，不另抄一份公式说明，也不新增判定线：

- 输入只接 `align.AlignResult` 与 `transmit()` 的输出；`k` 只取 `transmit.lag_weeks`，
  本层不重新挑滞后；`verdict` 原样带出，本层不重判（R6）。
- 标准化复用 `core.roll_z`（52 周 / 最小期 26 周）；窗口 52 周与成对样本 `> 30`
  分别复用 `core.DEFAULT_Z_ROLL` 与 `core.xcorr` 的同一条线。
- 区间是预测区间（以 `expected` 为中心），只作量级参考，不参与任何判定（口径第 6 节）。

输出字段见口径第 5 节：顶层 `expected` 落在 `rows[*]`，与 `actual` / `gap` / `ci` 同行；
整表无解时 `status="no_baseline"`、`rows` 为空、`reason` 非空。
"""
from __future__ import annotations

import math
from statistics import NormalDist

import pandas as pd

from .align import AlignResult
from .core import DEFAULT_MIN_PERIODS, DEFAULT_Z_ROLL, roll_z

# 估计窗口固定 52 周，与 roll_z 同一时间尺度（口径 3.2 / 第 4 节）。
WINDOW_WEEKS = DEFAULT_Z_ROLL
# 窗口内成对样本硬门槛：与 core.xcorr 的 `len(pair) > 30` 同一条线（口径 3.2 / 第 4 节）。
PAIR_FLOOR = 30
MIN_PAIRS = PAIR_FLOOR + 1
# 口径 6.1：正态近似分位，不引 scipy。
CI_QUANTILE = NormalDist().inv_cdf(0.975)

REQUIRED_META_KEYS = ("rows", "grid_first", "grid_last", "units")
REQUIRED_TRANSMIT_KEYS = ("chain_id", "lag_weeks", "verdict")


class GapContractError(ValueError):
    """输入、契约或传导输出不满足落差计算的要求。"""


def _require_align(result: AlignResult) -> pd.DataFrame:
    if not isinstance(result, AlignResult):
        raise GapContractError(
            "输入必须是 align.AlignResult（口径第 2 节：不接受调用方自拼的两列）")
    missing = [k for k in REQUIRED_META_KEYS if k not in (result.meta or {})]
    if missing:
        raise GapContractError(f"AlignResult.meta 缺字段：{', '.join(missing)}")
    frame = result.frame
    if not isinstance(frame, pd.DataFrame) or list(frame.columns) != ["lead", "lag"]:
        raise GapContractError("AlignResult.frame 必须是 lead/lag 两列，列序不可换")
    if frame.empty:
        raise GapContractError("AlignResult.frame 为空")
    return frame


def _require_transmit(transmit_out: dict) -> tuple[str, int | None, str]:
    if not isinstance(transmit_out, dict):
        raise GapContractError("transmit_out 必须是 transmit() 的输出（dict）")
    missing = [k for k in REQUIRED_TRANSMIT_KEYS if k not in transmit_out]
    if missing:
        raise GapContractError(
            f"transmit_out 缺字段：{', '.join(missing)}（滞后与判定只能读自 A2 输出）")
    k = transmit_out["lag_weeks"]
    if k is not None and (not isinstance(k, int) or isinstance(k, bool)):
        raise GapContractError(f"transmit_out.lag_weeks 必须是 int 或 None，收到 {k!r}")
    return str(transmit_out["chain_id"]), k, str(transmit_out["verdict"])


def gap(result: AlignResult, transmit_out: dict, *, metric: str) -> dict:
    """按 `docs/落差口径.md` 逐周计算应有值、当前值、差与预测区间。

    `metric` 由调用方传入（如「周收益率」），只用于标注，不参与计算。
    """
    frame = _require_align(result)
    chain_id, k, verdict = _require_transmit(transmit_out)
    n = len(frame)

    out = {
        "status": "no_baseline",
        "chain_id": chain_id,
        "metric": metric,
        "k": k,
        "verdict": verdict,
        "window": {"weeks": WINDOW_WEEKS, "min_pairs": MIN_PAIRS, "rule": f">{PAIR_FLOOR}"},
        "grid": {"first": result.meta["grid_first"], "last": result.meta["grid_last"],
                 "rows": int(result.meta["rows"])},
        "units": result.meta["units"],
        # 口径第 4 节：n_min(k) = 26（得到第一个 z）+ 31（成对样本）+ k = 57 + k
        "n_min_weeks": None if k is None else DEFAULT_MIN_PERIODS + MIN_PAIRS + k,
        "rows": [],
        "latest": None,
        "reason": {},
    }

    if k is None:
        out["reason"] = {
            "code": "NO_LAG",
            "message": "transmit.lag_weeks 为 None（A2 判 NO_DATA），没有滞后可对齐，整表无基线",
            "required": "lag_weeks",
            "actual": None,
        }
        return out
    if k < 0 or k >= n:
        raise GapContractError(f"transmit_out.lag_weeks={k} 越界：序列只有 {n} 周")

    lead_z, lag_z = roll_z(frame["lead"]), roll_z(frame["lag"])
    pair_all = pd.concat([lead_z.shift(k).rename("x"), lag_z.rename("y")], axis=1)

    rows: list[dict] = []
    skipped_short = 0
    skipped_target = 0
    skipped_degenerate = 0
    max_pairs = 0

    for t in range(WINDOW_WEEKS, n):
        window = pair_all.iloc[t - WINDOW_WEEKS:t].dropna()
        m = int(len(window))
        max_pairs = max(max_pairs, m)
        if m <= PAIR_FLOOR:
            skipped_short += 1
            continue

        x_t = lead_z.iloc[t - k] if t - k >= 0 else float("nan")
        y_t = lag_z.iloc[t]
        if pd.isna(x_t) or pd.isna(y_t):
            skipped_target += 1
            continue

        x = window["x"].to_numpy(dtype=float)
        y = window["y"].to_numpy(dtype=float)
        x_bar, y_bar = float(x.mean()), float(y.mean())
        dx = x - x_bar
        sxx = float((dx ** 2).sum())
        if sxx <= 0.0:
            skipped_degenerate += 1
            continue
        slope = float((dx * (y - y_bar)).sum()) / sxx
        intercept = y_bar - slope * x_bar

        # 口径 6.1：同一窗口的残差算预测区间，m ≤ 2 或 s_e 非有限则不出该周。
        residual = y - (intercept + slope * x)
        dof = m - 2
        if dof <= 0:
            skipped_degenerate += 1
            continue
        s_e = math.sqrt(float((residual ** 2).sum()) / dof)
        if not math.isfinite(s_e):
            skipped_degenerate += 1
            continue
        se_pred = s_e * math.sqrt(1.0 + 1.0 / m + (float(x_t) - x_bar) ** 2 / sxx)
        half = CI_QUANTILE * se_pred

        expected = intercept + slope * float(x_t)
        actual = float(y_t)
        y_dev = y - y_bar
        syy = float((y_dev ** 2).sum())
        r2 = (slope * slope * sxx / syy) if syy > 0.0 else 0.0

        expected_r, actual_r = round(expected, 6), round(actual, 6)
        rows.append({
            "week": frame.index[t].date().isoformat(),
            "expected": expected_r,
            "actual": actual_r,
            "gap": round(actual_r - expected_r, 6),
            "ci": {"low": round(expected - half, 6), "high": round(expected + half, 6)},
            "n_fit": m,
            "slope": round(slope, 6),
            "intercept": round(intercept, 6),
            "se_pred": round(se_pred, 6),
            "r2": round(r2, 6),
        })

    if rows:
        out["status"] = "ok"
        out["rows"] = rows
        out["latest"] = rows[-1]
        return out

    if skipped_target > 0:
        code = "NO_TARGET"
        message = ("窗口凑够成对样本的目标周，全部缺少 lead_z[t−k] 或 lag_z[t]；"
                   "目标周缺失不给 0、不插值")
        actual = skipped_target
    else:
        code = "NO_WINDOW"
        message = (f"没有任何一周的估计窗口凑够 {MIN_PAIRS} 条成对样本"
                   f"（{PAIR_FLOOR} 条为硬门槛，不缩短窗口、不降低门槛）")
        actual = max_pairs
    if skipped_degenerate > 0 and skipped_target == 0 and skipped_short == 0:
        code = "NO_WINDOW"
        message = "窗口虽有样本，但自变量无波动或残差自由度不足，所有候选周都不出基线"
        actual = max_pairs
    out["reason"] = {
        "code": code,
        "message": message,
        "required": MIN_PAIRS,
        "actual": actual,
    }
    return out
