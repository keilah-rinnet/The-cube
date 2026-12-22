"""
Generates SYNTHETIC XAUUSD-like OHLCV data purely so the pipeline can be
tested end-to-end in this environment (no live market data access here).

DO NOT trust backtest results run on this data as a signal of real edge -
it's a random walk with injected volatility clustering, not real gold
price action. Before trusting any results, replace this with real
historical data (see README for how to pull real OANDA/broker data).
"""

import numpy as np
import pandas as pd


def generate_synthetic_ohlcv(n_bars: int = 3000, timeframe_minutes: int = 60,
                              start_price: float = 1800.0, seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    dt_index = pd.date_range("2023-01-01", periods=n_bars, freq=f"{timeframe_minutes}min")

    # volatility clustering via a simple GARCH-ish process
    vol = np.zeros(n_bars)
    vol[0] = 1.0
    for i in range(1, n_bars):
        vol[i] = 0.94 * vol[i - 1] + 0.06 * abs(rng.normal(0, 1.2))
    vol = 0.6 + vol  # floor

    returns = rng.normal(0, 0.0009, n_bars) * vol
    # inject mild trend regimes so swing structure isn't pure noise
    regime_len = 150
    for start in range(0, n_bars, regime_len):
        drift = rng.choice([-1, 1]) * rng.uniform(0.00005, 0.00025)
        end = min(start + regime_len, n_bars)
        returns[start:end] += drift

    close = start_price * np.exp(np.cumsum(returns))

    open_ = np.empty(n_bars)
    open_[0] = start_price
    open_[1:] = close[:-1]

    high = np.empty(n_bars)
    low = np.empty(n_bars)
    for i in range(n_bars):
        wick = abs(rng.normal(0, 0.0006)) * close[i] * vol[i]
        high[i] = max(open_[i], close[i]) + wick * rng.uniform(0.3, 1.2)
        low[i] = min(open_[i], close[i]) - wick * rng.uniform(0.3, 1.2)

    volume = rng.integers(100, 5000, n_bars)

    df = pd.DataFrame({
        "open": open_, "high": high, "low": low, "close": close, "volume": volume,
    }, index=dt_index)
    df.index.name = "time"
    return df


def resample_to_daily(df: pd.DataFrame) -> pd.DataFrame:
    daily = df.resample("1D").agg({
        "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum",
    }).dropna()
    return daily
