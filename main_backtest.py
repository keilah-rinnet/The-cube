import sys
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from config import Config
from backtest import run_backtest
from sample_data import generate_synthetic_ohlcv, resample_to_daily


def load_data(csv_path: str = None):
    """
    If csv_path is given, loads real OHLCV data (columns: time,open,high,low,close,volume).
    Otherwise falls back to synthetic data for pipeline testing.
    """
    if csv_path:
        df = pd.read_csv(csv_path, parse_dates=["time"], index_col="time")
        df = df.sort_index()
    else:
        print("[!] No CSV supplied - using SYNTHETIC data for pipeline testing only.")
        df = generate_synthetic_ohlcv(n_bars=4000, timeframe_minutes=60)
    daily = resample_to_daily(df)
    return df, daily


def main():
    csv_path = sys.argv[1] if len(sys.argv) > 1 else None
    cfg = Config()
    os.makedirs("logs", exist_ok=True)

    df, daily_df = load_data(csv_path)
    print(f"Loaded {len(df)} bars ({df.index[0]} to {df.index[-1]}), "
          f"{len(daily_df)} daily bars.")

    result = run_backtest(df, daily_df, cfg)
    summary = result.summary()

    print("\n=== Backtest Summary ===")
    for k, v in summary.items():
        print(f"{k}: {v}")

    if summary.get("trades", 0) > 0:
        trade_rows = []
        for t in result.trades:
            trade_rows.append({
                "entry_time": t.entry_time, "exit_time": t.exit_time,
                "direction": t.direction, "entry": round(t.entry_price, 2),
                "exit": round(t.exit_price, 2), "stop": round(t.stop, 2),
                "target": round(t.target, 2), "size": round(t.size, 4),
                "pnl": round(t.pnl, 2), "result": t.result,
                "rr_planned": round(t.rr_planned, 2), "confirmations": t.confirmations,
            })
        trades_df = pd.DataFrame(trade_rows)
        trades_df.to_csv("logs/trades.csv", index=False)
        print(f"\nTrade log written to logs/trades.csv ({len(trades_df)} trades)")

        # equity curve plot
        fig, ax = plt.subplots(figsize=(10, 5))
        result.equity_curve.plot(ax=ax)
        ax.set_title("Equity Curve")
        ax.set_ylabel("Account Balance ($)")
        ax.set_xlabel("Time")
        fig.tight_layout()
        fig.savefig("logs/equity_curve.png", dpi=120)
        print("Equity curve chart written to logs/equity_curve.png")
    else:
        print("\nNo trades were generated. Try lowering cfg.min_confirmations "
              "or cfg.min_risk_reward in config.py, or check more data / a "
              "different timeframe.")


if __name__ == "__main__":
    main()
