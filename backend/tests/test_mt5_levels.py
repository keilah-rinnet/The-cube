import unittest

from broker_mt5 import validate_mt5_order_levels


class MT5OrderLevelTests(unittest.TestCase):
    def test_accepts_levels_outside_broker_distance(self):
        valid, reason = validate_mt5_order_levels(
            "long", 100.0, 99.0, 101.0, 0.01, 20, 10
        )

        self.assertTrue(valid)
        self.assertEqual(reason, "ok")

    def test_rejects_stop_inside_broker_distance(self):
        valid, _ = validate_mt5_order_levels(
            "long", 100.0, 99.9, 101.0, 0.01, 20, 10
        )

        self.assertFalse(valid)

    def test_rejects_target_inside_broker_distance_for_short(self):
        valid, _ = validate_mt5_order_levels(
            "short", 100.0, 101.0, 99.9, 0.01, 20, 10
        )

        self.assertFalse(valid)


if __name__ == "__main__":
    unittest.main()
