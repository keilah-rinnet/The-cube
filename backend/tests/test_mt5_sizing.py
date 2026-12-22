import unittest

from broker_mt5 import calculate_lots


class MT5SizingTests(unittest.TestCase):
    def test_rounds_down_to_volume_step(self):
        lots = calculate_lots(149, 100, 0.01, 0.01, 100.0)

        self.assertEqual(lots, 1.49)

    def test_rejects_size_below_minimum(self):
        with self.assertRaises(ValueError):
            calculate_lots(0.5, 100, 0.01, 0.01, 100.0)

    def test_rejects_size_above_maximum(self):
        with self.assertRaises(ValueError):
            calculate_lots(10001, 100, 0.01, 0.01, 100.0)

    def test_does_not_round_up_into_extra_risk(self):
        lots = calculate_lots(149.9, 100, 0.1, 0.1, 100.0)

        self.assertEqual(lots, 1.4)


if __name__ == "__main__":
    unittest.main()
