import unittest

from broker_oanda import validate_oanda_order_levels


class OandaOrderLevelTests(unittest.TestCase):
    def test_accepts_valid_long_levels(self):
        valid, reason = validate_oanda_order_levels("long", 100.0, 99.0, 102.0, 0.5)

        self.assertTrue(valid)
        self.assertEqual(reason, "ok")

    def test_rejects_stop_inside_minimum_distance(self):
        valid, _ = validate_oanda_order_levels("long", 100.0, 99.8, 102.0, 0.5)

        self.assertFalse(valid)

    def test_rejects_short_target_on_wrong_side(self):
        valid, _ = validate_oanda_order_levels("short", 100.0, 101.0, 100.1, 0.5)

        self.assertFalse(valid)


if __name__ == "__main__":
    unittest.main()
