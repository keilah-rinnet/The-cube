import unittest

from live_runner import client_order_id_for, execution_details


class ExecutionDetailsTests(unittest.TestCase):
    def test_oanda_fill_is_normalized(self):
        result = {
            "orderFillTransaction": {
                "id": "123",
                "price": "2000.10",
                "units": "1",
            }
        }

        details = execution_details(result)

        self.assertEqual(details["status"], "FILLED")
        self.assertEqual(details["order_id"], "123")

    def test_unknown_response_is_not_treated_as_filled(self):
        self.assertEqual(execution_details({})["status"], "UNKNOWN")

    def test_client_order_id_is_deterministic(self):
        signal = type("Signal", (), {"index": "2024-01-01T00:00:00Z", "direction": "long"})()

        self.assertEqual(client_order_id_for(signal), "rb-L-1704067200")


if __name__ == "__main__":
    unittest.main()
