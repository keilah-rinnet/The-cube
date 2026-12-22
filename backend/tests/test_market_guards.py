import unittest

from live_runner import validate_margin, validate_spread


class MarketGuardTests(unittest.TestCase):
    def test_accepts_normal_spread(self):
        valid, reason = validate_spread({"bid": 2000.00, "ask": 2000.20}, 0.30)

        self.assertTrue(valid)
        self.assertEqual(reason, "ok")

    def test_rejects_wide_spread(self):
        valid, _ = validate_spread({"bid": 2000.00, "ask": 2001.00}, 0.30)

        self.assertFalse(valid)

    def test_accepts_oanda_margin_field(self):
        valid, reason = validate_margin({"marginAvailable": "5000.00"})

        self.assertTrue(valid)
        self.assertEqual(reason, "ok")

    def test_rejects_zero_margin(self):
        valid, _ = validate_margin({"margin_free": 0})

        self.assertFalse(valid)

    def test_rejects_unknown_margin_schema(self):
        valid, _ = validate_margin({"balance": 10000})

        self.assertFalse(valid)


if __name__ == "__main__":
    unittest.main()
