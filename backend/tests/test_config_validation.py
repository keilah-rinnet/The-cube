import unittest

from config import Config


class ConfigValidationTests(unittest.TestCase):
    def test_default_config_is_valid(self):
        Config().validate()

    def test_rejects_zero_risk(self):
        with self.assertRaises(ValueError):
            Config(risk_per_trade_pct=0).validate()

    def test_rejects_invalid_retry_range(self):
        with self.assertRaises(ValueError):
            Config(retry_base_seconds=10, retry_max_seconds=5).validate()

    def test_rejects_negative_signal_age(self):
        with self.assertRaises(ValueError):
            Config(max_signal_age_bars=-1).validate()


if __name__ == "__main__":
    unittest.main()
