"""
MetaTrader 5 connector for Exness (or any MT5 broker) - paper (demo) and
live trading.

IMPORTANT - environment requirements:
  - The `MetaTrader5` python package only talks to a LOCAL MT5 terminal
    over IPC. It requires: (1) Windows (official support - Linux/macOS
    need Wine and are unofficial/flaky), (2) the MT5 desktop terminal
    installed and logged into your account, (3) "Allow algo trading"
    enabled in the terminal's Tools -> Options -> Expert Advisors tab.
  - This means live_runner.py must run ON THE SAME MACHINE as the MT5
    terminal - unlike OANDA's REST API, there's no cloud endpoint to hit
    from anywhere.
  - This module could not be network/terminal-tested in the sandbox this
    was written in (no Windows, no MT5 terminal, no network path to
    Exness). Test carefully against your demo account before trusting it.

Setup:
  1. Install the MetaTrader 5 desktop terminal, log into your account
     (demo 436608349 @ Exness-MT5Trial9 in your case).
  2. In the terminal: Tools -> Options -> Expert Advisors -> check
     "Allow algorithmic trading".
  3. pip install MetaTrader5
  4. Set environment variables:
       MT5_LOGIN=436608349
       MT5_PASSWORD=<your account password>
       MT5_SERVER=Exness-MT5Trial9
       MT5_SYMBOL=XAUUSD          # verify exact name - see note below

A note on the symbol name: config.py's `symbol` field defaults to
"XAU_USD" (OANDA's naming). MT5 brokers use no underscore, and some
(including Exness on certain account types) append a suffix like "m" or
"z" (e.g. "XAUUSDm"). Call `broker.list_symbols("XAU")` after connecting
once to see exactly what Exness calls it on your account, then set
MT5_SYMBOL accordingly - don't assume "XAUUSD" is correct.

A note on position sizing: OANDA trades in raw units; MT5 trades in
"lots", where 1.0 lot's real-world size depends on the symbol's contract
size (for XAUUSD this is typically 100 oz, but confirm via
symbol_info - it varies by broker/account type). This module converts
the bot's unit-based sizing to lots automatically using the live
contract size, and rounds/clamps to the broker's allowed volume step and
min/max - always sanity-check the resulting lot size in the logs before
trusting it, especially on your first run.
"""

import os
import math
from datetime import datetime, timezone

try:
    import MetaTrader5 as mt5
except ImportError:
    mt5 = None

import pandas as pd


TIMEFRAME_MAP = {
    "M5": "TIMEFRAME_M5",
    "M15": "TIMEFRAME_M15",
    "M30": "TIMEFRAME_M30",
    "H1": "TIMEFRAME_H1",
    "H4": "TIMEFRAME_H4",
    "D": "TIMEFRAME_D1",
}
DEFAULT_MAGIC_NUMBER = 20260723


def calculate_lots(units: float, contract_size: float, volume_step: float,
                   volume_min: float, volume_max: float) -> float:
    """Convert units to MT5 lots without rounding above the requested risk."""
    if units == 0 or contract_size <= 0 or volume_step <= 0:
        raise ValueError("Invalid position-sizing inputs")
    raw_lots = abs(units) / contract_size
    if raw_lots < volume_min:
        raise ValueError(
            f"Requested size {raw_lots:.8f} lots is below broker minimum {volume_min}"
        )
    if raw_lots > volume_max:
        raise ValueError(
            f"Requested size {raw_lots:.8f} lots exceeds broker maximum {volume_max}"
        )
    lots = math.floor((raw_lots + 1e-12) / volume_step) * volume_step
    if lots < volume_min:
        raise ValueError(
            f"Volume-step rounding reduced size below broker minimum {volume_min}"
        )
    decimals = max(0, len(f"{volume_step:.10f}".rstrip("0").split(".")[-1]))
    return round(lots, decimals)


def validate_mt5_order_levels(direction: str, entry: float, stop: float, target: float,
                              point: float, stops_level: int, freeze_level: int):
    """Validate SL/TP distances against MT5 symbol rules."""
    if point <= 0 or entry <= 0:
        return False, "invalid symbol point or entry price"
    minimum_distance = max(int(stops_level), int(freeze_level)) * point
    if direction == "long":
        stop_distance = entry - stop
        target_distance = target - entry
    elif direction == "short":
        stop_distance = stop - entry
        target_distance = entry - target
    else:
        return False, "unknown signal direction"
    if stop_distance < minimum_distance:
        return False, "stop is inside MT5 minimum distance"
    if target_distance < minimum_distance:
        return False, "target is inside MT5 minimum distance"
    return True, "ok"


