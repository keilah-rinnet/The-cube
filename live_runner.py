"""
Live/paper trading loop. Polls OANDA for new completed candles, runs the
same feature pipeline + strategy used in the backtest, and places orders
when a signal appears.

Run this against OANDA_ENV=practice for a long time and compare its
behavior/trade log against a fresh backtest over the same period before
ever considering OANDA_ENV=live. This file was UNTESTED against OANDA's
live API when first written (no network access in the sandbox that built
it) - review broker_oanda.py's docstring, and watch the first several
cycles closely once you do have real network access.

Safety rails included below (tune all of these in the CONSTANTS section):
  - Daily loss limit: stops opening new trades once today's realized loss
    hits a % of starting-of-day balance.
  - Max trades per day: hard cap regardless of signals.
  - Kill switch file: touch a file called STOP to halt the loop before the
    next cycle (checked every iteration, no restart needed to arm it -
    just create the file; delete it to resume).
  - Order size sanity cap: rejects any computed order whose units imply
    more than max_position_pct_of_balance of account balance in notional,
    protects against a bug/bad data producing a wildly oversized trade.
  - Every attempted order (filled or rejected) is appended to
    logs/live_trade_log.csv so you have an audit trail independent of
    OANDA's own history.

Usage (OANDA):
    export BROKER_TYPE=oanda        # default, can be omitted
    export OANDA_API_KEY=...
    export OANDA_ACCOUNT_ID=...
    export OANDA_ENV=practice
    python3 live_runner.py

Usage (MT5 / Exness):
    export BROKER_TYPE=mt5
    export MT5_LOGIN=436608349
    export MT5_PASSWORD=...
    export MT5_SERVER=Exness-MT5Trial9
    export MT5_SYMBOL=XAUUSD        # verify exact name first - see broker_mt5.py
    python3 live_runner.py
    (must run on the same Windows machine as a logged-in MT5 terminal
    with "Allow algo trading" enabled)
"""

import os
import csv
import json
import time
import logging
import datetime as dt
import numpy as np
import pandas as pd

from config import Config
from indicators import build_full_feature_set
from strategy import generate_signals, compute_daily_bias


def make_broker():
    """Selects the broker connector based on BROKER_TYPE (default 'oanda')."""
    broker_type = os.environ.get("BROKER_TYPE", "oanda").lower()
    if broker_type == "mt5":
        from broker_mt5 import MT5Broker
        return MT5Broker()
    elif broker_type == "oanda":
        from broker_oanda import OandaBroker
        return OandaBroker()
    else:
        raise ValueError(f"Unknown BROKER_TYPE '{broker_type}' - use 'oanda' or 'mt5'.")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("live_runner")

POLL_SECONDS = 60 * 5  # check every 5 minutes; adjust relative to your entry timeframe

# --- Safety constants (review these before every run, especially before live) ---
KILL_SWITCH_FILE = "STOP"                 # touch this file to halt the loop before next cycle
LOG_PATH = "logs/live_trade_log.csv"
STATE_PATH = "logs/live_state.json"


def granularity_for(tf: str) -> str:
    mapping = {"5m": "M5", "15m": "M15", "30m": "M30", "1h": "H1", "4h": "H4", "1D": "D"}
    return mapping.get(tf, "H1")


def append_log(row: dict):
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    file_exists = os.path.isfile(LOG_PATH)
    with open(LOG_PATH, "a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(row.keys()), extrasaction="ignore")
        if not file_exists:
            writer.writeheader()
        writer.writerow(row)


def append_jsonl(path: str, event: dict):
    """Append one structured event without exposing credentials."""
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    safe_event = {"time": dt.datetime.now(dt.timezone.utc).isoformat(), **event}
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(safe_event, default=str) + "\n")


def audit_event(cfg: Config, event: str, **details):
    append_jsonl(cfg.audit_log_path, {"event": event, **details})


