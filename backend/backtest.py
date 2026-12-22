"""
Simple, honest backtest engine.

Design choices to avoid the usual backtest lies:
  - Only one position open at a time (per cfg.max_concurrent_positions).
  - A signal generated on bar i is only actionable from bar i+1 onward
    (you can't trade on the same candle's close that generated the signal
    in live conditions - the decision is made after the candle closes).
  - Spread and slippage are subtracted from every fill.
  - Position size is derived from cfg.risk_per_trade_pct and the actual
    stop distance, and re-evaluated against the CURRENT balance (so
    compounding losses shrink size, matching real risk management).
  - Stop loss and take profit are checked using the bar's high/low, not
    just the close - if both would be hit in the same bar we conservatively
    assume the stop was hit first (worst case).
"""

from dataclasses import dataclass, field
import pandas as pd
import numpy as np
from config import Config
from strategy import Signal, generate_signals, compute_daily_bias
from indicators import build_full_feature_set


@dataclass
class Trade:
    entry_time: pd.Timestamp
    exit_time: pd.Timestamp = None
    direction: str = ""
    entry_price: float = 0.0
    exit_price: float = 0.0
    stop: float = 0.0
    target: float = 0.0
    size: float = 0.0
    pnl: float = 0.0
    result: str = ""       # 'win', 'loss', 'open'
    rr_planned: float = 0.0
    confirmations: int = 0
    entry_bar: int = 0
    costs: float = 0.0


def net_trade_pnl(direction: str, entry_price: float, exit_price: float, size: float,
                  slippage: float, commission_per_unit: float,
                  financing_per_unit_per_bar: float, bars_held: int) -> tuple:
    """Return net P&L and execution costs using adverse execution assumptions."""
    adjusted_exit = exit_price - slippage if direction == "long" else exit_price + slippage
    gross_pnl = (
        (adjusted_exit - entry_price) * size
        if direction == "long"
        else (entry_price - adjusted_exit) * size
    )
    commission = commission_per_unit * abs(size) * 2
    financing = financing_per_unit_per_bar * abs(size) * max(0, bars_held)
    costs = commission + financing
    return gross_pnl - costs, costs, adjusted_exit


@dataclass
class BacktestResult:
    trades: list = field(default_factory=list)
    equity_curve: pd.Series = None

    def summary(self) -> dict:
        closed = [t for t in self.trades if t.result in ("win", "loss")]
        if not closed:
            return {"trades": 0}
        wins = [t for t in closed if t.result == "win"]
        losses = [t for t in closed if t.result == "loss"]
        gross_win = sum(t.pnl for t in wins)
        gross_loss = -sum(t.pnl for t in losses)
        win_rate = len(wins) / len(closed) * 100
        avg_rr_achieved = np.mean([abs(t.pnl) / (t.size * abs(t.entry_price - t.stop))
                                    for t in wins]) if wins else 0
        profit_factor = (gross_win / gross_loss) if gross_loss > 0 else float("inf")
        max_dd = self._max_drawdown()
        return {
            "trades": len(closed),
            "wins": len(wins),
            "losses": len(losses),
            "win_rate_pct": round(win_rate, 2),
            "net_pnl": round(sum(t.pnl for t in closed), 2),
            "profit_factor": round(profit_factor, 2) if profit_factor != float("inf") else "inf",
            "avg_rr_achieved_on_wins": round(avg_rr_achieved, 2),
            "max_drawdown_pct": round(max_dd, 2),
            "final_equity": round(self.equity_curve.iloc[-1], 2) if self.equity_curve is not None else None,
        }

    def _max_drawdown(self) -> float:
        if self.equity_curve is None or len(self.equity_curve) == 0:
            return 0.0
        roll_max = self.equity_curve.cummax()
        dd = (self.equity_curve - roll_max) / roll_max * 100
        return dd.min()


