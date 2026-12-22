"""
Implements the book's 8-point confirmation checklist (page 33) as a scoring
function, and turns a high-scoring bar into a concrete trade signal with
entry, stop loss, and take profit.

The 8 confirmations from the book:
  1) Price makes sense on the daily timeframe   -> daily_bias aligned with trade direction
  2) Price is in an institutional zone           -> price inside a recent order block
  3) Liquidity has been taken                    -> an FU candle just fired
  4) We have liquidity to target                 -> an opposing liquidity pool exists ahead
  5) An "FU" scenario has formed                 -> same as #3, kept separate per book's own list
  6) We are awaiting a retest of a FU candle      -> price has returned to the FU candle's range
  7) Price has done an imbalance fill             -> a same-direction FVG was recently filled
  8) We have an imbalance to target               -> an unfilled FVG exists ahead in trade direction

Note #3 and #5 are the same underlying event in the book's own text; we
score them as two separate checklist items anyway to stay faithful to the
book's explicit list, even though it's a bit redundant.
"""

from dataclasses import dataclass
from typing import Optional
import numpy as np
import pandas as pd
from config import Config


@dataclass
class Signal:
    index: pd.Timestamp
    direction: str          # 'long' or 'short'
    entry: float
    stop: float
    target: float
    rr: float
    confirmations: int
    checklist: dict


def compute_daily_bias(daily_df: pd.DataFrame, cfg: Config) -> pd.Series:
    """
    Very simplified daily bias: compares current close to the daily
    swing structure. If the most recent confirmed daily swing broke to
    the upside (higher high made vs prior swing high) -> bullish bias,
    and vice versa. This stands in for the book's 'true market direction
    via liquidity' logic (chapter 3, last lesson) at daily resolution.
    """
    from indicators import find_swing_points
    lookback = 2
    d = find_swing_points(daily_df, lookback=lookback)
    bias = pd.Series(index=d.index, dtype=object)
    last_swing_high = np.nan
    last_swing_low = np.nan
    current_bias = None
    bias[:] = None

    # A fractal swing at position j is only known after `lookback` bars to
    # its right have closed. Because daily candles are labelled at their
    # opening timestamp, the result becomes usable at the next daily bar.
    # Processing the event at that later position prevents the backtest from
    # using future daily candles as if they were already known.
    for confirmation_pos in range(len(d)):
        swing_pos = confirmation_pos - lookback - 1
        if swing_pos >= 0:
            swing = d.iloc[swing_pos]
            if swing["swing_high"]:
                if not np.isnan(last_swing_high) and swing["high"] > last_swing_high:
                    current_bias = "bullish"
                last_swing_high = swing["high"]
            if swing["swing_low"]:
                if not np.isnan(last_swing_low) and swing["low"] < last_swing_low:
                    current_bias = "bearish"
                last_swing_low = swing["low"]
        bias.iloc[confirmation_pos] = current_bias
    return bias


def _daily_bias_at(daily_bias: pd.Series, ts: pd.Timestamp) -> Optional[str]:
    eligible = daily_bias[daily_bias.index <= ts]
    if len(eligible) == 0:
        return None
    return eligible.iloc[-1]


