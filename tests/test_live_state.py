import tempfile
import unittest
from pathlib import Path

import pandas as pd

from live_runner import DailyState, load_last_signal_time, load_live_state, save_last_signal_time, save_live_state


class LiveStateTests(unittest.TestCase):
    def test_signal_time_round_trips_through_state_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "live_state.json")
            timestamp = pd.Timestamp("2024-01-01T12:00:00Z")

            save_last_signal_time(timestamp, path)

            self.assertEqual(load_last_signal_time(path), timestamp)

    def test_missing_state_returns_none(self):
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "missing.json")

            self.assertIsNone(load_last_signal_time(path))

    def test_daily_risk_state_round_trips_through_state_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "live_state.json")
            day = DailyState()
            day.date = pd.Timestamp("2024-01-01").date()
            day.day_start_balance = 10000.0
            day.trades_today = 2

            save_live_state(pd.Timestamp("2024-01-01T12:00:00Z"), day.to_dict(), path)
            saved = load_live_state(path)
            restored = DailyState.from_dict(saved["daily_state"])

            self.assertEqual(restored.date, day.date)
            self.assertEqual(restored.day_start_balance, day.day_start_balance)
            self.assertEqual(restored.trades_today, day.trades_today)


if __name__ == "__main__":
    unittest.main()