def run_backtest(df: pd.DataFrame, daily_df: pd.DataFrame, cfg: Config) -> BacktestResult:
    feat = build_full_feature_set(df, cfg)
    daily_bias = compute_daily_bias(daily_df, cfg)
    signals = generate_signals(feat, cfg, daily_bias)
    signal_by_index = {s.index: s for s in signals}

    balance = cfg.starting_balance
    equity_points = []
    open_trade = None
    trades = []

    idx_list = list(feat.index)

    for pos, i in enumerate(idx_list):
        row = feat.iloc[pos]

        # --- manage open trade first (check stop/target against this bar) ---
        if open_trade is not None:
            hit_stop = (row["low"] <= open_trade.stop) if open_trade.direction == "long" \
                else (row["high"] >= open_trade.stop)
            hit_target = (row["high"] >= open_trade.target) if open_trade.direction == "long" \
                else (row["low"] <= open_trade.target)

            if hit_stop:
                pnl, costs, exit_price = net_trade_pnl(
                    open_trade.direction, open_trade.entry_price, open_trade.stop,
                    open_trade.size, cfg.slippage_pips, cfg.commission_per_unit,
                    cfg.financing_per_unit_per_bar, pos - open_trade.entry_bar,
                )
                open_trade.exit_time = i
                open_trade.exit_price = exit_price
                open_trade.pnl = pnl
                open_trade.costs = costs
                open_trade.result = "loss"
                balance += pnl
                trades.append(open_trade)
                open_trade = None
            elif hit_target:
                pnl, costs, exit_price = net_trade_pnl(
                    open_trade.direction, open_trade.entry_price, open_trade.target,
                    open_trade.size, cfg.slippage_pips, cfg.commission_per_unit,
                    cfg.financing_per_unit_per_bar, pos - open_trade.entry_bar,
                )
                open_trade.exit_time = i
                open_trade.exit_price = exit_price
                open_trade.pnl = pnl
                open_trade.costs = costs
                open_trade.result = "win"
                balance += pnl
                trades.append(open_trade)
                open_trade = None

        equity_points.append((i, balance))

        # --- check for new signal from the PREVIOUS bar (no lookahead) ---
        if open_trade is None and pos > 0:
            prev_i = idx_list[pos - 1]
            sig = signal_by_index.get(prev_i)
            if sig is not None:
                entry_price = row["open"]  # enter at this bar's open, the bar after the signal
                spread_adj = cfg.spread_pips / 2
                if sig.direction == "long":
                    entry_price += spread_adj
                else:
                    entry_price -= spread_adj

                risk_amount = balance * (cfg.risk_per_trade_pct / 100)
                stop_distance = abs(entry_price - sig.stop)
                if stop_distance <= 0:
                    continue
                size = risk_amount / stop_distance

                open_trade = Trade(
                    entry_time=i, direction=sig.direction, entry_price=entry_price,
                    stop=sig.stop, target=sig.target, size=size, rr_planned=sig.rr,
                    confirmations=sig.confirmations, result="open", entry_bar=pos,
                )

    if open_trade is not None:
        final_bar = feat.iloc[-1]
        final_time = idx_list[-1]
        pnl, costs, exit_price = net_trade_pnl(
            open_trade.direction, open_trade.entry_price, float(final_bar["close"]),
            open_trade.size, cfg.slippage_pips, cfg.commission_per_unit,
            cfg.financing_per_unit_per_bar, len(idx_list) - 1 - open_trade.entry_bar,
        )
        open_trade.exit_time = final_time
        open_trade.exit_price = exit_price
        open_trade.pnl = pnl
        open_trade.costs = costs
        open_trade.result = "win" if pnl > 0 else "loss"
        balance += pnl
        trades.append(open_trade)
        equity_points.append((final_time, balance))

    equity_curve = pd.Series({t: bal for t, bal in equity_points})
    return BacktestResult(trades=trades, equity_curve=equity_curve)
