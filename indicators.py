"""
Pattern detection: translates the book's visual concepts into precise,
back-testable rules. Each function documents which concept it implements
and exactly how the fuzzy definition was made numeric.

All functions operate on a pandas DataFrame with columns:
    ['open', 'high', 'low', 'close', 'volume']
indexed by datetime, sorted ascending, one row per candle.

IMPORTANT: every function here only uses data up to and including the
current bar (no lookahead), EXCEPT where explicitly noted (e.g. swing
point confirmation inherently needs bars *after* the swing to confirm it -
this is handled correctly in backtest.py by only "activating" a swing
point once it's confirmable, not before).
"""

import numpy as np
import pandas as pd
from config import Config


def atr(df: pd.DataFrame, period: int) -> pd.Series:
    high, low, close = df["high"], df["low"], df["close"]
    prev_close = close.shift(1)
    tr = pd.concat([
        high - low,
        (high - prev_close).abs(),
        (low - prev_close).abs(),
    ], axis=1).max(axis=1)
    return tr.rolling(period, min_periods=period).mean()


def find_swing_points(df: pd.DataFrame, lookback: int) -> pd.DataFrame:
    """
    Concept: 'Retail support & resistance zones' / liquidity points.
    A swing high = a candle whose high is the max within [i-lookback, i+lookback].
    A swing low  = a candle whose low is the min within [i-lookback, i+lookback].

    Returns df with added boolean columns 'swing_high', 'swing_low'.
    Note: a swing point at index i is only *confirmable* once you have
    `lookback` bars after it - the backtest engine respects this.
    """
    out = df.copy()
    highs, lows = df["high"].values, df["low"].values
    n = len(df)
    swing_high = np.zeros(n, dtype=bool)
    swing_low = np.zeros(n, dtype=bool)

    for i in range(lookback, n - lookback):
        window_h = highs[i - lookback:i + lookback + 1]
        window_l = lows[i - lookback:i + lookback + 1]
        if highs[i] == window_h.max() and np.argmax(window_h) == lookback:
            swing_high[i] = True
        if lows[i] == window_l.min() and np.argmin(window_l) == lookback:
            swing_low[i] = True

    out["swing_high"] = swing_high
    out["swing_low"] = swing_low
    return out


def find_liquidity_pools(df: pd.DataFrame, cfg: Config) -> pd.DataFrame:
    """
    Concept: 'What is liquidity?' / equal highs & lows / doji highs & lows.
    A liquidity pool = a swing high/low level that is either:
      (a) touched more than once within tolerance (equal highs/lows,
          double top/bottom in the book), or
      (b) a single prominent swing point (still valid liquidity, just
          "thinner" - single-touch levels are weaker liquidity than
          double/triple touches, which we score via `pool_strength`).

    Returns df with 'liq_high_level', 'liq_low_level', 'pool_strength'
    marking, on the bar where a pool is last confirmed, the price level
    and how many times it was touched.
    """
    out = find_swing_points(df, cfg.swing_lookback)
    tol = cfg.equal_level_tolerance_pct

    swing_high_idx = out.index[out["swing_high"]]
    swing_low_idx = out.index[out["swing_low"]]

    def cluster(levels_idx, price_col):
        """Group nearby swing levels into pools, return list of (level, touches, last_idx)."""
        levels = sorted([(out.loc[i, price_col], i) for i in levels_idx], key=lambda x: x[1])
        pools = []
        for price, idx in levels:
            placed = False
            for pool in pools:
                if abs(price - pool["level"]) / pool["level"] <= tol:
                    pool["level"] = (pool["level"] * pool["touches"] + price) / (pool["touches"] + 1)
                    pool["touches"] += 1
                    pool["last_idx"] = idx
                    placed = True
                    break
            if not placed:
                pools.append({"level": price, "touches": 1, "last_idx": idx})
        return pools

    high_pools = cluster(swing_high_idx, "high")
    low_pools = cluster(swing_low_idx, "low")

    out["liq_high_level"] = np.nan
    out["liq_high_strength"] = 0
    out["liq_low_level"] = np.nan
    out["liq_low_strength"] = 0

    for pool in high_pools:
        out.loc[pool["last_idx"], "liq_high_level"] = pool["level"]
        out.loc[pool["last_idx"], "liq_high_strength"] = pool["touches"]
    for pool in low_pools:
        out.loc[pool["last_idx"], "liq_low_level"] = pool["level"]
        out.loc[pool["last_idx"], "liq_low_strength"] = pool["touches"]

    return out