def alert_event(cfg: Config, level: str, message: str, **details):
    append_jsonl(
        cfg.alert_log_path,
        {"level": level, "message": message, **details},
    )


def load_last_signal_time(path: str = STATE_PATH):
    """Load the last processed signal timestamp, if state exists."""
    return load_live_state(path).get("last_signal_time")


def load_live_state(path: str = STATE_PATH) -> dict:
    """Load persisted live-runner state, returning a safe empty state on failure."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            payload = json.load(f)
        value = payload.get("last_signal_time")
        payload["last_signal_time"] = pd.Timestamp(value) if value else None
        return payload
    except FileNotFoundError:
        return {}
    except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
        log.warning("Could not load live state from %s: %s", path, exc)
        return {}


def save_last_signal_time(signal_time, path: str = STATE_PATH):
    """Atomically persist the last processed signal timestamp."""
    state = load_live_state(path)
    save_live_state(signal_time, state.get("daily_state"), path)


def save_live_state(signal_time, daily_state: dict = None, path: str = STATE_PATH,
                    order_state: dict = None, paper_trading: bool = None):
    """Atomically persist signal and daily risk state."""
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    temporary_path = f"{path}.tmp"
    previous_state = load_live_state(path)
    payload = {
        "last_signal_time": signal_time.isoformat() if signal_time is not None else None,
        "daily_state": daily_state,
        "order_state": order_state,
        "paper_trading": previous_state.get("paper_trading", True)
        if paper_trading is None else paper_trading,
    }
    with open(temporary_path, "w", encoding="utf-8") as f:
        json.dump(payload, f)
    os.replace(temporary_path, path)


def write_heartbeat(path: str, status: str, error: str = None):
    """Write a small operational-health record for monitoring."""
    directory = os.path.dirname(path)
    try:
        if directory:
            os.makedirs(directory, exist_ok=True)
        temporary_path = f"{path}.tmp"
        payload = {
            "time": dt.datetime.now(dt.timezone.utc).isoformat(),
            "status": status,
        }
        if error:
            payload["error"] = error
        with open(temporary_path, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        os.replace(temporary_path, path)
    except OSError as exc:
        log.warning("Could not write heartbeat: %s", exc)


def signal_age_bars(feat: pd.DataFrame, signal) -> int:
    """Return how many completed bars old a signal is relative to ``feat``."""
    try:
        signal_pos = feat.index.get_loc(signal.index)
    except KeyError:
        return len(feat)
    if not isinstance(signal_pos, int):
        return len(feat)
    return len(feat) - 1 - signal_pos


def signal_is_fresh(feat: pd.DataFrame, signal, max_age_bars: int) -> bool:
    """Only allow signals within the configured completed-bar age window."""
    return signal_age_bars(feat, signal) <= max_age_bars


def validate_order_request(signal, quote: dict, atr_value: float, max_entry_deviation_atr_mult: float):
    """Validate signal levels against the current broker quote before submission."""
    try:
        bid = float(quote["bid"])
        ask = float(quote["ask"])
        if bid <= 0 or ask <= 0 or ask < bid:
            return False, "invalid broker quote"
        current_entry = ask if signal.direction == "long" else bid
        if pd.isna(atr_value) or atr_value <= 0:
            return False, "missing or invalid ATR"
        if abs(current_entry - signal.entry) > max_entry_deviation_atr_mult * atr_value:
            return False, "market moved too far from signal entry"
        if signal.direction == "long":
            if signal.stop >= current_entry:
                return False, "long stop is not below current entry"
            if signal.target <= current_entry:
                return False, "long target is not above current entry"
        elif signal.direction == "short":
            if signal.stop <= current_entry:
                return False, "short stop is not above current entry"
            if signal.target >= current_entry:
                return False, "short target is not below current entry"
        else:
            return False, "unknown signal direction"
        return True, "ok"
    except (KeyError, TypeError, ValueError):
        return False, "malformed order request"


def validate_spread(quote: dict, max_spread_price: float):
    """Reject unusable or abnormally wide bid/ask quotes."""
    try:
        bid = float(quote["bid"])
        ask = float(quote["ask"])
    except (KeyError, TypeError, ValueError):
        return False, "malformed broker quote"
    spread = ask - bid
    if bid <= 0 or ask <= 0 or spread <= 0:
        return False, "invalid spread"
    if spread > max_spread_price:
        return False, f"spread {spread:.8f} exceeds limit {max_spread_price:.8f}"
    return True, "ok"


def validate_margin(account_summary: dict):
    """Require a positive broker-reported margin balance before entry."""
    if not isinstance(account_summary, dict):
        return False, "missing account summary"
    for key in ("marginAvailable", "margin_free", "marginFree"):
        if key in account_summary:
            try:
                available = float(account_summary[key])
            except (TypeError, ValueError):
                return False, f"invalid margin value in {key}"
            return (True, "ok") if available > 0 else (False, "no available margin")
    return False, "broker did not report available margin"


def validate_market_data(df: pd.DataFrame, max_candle_age_minutes: int,
                         trade_weekends: bool = False, now=None):
    """Validate that the latest candle is usable for a live decision."""
    required = ["open", "high", "low", "close", "volume"]
    if df is None or df.empty:
        return False, "empty market-data frame"
    if any(column not in df.columns for column in required):
        return False, "market data is missing required OHLCV columns"
    if not df.index.is_monotonic_increasing or df.index.has_duplicates:
        return False, "market-data timestamps are not strictly ordered"
    values = df[required].to_numpy(dtype=float)
    if not np.isfinite(values).all():
        return False, "market data contains non-finite values"
    last_time = pd.Timestamp(df.index[-1])
    current_time = pd.Timestamp(now) if now is not None else pd.Timestamp.now(tz="UTC")
    if last_time.tzinfo is None and current_time.tzinfo is not None:
        current_time = current_time.tz_localize(None)
    elif last_time.tzinfo is not None and current_time.tzinfo is None:
        current_time = current_time.tz_localize("UTC")
    age_minutes = (current_time - last_time).total_seconds() / 60
    if age_minutes < 0 or age_minutes > max_candle_age_minutes:
        return False, f"latest candle is stale ({age_minutes:.1f} minutes old)"
    if not trade_weekends and current_time.weekday() >= 5:
        return False, "weekend trading is disabled"
    return True, "ok"


def reconcile_bot_state(broker, broker_type: str, cfg: Config) -> dict:
    """Fetch bot-owned positions and pending orders before allowing entry."""
    if broker_type == "mt5":
        open_trades = broker.get_open_trades(magic_number=cfg.mt5_magic_number)
        pending_orders = broker.get_pending_orders(magic_number=cfg.mt5_magic_number)
    else:
        open_trades = broker.get_open_trades(client_tag=cfg.bot_tag)
        pending_orders = broker.get_pending_orders(client_tag=cfg.bot_tag)
    return {"open_trades": open_trades, "pending_orders": pending_orders}


def client_order_id_for(signal) -> str:
    """Create a deterministic ID so the same signal has one broker identity."""
    timestamp = int(pd.Timestamp(signal.index).timestamp())
    direction = "L" if signal.direction == "long" else "S"
    return f"rb-{direction}-{timestamp}"


def execution_details(result: dict) -> dict:
    """Normalize OANDA and MT5 order responses for logging and state."""
    if not isinstance(result, dict):
        return {"status": "UNKNOWN", "reason": "non-dictionary broker response"}
    if result.get("orderFillTransaction"):
        fill = result["orderFillTransaction"]
        return {
            "status": "FILLED",
            "order_id": fill.get("id"),
            "fill_price": fill.get("price"),
            "filled_units": fill.get("units"),
        }
    if result.get("orderCancelTransaction"):
        cancel = result["orderCancelTransaction"]
        return {
            "status": "REJECTED",
            "order_id": cancel.get("id"),
            "reason": cancel.get("reason", "broker cancelled order"),
        }
    if result.get("orderCreateTransaction"):
        create = result["orderCreateTransaction"]
        return {"status": "ACCEPTED", "order_id": create.get("id")}
    if result.get("deal") or result.get("order"):
        return {
            "status": "FILLED",
            "order_id": result.get("order"),
            "deal_id": result.get("deal"),
            "fill_price": result.get("price"),
            "filled_units": result.get("volume"),
        }
    return {"status": "UNKNOWN", "reason": "unrecognized broker response"}


class DailyState:
    """Tracks per-calendar-day trade count and realized P&L for the loss limit."""

    def __init__(self, daily_loss_limit_pct: float = 3.0, max_trades_per_day: int = 3):
        self.date = None
        self.day_start_balance = None
        self.trades_today = 0
        self.daily_loss_limit_pct = daily_loss_limit_pct
        self.max_trades_per_day = max_trades_per_day

    @classmethod
    def from_dict(cls, payload: dict, daily_loss_limit_pct: float = 3.0,
                  max_trades_per_day: int = 3):
        state = cls(daily_loss_limit_pct, max_trades_per_day)
        if not isinstance(payload, dict):
            return state
        try:
            date_value = payload.get("date")
            state.date = dt.date.fromisoformat(date_value) if date_value else None
            balance = payload.get("day_start_balance")
            state.day_start_balance = float(balance) if balance is not None else None
            state.trades_today = max(0, int(payload.get("trades_today", 0)))
        except (TypeError, ValueError):
            log.warning("Invalid persisted daily risk state; starting a fresh state.")
            return cls(daily_loss_limit_pct, max_trades_per_day)
        return state

    def to_dict(self) -> dict:
        return {
            "date": self.date.isoformat() if self.date is not None else None,
            "day_start_balance": self.day_start_balance,
            "trades_today": self.trades_today,
        }

    def roll_if_new_day(self, current_balance: float):
        today = dt.datetime.now(dt.timezone.utc).date()
        if self.date != today:
            self.date = today
            self.day_start_balance = current_balance
            self.trades_today = 0
            log.info(f"New trading day {today}. day_start_balance={current_balance:.2f}")

    def loss_limit_hit(self, current_balance: float) -> bool:
        if self.day_start_balance is None:
            return False
        loss_pct = (self.day_start_balance - current_balance) / self.day_start_balance * 100
        return loss_pct >= self.daily_loss_limit_pct

    def trade_limit_hit(self) -> bool:
        return self.trades_today >= self.max_trades_per_day


def run():
    cfg = Config()
    cfg.validate()
    broker_type = os.environ.get("BROKER_TYPE", "oanda").lower()
    broker = make_broker()
    # Each broker names the instrument its own way (OANDA: "XAU_USD",
    # MT5/Exness: "XAUUSD" or "XAUUSDm" etc). Prefer the broker's own
    # symbol if it exposes one (MT5Broker does); otherwise fall back to
    # config.py's symbol (OandaBroker takes whatever instrument you pass).
    instrument = getattr(broker, "symbol", cfg.symbol)
    saved_state = load_live_state(cfg.live_state_path)
    if "paper_trading" in saved_state:
        cfg.paper_trading = bool(saved_state["paper_trading"])
        cfg.validate()
    last_traded_signal_time = saved_state.get("last_signal_time")
    day = DailyState.from_dict(
        saved_state.get("daily_state"),
        cfg.daily_loss_limit_pct,
        cfg.max_trades_per_day,
    )
    previous_order = saved_state.get("order_state") or {}
    if previous_order.get("status") == "UNKNOWN":
        log.critical(
            "Previous order submission is unresolved (%s). Reconcile with the broker before restarting.",
            previous_order,
        )
        return
    if last_traded_signal_time is not None:
        log.info("Restored last processed signal time: %s", last_traded_signal_time)

    try:
        startup_reconciliation = reconcile_bot_state(broker, broker_type, cfg)
        if startup_reconciliation["pending_orders"]:
            log.critical(
                "Pending bot orders found at startup; reconcile them before allowing new entries: %s",
                startup_reconciliation["pending_orders"],
            )
            return
        log.info(
            "Startup reconciliation complete: %s open bot position(s), no pending bot orders.",
            len(startup_reconciliation["open_trades"]),
        )
    except Exception:
        log.exception("Startup broker reconciliation failed; refusing to start trading.")
        alert_event(cfg, "critical", "startup broker reconciliation failed")
        return

    log.info(f"Starting live runner. env={broker.env} instrument={instrument} "
             f"timeframe={cfg.timeframe} daily_loss_limit_pct={cfg.daily_loss_limit_pct} "
             f"max_trades_per_day={cfg.max_trades_per_day} paper_trading={cfg.paper_trading}")
    if broker.env != "practice":
        log.warning("!!! LIVE ENVIRONMENT - real money is at risk. Ctrl+C now if unsure. !!!")

    consecutive_errors = 0
    while True:
        if os.path.isfile(KILL_SWITCH_FILE):
            log.warning(f"Kill switch file '{KILL_SWITCH_FILE}' present. Halting loop. "
                        f"Delete it and restart to resume.")
            break

        try:
            balance = broker.get_balance()
            day.roll_if_new_day(balance)
            save_live_state(last_traded_signal_time, day.to_dict(), cfg.live_state_path)
            write_heartbeat(cfg.heartbeat_path, "healthy")

            if day.loss_limit_hit(balance):
                log.warning(f"Daily loss limit ({cfg.daily_loss_limit_pct}%) hit. "
                            f"balance={balance:.2f} day_start={day.day_start_balance:.2f}. "
                            f"Skipping new entries for the rest of the day.")
                time.sleep(POLL_SECONDS)
                continue

            if day.trade_limit_hit():
                log.info(f"Max trades per day ({cfg.max_trades_per_day}) reached. Skipping entries.")
                time.sleep(POLL_SECONDS)
                continue

            df = broker.get_candles(instrument, granularity_for(cfg.timeframe), count=500)
            market_data_valid, market_data_reason = validate_market_data(
                df,
                cfg.max_candle_age_minutes,
                cfg.trade_weekends,
            )
            if not market_data_valid:
                log.warning("Skipping cycle: %s", market_data_reason)
                audit_event(cfg, "market_data_rejected", reason=market_data_reason)
                write_heartbeat(cfg.heartbeat_path, "stale_data", market_data_reason)
                time.sleep(POLL_SECONDS)
                continue
            daily_df = broker.get_candles(instrument, "D", count=250)

            feat = build_full_feature_set(df, cfg)
            daily_bias = compute_daily_bias(daily_df, cfg)
            signals = generate_signals(feat, cfg, daily_bias)

            reconciliation = reconcile_bot_state(broker, broker_type, cfg)
            open_trades = reconciliation["open_trades"]
            pending_orders = reconciliation["pending_orders"]
            has_open_position = (
                len(open_trades) >= cfg.max_concurrent_positions
                or bool(pending_orders)
            )

            if signals and not has_open_position:
                latest = signals[-1]
                if latest.index != last_traded_signal_time:
                    if not signal_is_fresh(feat, latest, cfg.max_signal_age_bars):
                        age = signal_age_bars(feat, latest)
                        log.info(
                            "Ignoring stale signal at %s (%s completed bars old; max=%s).",
                            latest.index,
                            age,
                            cfg.max_signal_age_bars,
                        )
                        last_traded_signal_time = latest.index
                        time.sleep(POLL_SECONDS)
                        continue

                    quote = broker.get_quote(instrument)
                    valid, reason = validate_spread(quote, cfg.max_live_spread_price)
                    if not valid:
                        log.warning("Ignoring signal %s: %s", latest.index, reason)
                        audit_event(cfg, "signal_rejected", signal_time=latest.index, reason=reason)
                        last_traded_signal_time = latest.index
                        save_live_state(last_traded_signal_time, day.to_dict(), cfg.live_state_path)
                        time.sleep(POLL_SECONDS)
                        continue

                    valid, reason = validate_order_request(
                        latest,
                        quote,
                        feat.iloc[-1].get("atr", float("nan")),
                        cfg.max_entry_deviation_atr_mult,
                    )
                    if not valid:
                        log.warning("Ignoring signal %s: %s", latest.index, reason)
                        audit_event(cfg, "signal_rejected", signal_time=latest.index, reason=reason)
                        last_traded_signal_time = latest.index
                        save_live_state(last_traded_signal_time, day.to_dict(), cfg.live_state_path)
                        time.sleep(POLL_SECONDS)
                        continue

                    current_entry = quote["ask"] if latest.direction == "long" else quote["bid"]
                    if broker_type in {"mt5", "oanda"}:
                        valid, reason = broker.validate_order_levels(
                            instrument,
                            latest.direction,
                            current_entry,
                            latest.stop,
                            latest.target,
                        )
                        if not valid:
                            log.warning("Ignoring signal %s: %s", latest.index, reason)
                            last_traded_signal_time = latest.index
                            save_live_state(last_traded_signal_time, day.to_dict(), cfg.live_state_path)
                            time.sleep(POLL_SECONDS)
                            continue

                    margin_valid, margin_reason = validate_margin(broker.get_account_summary())
                    if not margin_valid:
                        log.warning("Ignoring signal %s: %s", latest.index, margin_reason)
                        audit_event(cfg, "signal_rejected", signal_time=latest.index, reason=margin_reason)
                        last_traded_signal_time = latest.index
                        save_live_state(last_traded_signal_time, day.to_dict(), cfg.live_state_path)
                        time.sleep(POLL_SECONDS)
                        continue

                    stop_distance = abs(current_entry - latest.stop)
                    if stop_distance <= 0:
                        log.error(f"Bad signal: zero/negative stop distance "
                                  f"(entry={latest.entry}, stop={latest.stop}). Skipping.")
                        last_traded_signal_time = latest.index
                        save_live_state(last_traded_signal_time, day.to_dict(), cfg.live_state_path)
                        time.sleep(POLL_SECONDS)
                        continue

                    risk_amount = balance * (cfg.risk_per_trade_pct / 100)
                    units = risk_amount / stop_distance
                    if latest.direction == "short":
                        units = -units

                    notional = abs(units) * current_entry
                    max_notional = balance * (cfg.max_position_pct_of_balance / 100)
                    if notional > max_notional:
                        log.error(f"Computed order notional {notional:.2f} exceeds sanity cap "
                                  f"{max_notional:.2f} ({cfg.max_position_pct_of_balance}% of balance). "
                                  f"Rejecting order - check for bad data or a config bug.")
                        append_log({
                            "time": dt.datetime.now(dt.timezone.utc).isoformat(),
                            "direction": latest.direction, "entry": latest.entry,
                            "stop": latest.stop, "target": latest.target,
                            "units": units, "status": "REJECTED_SIZE_CAP",
                        })
                        last_traded_signal_time = latest.index
                        save_live_state(last_traded_signal_time, day.to_dict(), cfg.live_state_path)
                        time.sleep(POLL_SECONDS)
                        continue

                    log.info(f"SIGNAL {latest.direction} entry={latest.entry:.2f} "
                             f"stop={latest.stop:.2f} target={latest.target:.2f} "
                             f"rr={latest.rr:.2f} confirmations={latest.confirmations} "
                             f"units={units:.2f}")

                    client_order_id = client_order_id_for(latest)
                    if cfg.paper_trading:
                        paper_details = {
                            "status": "PAPER_ONLY",
                            "client_order_id": client_order_id,
                            "entry": current_entry,
                            "stop": latest.stop,
                            "target": latest.target,
                            "units": units,
                        }
                        log.info("Paper-only signal: %s", paper_details)
                        audit_event(cfg, "paper_signal", **paper_details)
                        append_log({
                            "time": dt.datetime.now(dt.timezone.utc).isoformat(),
                            "direction": latest.direction,
                            "entry": current_entry,
                            "stop": latest.stop,
                            "target": latest.target,
                            "units": units,
                            "status": "PAPER_ONLY",
                            "client_order_id": client_order_id,
                        })
                        last_traded_signal_time = latest.index
                        day.trades_today += 1
                        save_live_state(
                            last_traded_signal_time,
                            day.to_dict(),
                            cfg.live_state_path,
                            paper_details,
                        )
                        time.sleep(POLL_SECONDS)
                        continue

                    try:
                        result = broker.place_market_order(
                            instrument,
                            units,
                            latest.stop,
                            latest.target,
                            client_order_id=client_order_id,
                            client_tag=cfg.bot_tag,
                            magic_number=cfg.mt5_magic_number,
                        )
                    except Exception as exc:
                        unresolved = {
                            "status": "UNKNOWN",
                            "client_order_id": client_order_id,
                            "reason": str(exc),
                        }
                        save_live_state(
                            latest.index,
                            day.to_dict(),
                            cfg.live_state_path,
                            unresolved,
                        )
                        log.exception(
                            "Order result is unknown for %s; stopping for manual reconciliation.",
                            client_order_id,
                        )
                        alert_event(
                            cfg,
                            "critical",
                            "order result unknown; manual reconciliation required",
                            client_order_id=client_order_id,
                        )
                        return

                    details = execution_details(result)
                    log.info("Order execution: %s", details)
                    audit_event(
                        cfg,
                        "order_execution",
                        client_order_id=client_order_id,
                        **details,
                    )
                    persisted_order = {"client_order_id": client_order_id, **details}
                    save_live_state(
                        latest.index,
                        day.to_dict(),
                        cfg.live_state_path,
                        persisted_order,
                    )
                    append_log({
                        "time": dt.datetime.now(dt.timezone.utc).isoformat(),
                        "direction": latest.direction, "entry": latest.entry,
                        "stop": latest.stop, "target": latest.target,
                        "units": units, "status": details.get("status", "UNKNOWN"),
                        "client_order_id": client_order_id,
                        "broker_order_id": details.get("order_id"),
                    })
                    last_traded_signal_time = latest.index
                    save_live_state(
                        last_traded_signal_time,
                        day.to_dict(),
                        cfg.live_state_path,
                        persisted_order,
                    )
                    if details.get("status") in {"FILLED", "ACCEPTED"}:
                        day.trades_today += 1
                        save_live_state(
                            last_traded_signal_time,
                            day.to_dict(),
                            cfg.live_state_path,
                            persisted_order,
                        )
            else:
                log.info(f"No actionable signal this cycle. "
                         f"open_position={has_open_position} signals_found={len(signals)}")
            consecutive_errors = 0
            write_heartbeat(cfg.heartbeat_path, "ok")

        except Exception as e:
            consecutive_errors += 1
            log.exception(f"Error in live loop: {e}")
            audit_event(cfg, "runtime_error", error=str(e), consecutive_errors=consecutive_errors)
            alert_event(cfg, "error", "live loop error", error=str(e))
            write_heartbeat(cfg.heartbeat_path, "error", str(e))
            if consecutive_errors >= cfg.max_consecutive_errors:
                log.critical(
                    "Stopping after %s consecutive errors; inspect the broker and heartbeat before restarting.",
                    consecutive_errors,
                )
                alert_event(cfg, "critical", "bot stopped after consecutive errors")
                return
            backoff = min(
                cfg.retry_max_seconds,
                cfg.retry_base_seconds * (2 ** (consecutive_errors - 1)),
            )
            time.sleep(backoff)
            continue

        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    run()