def evaluate_bar(feat: pd.DataFrame, i_pos: int, cfg: Config, daily_bias: pd.Series) -> Optional[Signal]:
    """
    Evaluate a single bar (by positional index i_pos) for a potential
    trade signal. Only called on bars where an FU candle just fired
    (that's the trigger; the other 7 checklist items add/subtract score
    and shape the stop/target).
    """
    idx = feat.index
    i = idx[i_pos]
    row = feat.iloc[i_pos]

    if not (row["fu_bullish"] or row["fu_bearish"]):
        return None

    direction = "long" if row["fu_bullish"] else "short"
    checklist = {}

    # 1) Daily bias alignment
    bias = _daily_bias_at(daily_bias, i)
    checklist["daily_bias_aligned"] = (bias == "bullish" and direction == "long") or \
                                       (bias == "bearish" and direction == "short")

    # 2) Price in an institutional zone (recent order block near current price)
    lookback_window = feat.iloc[max(0, i_pos - 50):i_pos + 1]
    price = row["close"]
    in_ob = False
    if direction == "long":
        obs = lookback_window.dropna(subset=["bull_ob_low", "bull_ob_high"])
        for _, ob in obs.iterrows():
            if ob["bull_ob_low"] * 0.998 <= price <= ob["bull_ob_high"] * 1.002:
                in_ob = True
                break
    else:
        obs = lookback_window.dropna(subset=["bear_ob_low", "bear_ob_high"])
        for _, ob in obs.iterrows():
            if ob["bear_ob_low"] * 0.998 <= price <= ob["bear_ob_high"] * 1.002:
                in_ob = True
                break
    checklist["institutional_zone"] = in_ob

    # 3) Liquidity has been taken (this bar's FU by definition satisfies it)
    checklist["liquidity_taken"] = True

    # 4) Liquidity to target: is there an opposing pool ahead in trade direction?
    if direction == "long":
        targets = feat["liq_high_level"].iloc[:i_pos + 1].dropna()
        target_level = targets.iloc[-1] if len(targets) else None
    else:
        targets = feat["liq_low_level"].iloc[:i_pos + 1].dropna()
        target_level = targets.iloc[-1] if len(targets) else None
    checklist["liquidity_to_target"] = target_level is not None

    # 5) FU scenario formed (same trigger as #3, kept per book's list)
    checklist["fu_formed"] = True

    # 6) Awaiting retest of FU candle - checked at signal-creation time we treat this
    #    bar itself as the FU; retest confirmation is deferred to backtest.py, which
    #    can optionally wait for price to return to the FU candle's range before filling.
    checklist["fu_retest_available"] = True  # informational; enforced by execution mode in backtest

    # 7) Imbalance fill: has a same-direction FVG recently filled? (within last 20 bars)
    recent = feat.iloc[max(0, i_pos - 20):i_pos + 1]
    if direction == "long":
        checklist["imbalance_filled"] = bool(recent["bull_fvg_filled"].any())
    else:
        checklist["imbalance_filled"] = bool(recent["bear_fvg_filled"].any())

    # 8) Imbalance to target: unfilled FVG ahead in trade direction
    if direction == "long":
        unfilled = feat.iloc[:i_pos + 1].dropna(subset=["bull_fvg_low"])
        checklist["imbalance_to_target"] = bool(len(unfilled) > 0 and not unfilled["bull_fvg_filled"].iloc[-1])
    else:
        unfilled = feat.iloc[:i_pos + 1].dropna(subset=["bear_fvg_low"])
        checklist["imbalance_to_target"] = bool(len(unfilled) > 0 and not unfilled["bear_fvg_filled"].iloc[-1])

    score = sum(1 for v in checklist.values() if v)
    if score < cfg.min_confirmations:
        return None

    # --- Build entry / stop / target ---
    entry = row["close"]

    if direction == "long":
        wick_low = row["low"]
        stop = wick_low - (0.05 * row.get("atr", 1.0) if not np.isnan(row.get("atr", np.nan)) else 0.5)
        if target_level is None or target_level <= entry:
            target = entry + (entry - stop) * cfg.min_risk_reward
        else:
            target = target_level
    else:
        wick_high = row["high"]
        stop = wick_high + (0.05 * row.get("atr", 1.0) if not np.isnan(row.get("atr", np.nan)) else 0.5)
        if target_level is None or target_level >= entry:
            target = entry - (stop - entry) * cfg.min_risk_reward
        else:
            target = target_level

    risk = abs(entry - stop)
    reward = abs(target - entry)
    if risk <= 0:
        return None
    rr = reward / risk

    atr_val = row.get("atr", np.nan)
    if not np.isnan(atr_val) and risk > cfg.max_stop_atr_mult * atr_val:
        return None  # stop too wide, reject trade

    if rr < cfg.min_risk_reward:
        return None

    return Signal(
        index=i, direction=direction, entry=entry, stop=stop, target=target,
        rr=rr, confirmations=score, checklist=checklist,
    )


def generate_signals(feat: pd.DataFrame, cfg: Config, daily_bias: pd.Series) -> list:
    signals = []
    for pos in range(len(feat)):
        sig = evaluate_bar(feat, pos, cfg, daily_bias)
        if sig is not None:
            signals.append(sig)
    return signals
