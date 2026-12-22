import unittest
from types import SimpleNamespace

from config import Config
from live_runner import reconcile_bot_state


class FakeBroker:
    def __init__(self):
        self.open_calls = []
        self.pending_calls = []

    def get_open_trades(self, **kwargs):
        self.open_calls.append(kwargs)
        return ["position"]

    def get_pending_orders(self, **kwargs):
        self.pending_calls.append(kwargs)
        return ["order"]


class ReconciliationTests(unittest.TestCase):
    def test_oanda_uses_bot_tag(self):
        broker = FakeBroker()
        cfg = Config(bot_tag="test-bot")

        state = reconcile_bot_state(broker, "oanda", cfg)

        self.assertEqual(state["open_trades"], ["position"])
        self.assertEqual(broker.open_calls, [{"client_tag": "test-bot"}])
        self.assertEqual(broker.pending_calls, [{"client_tag": "test-bot"}])

    def test_mt5_uses_magic_number(self):
        broker = FakeBroker()
        cfg = Config(mt5_magic_number=1234)

        reconcile_bot_state(broker, "mt5", cfg)

        self.assertEqual(broker.open_calls, [{"magic_number": 1234}])
        self.assertEqual(broker.pending_calls, [{"magic_number": 1234}])


if __name__ == "__main__":
    unittest.main()
