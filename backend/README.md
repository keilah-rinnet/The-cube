# XAU/USD Rule-Based Trading Bot

Implements the checklist-based strategy from your notes (liquidity sweeps,
order blocks, "FU" reversal candles, imbalances/FVGs, and daily-bias
confirmation) as a backtestable, and eventually live/paper-tradeable, bot.

## Files

| File | Purpose |
|---|---|
| `config.py` | Every tunable threshold, in one place. Start here. |
| `indicators.py` | Converts the book's visual patterns into precise numeric rules |
| `strategy.py` | Scores the 8-point confirmation checklist, builds entry/stop/target |
| `backtest.py` | Event-driven backtest engine (no lookahead, spread/slippage included) |
| `sample_data.py` | **Synthetic** data generator, for pipeline testing only |
| `main_backtest.py` | Run a backtest from the command line |
| `broker_oanda.py` | OANDA v20 REST API connector (data + order placement) |
| `live_runner.py` | Polls for new candles and trades signals live/paper |

## Quick start (backtest on synthetic data)

```bash
pip install -r requirements.txt
python3 main_backtest.py
```

For MT5 support on Windows, use a Python version supported by the installed
MetaTrader5 package and install the optional adapter dependencies separately:

```bash
pip install -r requirements-mt5.txt
```

To run the automated tests:

```bash
pip install -r requirements-dev.txt
pytest
```

This uses synthetic random-walk data so you can confirm the pipeline runs
and see what the output looks like. **Do not draw any conclusion about
the strategy's edge from this** - it's not real gold price action.

## Using real data

Two options:

**A) Export historical candles you already have** (e.g. from TradingView,
MetaTrader, or your broker platform) as a CSV with columns:
`time,open,high,low,close,volume`, then run:

```bash
python3 main_backtest.py path/to/your_data.csv
```

**B) Pull data from OANDA directly.** Sign up for a free OANDA account,
generate an API token, set the environment variables described in
`broker_oanda.py`, then:

```python
from broker_oanda import OandaBroker
broker = OandaBroker()
df = broker.get_candles("XAU_USD", "H1", count=5000)
df.to_csv("data/xauusd_1h.csv")
```

OANDA's practice API generally gives a couple of years of history per
call (paginate with the `count`/`from`/`to` params for more - see their
docs). I could not test this call from this sandbox (no network access to
OANDA's API here), so verify it works before relying on it.

## How each book concept was turned into code (and where I made judgment calls)

The source material describes everything visually ("an odd bearish candle
before a big move," "a beautiful reaction," "keep a small stop loss").
None of that is precise enough to code directly, so here's exactly what
each function does and where I had to pick a number:

- **Swing highs/lows** (`find_swing_points`): fractal method, high/low is
  the extreme within `swing_lookback` bars either side. Default 5.
- **Liquidity pools** (`find_liquidity_pools`): swing points within
  `equal_level_tolerance_pct` of each other get merged into one pool;
  multiple touches = "stronger" liquidity (book's double top/bottom idea).
- **Order blocks** (`find_order_blocks`): last opposite-color candle
  before a move whose range exceeds `impulsive_move_atr_mult × ATR`. The
  book doesn't define "big move" numerically - I do, via ATR multiple.
- **FU candle** (`find_fu_candles`): wick exceeds a known liquidity level
  by `liquidity_sweep_min_pips`, closes back inside it, AND breaks the
  previous candle's high/low in the reversal direction. Both conditions
  required, matching the book's own two-part definition.
- **Imbalances/FVGs** (`find_imbalances`): standard 3-candle gap
  definition, filtered by `min_gap_atr_mult × ATR` to drop noise the book
  wouldn't have flagged as significant.
- **Confirmation checklist** (`strategy.evaluate_bar`): implements the
  book's own 8-item list (p.33) as boolean checks, sums them, requires
  `min_confirmations` to trade. This is the single biggest lever for
  how selective vs. active the bot is - the book gives no minimum score,
  I chose 5/8 as a starting point.
- **Risk management**: fixed % risk per trade sized off actual stop
  distance (book's "1% rule," though I default lower than their
  recommended 3-5% - your call, it's in `config.py`).

## Honest assessment before you risk money on this

A few things worth sitting with:

1. **The "banks manipulate retail on purpose" framing in the source
   material is not something this code can verify or refute** - it's a
   narrative, not a testable claim. What the code *does* test is whether
   liquidity-sweep + reversal + imbalance patterns have historically
   preceded profitable moves on your data. Those are different questions.
2. **Backtest overfitting risk is high here.** There are ~10 tunable
   thresholds. It's easy to tune them until synthetic or in-sample data
   looks great and lose that "edge" completely out-of-sample. Split your
   real data into a training period (for tuning) and a held-out test
   period (touched only once, at the end) before trusting any result.
3. **No backtest, however careful, guarantees future performance** -
   especially in forex/gold where spreads, slippage, and broker execution
   quality (all approximated here) matter a lot and vary by broker.
4. I'm not a financial advisor and this isn't financial advice - the
   judgment call on whether/how much of your own money to risk on this
   strategy is entirely yours to make, ideally only after a long forward
   test on a practice account with money you're fully prepared to lose.

## Suggested next steps

1. Get real historical XAUUSD 1h/30m data (at least 1-2 years) and rerun
   `main_backtest.py` against it.
2. Look at `logs/trades.csv` - manually eyeball a handful of trades on a
   real chart (TradingView) to sanity check the FU-candle and
   order-block detection actually matches what you'd draw by hand.
3. Tune `min_confirmations`, `impulsive_move_atr_mult`, and
   `min_risk_reward` in `config.py` against your training period only.
4. Once satisfied, run `live_runner.py` against an OANDA **practice**
   account for weeks/months before ever considering real money.
