import unittest
from types import SimpleNamespace

from live_runner import validate_order_request


class OrderValidationTests(unittest.TestCase):
    def test_valid_long_order(self):
        signal = SimpleNamespace(direction="long", entry=100.0, stop=98.0, target=106.0)

        valid, reason = validate_order_request(signal, {"bid": 100.0, "ask": 100.2}, 2.0, 0.5)

        self.assertTrue(valid)
        self.assertEqual(reason, "ok")

    def test_rejects_long_stop_above_current_entry(self):
        signal = SimpleNamespace(direction="long", entry=100.0, stop=101.0, target=106.0)

        valid, _ = validate_order_request(signal, {"bid": 100.0, "ask": 100.2}, 2.0, 0.5)

        self.assertFalse(valid)

    def test_rejects_market_move_beyond_atr_limit(self):
        signal = SimpleNamespace(direction="short", entry=100.0, stop=102.0, target=94.0)

        valid, reason = validate_order_request(signal, {"bid": 102.0, "ask": 102.2}, 2.0, 0.5)

        self.assertFalse(valid)
        self.assertEqual(reason, "market moved too far from signal entry")


if __name__ == "__main__":
    unittest.main()
