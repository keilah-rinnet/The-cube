"""
Central configuration for the XAU/USD "rinse the banks" style bot.

Every threshold here is a judgment call converting a fuzzy visual concept
from the source material into a precise number. They are NOT holy — tune
them against your own backtests. Defaults are reasonable starting points,
not proven-optimal values.
"""

from dataclasses import dataclass


@dataclass
class Config:
    # --- Data / timeframe ---
    symbol: str = "XAU_USD"
    timeframe: str = "1h"          # entry timeframe (book recommends 30m-1h for gold on this checklist)
    htf_timeframe: str = "4h"      # higher timeframe used for zones / bias
    daily_timeframe: str = "1D"    # daily timeframe used for market structure / bias

    # --- Swing / liquidity detection ---
    swing_lookback: int = 5        # bars each side to confirm a fractal swing high/low
    equal_level_tolerance_pct: float = 0.0007   # ~0.07% of price = "equal highs/lows" tolerance for gold
    liquidity_sweep_min_pips: float = 0.5       # min wick beyond the level to count as a genuine sweep - in PRICE UNITS of the
                                                 # instrument, not literal pips. 0.5 means $0.50 for XAUUSD. For EUR_USD-style
                                                 # pairs (5 decimals) this should be ~0.0005 (5 pips); for JPY pairs (3 decimals)
                                                 # ~0.05. Rescale this when you change `symbol` above - it will not auto-adjust.

    # --- Order blocks / institutional zones ---
    impulsive_move_atr_mult: float = 1.8        # candle range must exceed this * ATR to count as "impulsive"
    order_block_lookback: int = 10              # how many candles back to search for the origin candle

    # --- FU candle (liquidity-grab reversal candle) ---
    fu_requires_prev_high_low_break: bool = True  # must break prior candle's high/low in the reversal direction
    fu_max_wick_body_ratio: float = None          # optional extra filter, left off by default

    # --- Imbalances / fair value gaps ---
    min_gap_atr_mult: float = 0.15   # gap size must exceed this * ATR to count (filters out noise)

    # --- ATR ---
    atr_period: int = 14

    # --- Confirmation checklist (see README) ---
    # The book lists 8 confirmations. We score how many are true and require
    # a minimum score to trade. 8/8 will almost never fire; that's expected -
    # this strategy is designed to be selective, not high-frequency.
    min_confirmations: int = 5      # out of 8 (tune this - it's the main lever)

    # --- Risk management ---
    risk_per_trade_pct: float = 2.0     # % of account risked per trade (book recommends 3-5%, we default lower)
    min_risk_reward: float = 3.0        # only take trades where structural TP implies at least this RR
    max_stop_atr_mult: float = 3.0      # sanity cap: reject trade if required stop is absurdly wide
    max_concurrent_positions: int = 1
    max_signal_age_bars: int = 0        # live entries must come from the latest completed bar
    live_state_path: str = "logs/live_state.json"
    max_entry_deviation_atr_mult: float = 0.5
    bot_tag: str = "rule-based-bot"
    mt5_magic_number: int = 20260723
    max_live_spread_price: float = 0.30
    heartbeat_path: str = "logs/heartbeat.json"
    max_consecutive_errors: int = 5
    retry_base_seconds: int = 5
    retry_max_seconds: int = 300
    daily_loss_limit_pct: float = 3.0
    max_trades_per_day: int = 3
    max_position_pct_of_balance: float = 25.0
    commission_per_unit: float = 0.0
    financing_per_unit_per_bar: float = 0.0
    max_candle_age_minutes: int = 180
    trade_weekends: bool = False
    audit_log_path: str = "logs/audit.jsonl"
    alert_log_path: str = "logs/alerts.jsonl"
    paper_trading: bool = True

    def validate(self):
        """Reject unsafe or internally inconsistent runtime configuration."""
        if not 0 < self.risk_per_trade_pct <= 100:
            raise ValueError("risk_per_trade_pct must be between 0 and 100")
        if self.min_risk_reward <= 0 or self.max_stop_atr_mult <= 0:
            raise ValueError("reward and stop ATR limits must be positive")
        if self.max_concurrent_positions < 1:
            raise ValueError("max_concurrent_positions must be at least 1")
        if self.max_signal_age_bars < 0:
            raise ValueError("max_signal_age_bars cannot be negative")
        if self.max_entry_deviation_atr_mult <= 0 or self.max_live_spread_price <= 0:
            raise ValueError("entry deviation and spread limits must be positive")
        if not 0 < self.daily_loss_limit_pct < 100:
            raise ValueError("daily_loss_limit_pct must be between 0 and 100")
        if self.max_trades_per_day < 1:
            raise ValueError("max_trades_per_day must be at least 1")
        if not 0 < self.max_position_pct_of_balance <= 100:
            raise ValueError("max_position_pct_of_balance must be between 0 and 100")
        if self.max_consecutive_errors < 1:
            raise ValueError("max_consecutive_errors must be at least 1")
        if self.retry_base_seconds <= 0 or self.retry_max_seconds < self.retry_base_seconds:
            raise ValueError("retry delays are invalid")
        if self.commission_per_unit < 0 or self.financing_per_unit_per_bar < 0:
            raise ValueError("backtest costs cannot be negative")
        if self.max_candle_age_minutes <= 0:
            raise ValueError("max_candle_age_minutes must be positive")
        if not isinstance(self.paper_trading, bool):
            raise ValueError("paper_trading must be a boolean")

    # --- Backtest ---
    starting_balance: float = 10_000.0
    spread_pips: float = 0.30           # rough XAUUSD spread IN PRICE UNITS (i.e. $0.30) - for EUR_USD-style pairs this
                                         # should be ~0.00015-0.0002 (1.5-2 pips); rescale per instrument, same as above
    slippage_pips: float = 0.10         # same units/caveat as spread_pips above
