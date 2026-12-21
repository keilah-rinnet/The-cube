"""
OANDA v20 REST API connector for paper (practice) and live trading.

NOTE: This module could not be network-tested in the environment this was
written in (no access to OANDA's API from this sandbox). The endpoints and
payload shapes below follow OANDA's published v20 REST API docs as of my
training data, but OANDA does update their API occasionally - test
thoroughly on a PRACTICE account before ever pointing this at a live
account, and diff against current docs at
https://developer.oanda.com/rest-live-v20/introduction/

Setup:
  1. Create a free OANDA account -> open a practice (paper) account.
  2. Generate a personal access token: https://www.oanda.com/demo-account/tpa/personal_token
  3. Set environment variables:
       OANDA_API_KEY=<your token>
       OANDA_ACCOUNT_ID=<your account id, e.g. 101-004-XXXXXXX-001>
       OANDA_ENV=practice   # or "live" - practice by default for safety
"""

import os
import requests
import pandas as pd
from datetime import datetime, timezone


def validate_oanda_order_levels(direction: str, entry: float, stop: float, target: float,
                                minimum_stop_distance: float = 0.0):
    """Validate order direction and OANDA's minimum stop distance."""
    if entry <= 0 or minimum_stop_distance < 0:
        return False, "invalid entry or minimum stop distance"
    if direction == "long":
        stop_distance = entry - stop
        target_distance = target - entry
    elif direction == "short":
        stop_distance = stop - entry
        target_distance = entry - target
    else:
        return False, "unknown signal direction"
    if stop_distance < minimum_stop_distance:
        return False, "stop is inside OANDA minimum distance"
    if target_distance <= 0:
        return False, "target is on the wrong side of entry"
    return True, "ok"