def find_order_blocks(df: pd.DataFrame, cfg: Config) -> pd.DataFrame:
    """
    Concept: 'Institutional zones' / order block.
    Definition used: the last opposite-colored candle before an impulsive
    move (impulsive = single-candle range > impulsive_move_atr_mult * ATR).

      - Bullish order block: last bearish (red) candle before an impulsive
        UP candle. Zone = [body_low, body_high] of that red candle (book
        says "only include the body ... for maximum accuracy").
      - Bearish order block: last bullish (green) candle before an
        impulsive DOWN candle.

    Returns df with 'bull_ob_low', 'bull_ob_high', 'bear_ob_low', 'bear_ob_high'
    set on the impulsive candle that confirms the order block (NaN otherwise).
    The zone is deliberately not written onto the earlier origin candle: doing
    that would make a backtest use information that was only discovered later.
    """
    out = df.copy()
    a = atr(out, cfg.atr_period)
    out["atr"] = a
    rng = out["high"] - out["low"]
    is_impulsive = rng > (cfg.impulsive_move_atr_mult * out["atr"])
    is_up_candle = out["close"] > out["open"]
    is_down_candle = out["close"] < out["open"]

    out["bull_ob_low"] = np.nan
    out["bull_ob_high"] = np.nan
    out["bear_ob_low"] = np.nan
    out["bear_ob_high"] = np.nan

    n = len(out)
    for i in range(1, n):
        if not is_impulsive.iloc[i]:
            continue
        if is_up_candle.iloc[i]:
            # search backward for last bearish (red) candle
            for j in range(i - 1, max(i - cfg.order_block_lookback, 0) - 1, -1):
                if out["close"].iloc[j] < out["open"].iloc[j]:
                    body_low = min(out["open"].iloc[j], out["close"].iloc[j])
                    body_high = max(out["open"].iloc[j], out["close"].iloc[j])
                    out.iloc[i, out.columns.get_loc("bull_ob_low")] = body_low
                    out.iloc[i, out.columns.get_loc("bull_ob_high")] = body_high
                    break
        elif is_down_candle.iloc[i]:
            for j in range(i - 1, max(i - cfg.order_block_lookback, 0) - 1, -1):
                if out["close"].iloc[j] > out["open"].iloc[j]:
                    body_low = min(out["open"].iloc[j], out["close"].iloc[j])
                    body_high = max(out["open"].iloc[j], out["close"].iloc[j])
                    out.iloc[i, out.columns.get_loc("bear_ob_low")] = body_low
                    out.iloc[i, out.columns.get_loc("bear_ob_high")] = body_high
                    break

    return out


def find_imbalances(df: pd.DataFrame, cfg: Config) -> pd.DataFrame:
    """
    Concept: 'Imbalances' (fair value gaps).
    3-candle pattern at index i (middle candle = i-1):
      Bullish FVG: low[i] > high[i-2]   -> gap = [high[i-2], low[i]]
      Bearish FVG: high[i] < low[i-2]   -> gap = [high[i], low[i-2]]
    Gap must exceed min_gap_atr_mult * ATR to filter out noise.

    Returns df with 'bull_fvg_low','bull_fvg_high','bear_fvg_low','bear_fvg_high'
    set on the bar `i` (the third candle, when the gap is confirmed) and
    'bull_fvg_filled' / 'bear_fvg_filled' booleans tracking whether price
    has since traded back into that specific gap (updated forward).
    """
    out = df.copy()
    a = atr(out, cfg.atr_period) if "atr" not in out.columns else out["atr"]
    out["atr"] = a

    out["bull_fvg_low"] = np.nan
    out["bull_fvg_high"] = np.nan
    out["bear_fvg_low"] = np.nan
    out["bear_fvg_high"] = np.nan

    n = len(out)
    open_gaps = []  # list of dicts: {type, low, high, created_idx, filled}

    bull_filled = np.zeros(n, dtype=bool)
    bear_filled = np.zeros(n, dtype=bool)

    for i in range(2, n):
        min_gap = cfg.min_gap_atr_mult * (out["atr"].iloc[i] if not np.isnan(out["atr"].iloc[i]) else 0)

        # bullish FVG
        if out["low"].iloc[i] > out["high"].iloc[i - 2]:
            gap_size = out["low"].iloc[i] - out["high"].iloc[i - 2]
            if gap_size > min_gap:
                out.iloc[i, out.columns.get_loc("bull_fvg_low")] = out["high"].iloc[i - 2]
                out.iloc[i, out.columns.get_loc("bull_fvg_high")] = out["low"].iloc[i]
                open_gaps.append({"type": "bull", "low": out["high"].iloc[i - 2],
                                   "high": out["low"].iloc[i], "created": i, "filled": False})

        # bearish FVG
        if out["high"].iloc[i] < out["low"].iloc[i - 2]:
            gap_size = out["low"].iloc[i - 2] - out["high"].iloc[i]
            if gap_size > min_gap:
                out.iloc[i, out.columns.get_loc("bear_fvg_low")] = out["high"].iloc[i]
                out.iloc[i, out.columns.get_loc("bear_fvg_high")] = out["low"].iloc[i - 2]
                open_gaps.append({"type": "bear", "low": out["high"].iloc[i],
                                   "high": out["low"].iloc[i - 2], "created": i, "filled": False})

        # check fills using current candle's range against all still-open gaps
        for g in open_gaps:
            if g["filled"] or g["created"] >= i:
                continue
            price_traded_into_gap = out["low"].iloc[i] <= g["high"] and out["high"].iloc[i] >= g["low"]
            if price_traded_into_gap:
                g["filled"] = True

        if any(g["type"] == "bull" and g["filled"] and g["created"] <= i for g in open_gaps):
            bull_filled[i] = True
        if any(g["type"] == "bear" and g["filled"] and g["created"] <= i for g in open_gaps):
            bear_filled[i] = True

    out["bull_fvg_filled"] = bull_filled
    out["bear_fvg_filled"] = bear_filled
    return out


