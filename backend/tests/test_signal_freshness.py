import unittest
from types import SimpleNamespace

import pandas as pd

from live_runner import signal_age_bars, signal_is_fresh


class SignalFreshnessTests(unittest.TestCase):
    def setUp(self):
        self.index = pd.date_range("2024-01-01", periods=3, freq="h")
        self.feat = pd.DataFrame(index=self.index)

    def test_latest_completed_bar_is_fresh(self):
        signal = SimpleNamespace(index=self.index[-1])

        self.assertEqual(signal_age_bars(self.feat, signal), 0)
        self.assertTrue(signal_is_fresh(self.feat, signal, 0))

    def test_old_signal_is_rejected(self):
        signal = SimpleNamespace(index=self.index[0])

        self.assertEqual(signal_age_bars(self.feat, signal), 2)
        self.assertFalse(signal_is_fresh(self.feat, signal, 0))

    def test_unknown_signal_is_rejected(self):
        signal = SimpleNamespace(index=pd.Timestamp("2023-01-01"))

        self.assertFalse(signal_is_fresh(self.feat, signal, 0))


if __name__ == "__main__":
    unittest.main()
