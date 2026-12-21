import unittest

import pandas as pd

from config import Config
from strategy import compute_daily_bias


class DailyBiasTimingTests(unittest.TestCase):
    def test_bias_is_not_available_before_swing_confirmation(self):
        # The exact structure is less important than the timing assertion:
        # the bias must not be populated on the swing candle itself or while
        # its two right-hand confirmation candles are still forming.
        index = pd.date_range("2024-01-01", periods=11, freq="D")
        daily = pd.DataFrame(
            {
                "open": [10, 11, 12, 11, 10, 11, 12, 13, 12, 11, 12],
                "high": [11, 12, 14, 12, 11, 12, 13, 15, 13, 12, 13],
                "low": [9, 10, 11, 10, 9, 10, 11, 12, 11, 10, 11],
                "close": [10, 11, 12, 11, 10, 11, 12, 13, 12, 11, 12],
                "volume": [1] * 11,
            },
            index=index,
        )

        bias = compute_daily_bias(daily, Config())

        self.assertIsNone(bias.iloc[7])
        self.assertIsNone(bias.iloc[8])
        self.assertIsNone(bias.iloc[9])
        self.assertEqual(bias.iloc[10], "bullish")


if __name__ == "__main__":
    unittest.main()