def find_fu_candles(df: pd.DataFrame, cfg: Config, liq_df: pd.DataFrame) -> pd.DataFrame:
    """
    Concept: 'FU candles' - the book's core reversal signal.
    Two conditions must both be true for candle i:
      1) It TAKES LIQUIDITY: its wick exceeds a known liquidity pool level
         (a prior swing high for a bearish FU, prior swing low for a
         bullish FU) by at least `liquidity_sweep_min_pips`, but the
         candle's CLOSE comes back inside (rejects the level - it's a
         sweep, not a clean breakout).
      2) It BREAKS the high/low of the previous candle in the reversal
         direction (bullish FU closes above previous candle's high after
         sweeping a low; bearish FU closes below previous candle's low
         after sweeping a high).

    Returns df with boolean columns 'fu_bullish', 'fu_bearish' and the
    swept level in 'fu_swept_level'.
    """
    out = df.copy()
    out["fu_bullish"] = False
    out["fu_bearish"] = False
    out["fu_swept_level"] = np.nan

    # collect confirmed liquidity levels chronologically (level, strength, confirmed_at_idx)
    high_pools = liq_df.dropna(subset=["liq_high_level"])[["liq_high_level"]]
    low_pools = liq_df.dropna(subset=["liq_low_level"])[["liq_low_level"]]

    n = len(out)
    idx_list = list(out.index)

    for pos in range(1, n):
        i = idx_list[pos]
        prev_i = idx_list[pos - 1]

        # only use liquidity pools confirmed at or before this bar
        available_highs = high_pools.loc[high_pools.index <= i, "liq_high_level"]
        available_lows = low_pools.loc[low_pools.index <= i, "liq_low_level"]

        row = out.loc[i]
        prev = out.loc[prev_i]

        # bearish FU: sweep a swing high, close back below it, and break prev candle's low
        if len(available_highs) > 0:
            nearest_high = available_highs.iloc[(available_highs - row["high"]).abs().argmin()] \
                if len(available_highs) else None
            for level in available_highs.tail(5):  # check a few recent levels, not just nearest
                swept = row["high"] > level + cfg.liquidity_sweep_min_pips and row["close"] < level
                breaks_prev = row["close"] < prev["low"] if cfg.fu_requires_prev_high_low_break else True
                if swept and breaks_prev:
                    out.loc[i, "fu_bearish"] = True
                    out.loc[i, "fu_swept_level"] = level
                    break

        # bullish FU: sweep a swing low, close back above it, and break prev candle's high
        if len(available_lows) > 0:
            for level in available_lows.tail(5):
                swept = row["low"] < level - cfg.liquidity_sweep_min_pips and row["close"] > level
                breaks_prev = row["close"] > prev["high"] if cfg.fu_requires_prev_high_low_break else True
                if swept and breaks_prev:
                    out.loc[i, "fu_bullish"] = True
                    out.loc[i, "fu_swept_level"] = level
                    break

    return out


def build_full_feature_set(df: pd.DataFrame, cfg: Config) -> pd.DataFrame:
    """Runs the full pipeline and returns one DataFrame with all signal columns attached."""
    df = df.copy()
    liq = find_liquidity_pools(df, cfg)
    ob = find_order_blocks(df, cfg)
    fvg = find_imbalances(ob, cfg)
    fu = find_fu_candles(fvg, cfg, liq)

    # merge liquidity columns in (fu already carries ob + fvg columns forward)
    for col in ["liq_high_level", "liq_high_strength", "liq_low_level", "liq_low_strength",
                "swing_high", "swing_low"]:
        fu[col] = liq[col]

    return fu