class OandaBroker:
    def __init__(self, api_key: str = None, account_id: str = None, env: str = None):
        self.api_key = api_key or os.environ.get("OANDA_API_KEY")
        self.account_id = account_id or os.environ.get("OANDA_ACCOUNT_ID")
        self.env = env or os.environ.get("OANDA_ENV", "practice")

        if not self.api_key or not self.account_id:
            raise ValueError(
                "Missing OANDA credentials. Set OANDA_API_KEY and OANDA_ACCOUNT_ID "
                "environment variables (see broker_oanda.py docstring)."
            )

        self.base_url = (
            "https://api-fxpractice.oanda.com" if self.env == "practice"
            else "https://api-fxtrade.oanda.com"
        )
        self.headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        if self.env != "practice":
            print("!!! WARNING: OandaBroker is configured for LIVE trading. "
                  "Real money is at risk. !!!")

    # ---------- market data ----------

    def get_candles(self, instrument: str = "XAU_USD", granularity: str = "H1",
                     count: int = 500) -> pd.DataFrame:
        """
        granularity examples: 'M5', 'M15', 'H1', 'H4', 'D'
        Returns a DataFrame of completed candles only (partial/current candle excluded).
        """
        url = f"{self.base_url}/v3/instruments/{instrument}/candles"
        params = {"granularity": granularity, "count": count, "price": "M"}  # midpoint prices
        resp = requests.get(url, headers=self.headers, params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()["candles"]

        rows = []
        for c in data:
            if not c["complete"]:
                continue
            rows.append({
                "time": pd.to_datetime(c["time"]),
                "open": float(c["mid"]["o"]),
                "high": float(c["mid"]["h"]),
                "low": float(c["mid"]["l"]),
                "close": float(c["mid"]["c"]),
                "volume": int(c["volume"]),
            })
        df = pd.DataFrame(rows).set_index("time").sort_index()
        return df

    # ---------- account ----------

    def get_quote(self, instrument: str = "XAU_USD") -> dict:
        """Return the current bid/ask quote for an instrument."""
        url = f"{self.base_url}/v3/accounts/{self.account_id}/pricing"
        resp = requests.get(
            url,
            headers=self.headers,
            params={"instruments": instrument},
            timeout=15,
        )
        resp.raise_for_status()
        prices = resp.json().get("prices", [])
        if not prices or not prices[0].get("bids") or not prices[0].get("asks"):
            raise ConnectionError(f"OANDA returned no usable quote for '{instrument}'")
        return {
            "bid": float(prices[0]["bids"][0]["price"]),
            "ask": float(prices[0]["asks"][0]["price"]),
        }

    def get_account_summary(self) -> dict:
        url = f"{self.base_url}/v3/accounts/{self.account_id}/summary"
        resp = requests.get(url, headers=self.headers, timeout=15)
        resp.raise_for_status()
        return resp.json()["account"]

    def get_balance(self) -> float:
        return float(self.get_account_summary()["balance"])

    def get_open_trades(self, client_tag: str = None) -> list:
        url = f"{self.base_url}/v3/accounts/{self.account_id}/openTrades"
        resp = requests.get(url, headers=self.headers, timeout=15)
        resp.raise_for_status()
        trades = resp.json()["trades"]
        if not client_tag:
            return trades
        return [
            trade for trade in trades
            if trade.get("clientExtensions", {}).get("tag") == client_tag
        ]

    def get_pending_orders(self, client_tag: str = None) -> list:
        url = f"{self.base_url}/v3/accounts/{self.account_id}/orders"
        resp = requests.get(
            url,
            headers=self.headers,
            params={"state": "PENDING"},
            timeout=15,
        )
        resp.raise_for_status()
        orders = resp.json().get("orders", [])
        if not client_tag:
            return orders
        return [
            order for order in orders
            if order.get("clientExtensions", {}).get("tag") == client_tag
        ]

    # ---------- orders ----------

    def _instrument_precision(self, instrument: str) -> int:
        """
        OANDA's required decimal precision varies by instrument (2 for
        XAU_USD, 3 for most JPY pairs, 5 for most other forex majors).
        Fetches and caches it per instrument rather than assuming 2 -
        rounding a EUR_USD price like 1.08532 to 2 decimals would move
        a stop by tens of pips.
        """
        if not hasattr(self, "_precision_cache"):
            self._precision_cache = {}
        if instrument not in self._precision_cache:
            url = f"{self.base_url}/v3/accounts/{self.account_id}/instruments"
            resp = requests.get(url, headers=self.headers, params={"instruments": instrument}, timeout=15)
            resp.raise_for_status()
            data = resp.json()["instruments"]
            if not data:
                raise ValueError(f"OANDA returned no instrument data for '{instrument}'")
            self._precision_cache[instrument] = int(data[0]["displayPrecision"])
        return self._precision_cache[instrument]

    def get_instrument_details(self, instrument: str) -> dict:
        url = f"{self.base_url}/v3/accounts/{self.account_id}/instruments"
        resp = requests.get(
            url,
            headers=self.headers,
            params={"instruments": instrument},
            timeout=15,
        )
        resp.raise_for_status()
        instruments = resp.json().get("instruments", [])
        if not instruments:
            raise ValueError(f"OANDA returned no instrument data for '{instrument}'")
        return instruments[0]

    def validate_order_levels(self, instrument: str, direction: str, entry: float,
                              stop: float, target: float):
        details = self.get_instrument_details(instrument)
        minimum_stop_distance = float(details.get("minimumStopLossDistance", 0.0))
        return validate_oanda_order_levels(
            direction, entry, stop, target, minimum_stop_distance
        )

    def place_market_order(self, instrument: str, units: float, stop_loss: float,
                           take_profit: float, client_order_id: str = None,
                           client_tag: str = None, magic_number: int = None) -> dict:
        """
        units: positive = buy, negative = sell.
        stop_loss / take_profit: absolute price levels.
        """
        precision = self._instrument_precision(instrument)
        order = {
            "order": {
                "type": "MARKET",
                "instrument": instrument,
                "units": str(units),
                "timeInForce": "FOK",
                "positionFill": "DEFAULT",
                "stopLossOnFill": {"price": f"{stop_loss:.{precision}f}"},
                "takeProfitOnFill": {"price": f"{take_profit:.{precision}f}"},
            }
        }
        if client_order_id:
            order["order"]["clientExtensions"] = {
                "id": client_order_id,
                "tag": client_tag or "rule-based-bot",
            }
        url = f"{self.base_url}/v3/accounts/{self.account_id}/orders"
        resp = requests.post(url, headers=self.headers, json=order, timeout=15)
        resp.raise_for_status()
        return resp.json()

    def close_trade(self, trade_id: str) -> dict:
        url = f"{self.base_url}/v3/accounts/{self.account_id}/trades/{trade_id}/close"
        resp = requests.put(url, headers=self.headers, timeout=15)
        resp.raise_for_status()
        return resp.json()
