import unittest

import numpy as np
import pandas as pd

from config import Config
from indicators import find_order_blocks


class OrderBlockTimingTests(unittest.TestCase):
    def test_bullish_order_block_is_available_only_after_impulse(self):
        index = pd.date_range("2024-01-01", periods=6, freq="h")
        candles = pd.DataFrame(
            {
                "open": [10.0, 10.0, 10.0, 10.0, 9.0, 15.0],
                "high": [10.5, 10.5, 10.5, 10.5, 15.5, 15.5],
                "low": [9.5, 9.5, 9.5, 9.0, 8.5, 14.5],
                "close": [10.0, 10.0, 10.0, 9.0, 15.0, 15.0],
                "volume": [1] * 6,
            },
            index=index,
        )

        result = find_order_blocks(
            candles,
            Config(atr_period=2, impulsive_move_atr_mult=1.0),
        )

        self.assertTrue(np.isnan(result.iloc[3]["bull_ob_low"]))
        self.assertEqual(result.iloc[4]["bull_ob_low"], 9.0)
        self.assertEqual(result.iloc[4]["bull_ob_high"], 10.0)


if __name__ == "__main__":
    unittest.main()
