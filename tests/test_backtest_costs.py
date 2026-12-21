import unittest

from backtest import net_trade_pnl


class BacktestCostTests(unittest.TestCase):
    def test_long_trade_includes_slippage_and_round_trip_commission(self):
        pnl, costs, exit_price = net_trade_pnl(
            "long", 100.0, 110.0, 2.0, 0.5, 0.25, 0.0, 1
        )

        self.assertEqual(exit_price, 109.5)
        self.assertEqual(costs, 1.0)
        self.assertEqual(pnl, 18.0)

    def test_short_trade_has_adverse_exit_slippage(self):
        pnl, _, exit_price = net_trade_pnl(
            "short", 100.0, 90.0, 1.0, 0.5, 0.0, 0.0, 1
        )

        self.assertEqual(exit_price, 90.5)
        self.assertEqual(pnl, 9.5)


if __name__ == "__main__":
    unittest.main()
