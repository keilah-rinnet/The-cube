import unittest

import pandas as pd

from live_runner import validate_market_data


def candles(index):
    return pd.DataFrame(
        {
            "open": [100.0] * len(index),
            "high": [101.0] * len(index),
            "low": [99.0] * len(index),
            "close": [100.0] * len(index),
            "volume": [10.0] * len(index),
        },
        index=index,
    )


class MarketDataTests(unittest.TestCase):
    def test_accepts_fresh_ordered_data(self):
        index = pd.date_range("2024-01-02 10:00", periods=2, freq="h")

        valid, reason = validate_market_data(
            candles(index), 180, now=pd.Timestamp("2024-01-02 11:30")
        )

        self.assertTrue(valid)
        self.assertEqual(reason, "ok")

    def test_rejects_stale_data(self):
        index = pd.date_range("2024-01-02 10:00", periods=2, freq="h")

        valid, _ = validate_market_data(
            candles(index), 30, now=pd.Timestamp("2024-01-02 12:00")
        )

        self.assertFalse(valid)

    def test_rejects_weekend_data_when_disabled(self):
        index = pd.date_range("2024-01-06 10:00", periods=2, freq="h")

        valid, _ = validate_market_data(
            candles(index), 180, now=pd.Timestamp("2024-01-06 11:30")
        )

        self.assertFalse(valid)

    def test_rejects_duplicate_timestamps(self):
        index = pd.DatetimeIndex(["2024-01-02 10:00", "2024-01-02 10:00"])

        valid, _ = validate_market_data(
            candles(index), 180, now=pd.Timestamp("2024-01-02 10:30")
        )

        self.assertFalse(valid)


if __name__ == "__main__":
    unittest.main()