class MT5Broker:
    def __init__(self, login: int = None, password: str = None, server: str = None,
                 symbol: str = None, env: str = None):
        if mt5 is None:
            raise ImportError(
                "MetaTrader5 package not installed or not usable on this OS. "
                "pip install MetaTrader5 (Windows only for real terminal IPC)."
            )

        self.login = login or int(os.environ.get("MT5_LOGIN", 0))
        self.password = password or os.environ.get("MT5_PASSWORD")
        self.server = server or os.environ.get("MT5_SERVER")
        self.symbol = symbol or os.environ.get("MT5_SYMBOL", "XAUUSD")
        # MT5 has no separate demo/live REST host - "env" is really just
        # whichever account you logged the terminal into. We keep this
        # field so live_runner.py's env-aware logging/warnings still work,
        # but it's informational only unless you set it explicitly.
        self.env = env or os.environ.get("MT5_ENV", "practice")

        if not self.login or not self.password or not self.server:
            raise ValueError(
                "Missing MT5 credentials. Set MT5_LOGIN, MT5_PASSWORD, MT5_SERVER "
                "environment variables (see broker_mt5.py docstring)."
            )

        if not mt5.initialize(login=self.login, password=self.password, server=self.server):
            raise ConnectionError(f"MT5 initialize() failed: {mt5.last_error()}")

        account_info = mt5.account_info()
        if account_info is None:
            raise ConnectionError(f"MT5 login succeeded but account_info() failed: {mt5.last_error()}")

        # account_info.trade_mode: 0 = demo, 1 = contest, 2 = real
        if account_info.trade_mode == 2:
            self.env = "live"
            print("!!! WARNING: MT5Broker is connected to a LIVE account. "
                  "Real money is at risk. !!!")
        else:
            self.env = "practice"

        info = mt5.symbol_info(self.symbol)
        if info is None:
            raise ValueError(
                f"Symbol '{self.symbol}' not found on this account. "
                f"Call list_symbols('XAU') to see the exact name Exness uses."
            )
        if not info.visible:
            mt5.symbol_select(self.symbol, True)

    # ---------- discovery ----------

    def list_symbols(self, contains: str = "") -> list:
        """Utility to find the exact broker-specific symbol name, e.g. list_symbols('XAU')."""
        symbols = mt5.symbols_get()
        return [s.name for s in symbols if contains.upper() in s.name.upper()]

    # ---------- market data ----------

    def get_candles(self, instrument: str = None, granularity: str = "H1",
                     count: int = 500) -> pd.DataFrame:
        """
        granularity: one of the OANDA-style strings used elsewhere in this
        codebase ('M5','M15','M30','H1','H4','D') - translated to MT5's
        TIMEFRAME_* constants internally so live_runner.py doesn't need
        broker-specific branching.
        Returns a DataFrame of completed candles only (drops the current,
        still-forming bar, matching broker_oanda.py's behavior).
        """
        symbol = instrument or self.symbol
        tf_name = TIMEFRAME_MAP.get(granularity)
        if tf_name is None:
            raise ValueError(f"Unsupported granularity '{granularity}'")
        tf_const = getattr(mt5, tf_name)

        # pos=0 is the current (incomplete) bar - fetch one extra and drop it
        rates = mt5.copy_rates_from_pos(symbol, tf_const, 0, count + 1)
        if rates is None or len(rates) == 0:
            raise ConnectionError(f"MT5 copy_rates_from_pos returned no data: {mt5.last_error()}")

        df = pd.DataFrame(rates)
        df["time"] = pd.to_datetime(df["time"], unit="s")
        df = df.rename(columns={"tick_volume": "volume"})
        df = df.set_index("time").sort_index()
        df = df[["open", "high", "low", "close", "volume"]]
        return df.iloc[:-1]  # drop the still-forming current bar

    # ---------- account ----------

    def get_quote(self, instrument: str = None) -> dict:
        """Return the current bid/ask quote for an instrument."""
        symbol = instrument or self.symbol
        tick = mt5.symbol_info_tick(symbol)
        if tick is None or tick.bid <= 0 or tick.ask <= 0:
            raise ConnectionError(f"MT5 returned no usable quote for '{symbol}': {mt5.last_error()}")
        return {"bid": float(tick.bid), "ask": float(tick.ask)}

    def get_account_summary(self) -> dict:
        info = mt5.account_info()
        if info is None:
            raise ConnectionError(f"MT5 account_info() failed: {mt5.last_error()}")
        return info._asdict()

    def get_balance(self) -> float:
        return float(self.get_account_summary()["balance"])

    def get_open_trades(self, magic_number: int = DEFAULT_MAGIC_NUMBER) -> list:
        positions = mt5.positions_get(symbol=self.symbol)
        if positions is None:
            return []
        return [
            p._asdict() for p in positions
            if int(getattr(p, "magic", 0)) == int(magic_number)
        ]

    def get_pending_orders(self, magic_number: int = DEFAULT_MAGIC_NUMBER) -> list:
        orders = mt5.orders_get(symbol=self.symbol)
        if orders is None:
            return []
        return [
            order._asdict() for order in orders
            if int(getattr(order, "magic", 0)) == int(magic_number)
        ]

    # ---------- orders ----------

    def _units_to_lots(self, symbol: str, units: float) -> float:
        info = mt5.symbol_info(symbol)
        contract_size = info.trade_contract_size  # e.g. 100 oz/lot for XAUUSD, verify per broker
        return calculate_lots(
            units,
            contract_size,
            info.volume_step,
            info.volume_min,
            info.volume_max,
        )

    def validate_order_levels(self, instrument: str, direction: str, entry: float,
                              stop: float, target: float):
        """Validate SL/TP against the broker's live symbol constraints."""
        info = mt5.symbol_info(instrument or self.symbol)
        if info is None:
            return False, f"symbol info unavailable for '{instrument or self.symbol}'"
        return validate_mt5_order_levels(
            direction,
            entry,
            stop,
            target,
            info.point,
            info.trade_stops_level,
            info.trade_freeze_level,
        )

    def place_market_order(self, instrument: str, units: float, stop_loss: float,
                           take_profit: float, client_order_id: str = None,
                           client_tag: str = None, magic_number: int = None) -> dict:
        """
        units: positive = buy, negative = sell (ounces, matching the rest
        of this codebase's sizing - converted to lots here).
        stop_loss / take_profit: absolute price levels.
        """
        symbol = instrument or self.symbol
        lots = self._units_to_lots(symbol, units)
        if lots <= 0:
            raise ValueError(
                f"Computed lot size rounded to 0 for units={units}. "
                f"Check symbol_info volume_min/step against your risk sizing."
            )

        tick = mt5.symbol_info_tick(symbol)
        if tick is None:
            raise ConnectionError(f"MT5 symbol_info_tick failed: {mt5.last_error()}")

        info = mt5.symbol_info(symbol)
        digits = info.digits  # broker-reported decimal precision for this symbol - do not hardcode

        is_buy = units > 0
        price = tick.ask if is_buy else tick.bid
        order_type = mt5.ORDER_TYPE_BUY if is_buy else mt5.ORDER_TYPE_SELL

        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": symbol,
            "volume": lots,
            "type": order_type,
            "price": price,
            "sl": round(stop_loss, digits),
            "tp": round(take_profit, digits),
            "deviation": 20,
            "magic": int(magic_number or DEFAULT_MAGIC_NUMBER),
            "comment": f"{client_tag or 'rule-based-bot'}:{client_order_id}" if client_order_id else (client_tag or "rule-based-bot"),
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_IOC,
        }

        result = mt5.order_send(request)
        if result is None:
            raise ConnectionError(f"MT5 order_send returned None: {mt5.last_error()}")
        if result.retcode != mt5.TRADE_RETCODE_DONE:
            raise RuntimeError(f"MT5 order rejected: retcode={result.retcode} comment={result.comment}")

        return result._asdict()

    def close_trade(self, trade_id) -> dict:
        """trade_id here is the MT5 position ticket (int)."""
        positions = mt5.positions_get(ticket=int(trade_id))
        if not positions:
            raise ValueError(f"No open position with ticket {trade_id}")
        pos = positions[0]

        tick = mt5.symbol_info_tick(pos.symbol)
        is_close_buy = pos.type == mt5.ORDER_TYPE_SELL  # closing a short = buy, and vice versa
        price = tick.ask if is_close_buy else tick.bid
        order_type = mt5.ORDER_TYPE_BUY if is_close_buy else mt5.ORDER_TYPE_SELL

        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": pos.symbol,
            "volume": pos.volume,
            "type": order_type,
            "position": pos.ticket,
            "price": price,
            "deviation": 20,
            "magic": 20260723,
            "comment": "rule-based-bot-close",
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_IOC,
        }
        result = mt5.order_send(request)
        if result is None:
            raise ConnectionError(f"MT5 order_send returned None: {mt5.last_error()}")
        if result.retcode != mt5.TRADE_RETCODE_DONE:
            raise RuntimeError(f"MT5 close rejected: retcode={result.retcode} comment={result.comment}")
        return result._asdict()

    def shutdown(self):
        mt5.shutdown()
