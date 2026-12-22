import unittest

from config import Config


class PaperModeTests(unittest.TestCase):
    def test_paper_mode_is_enabled_by_default(self):
        self.assertTrue(Config().paper_trading)

    def test_live_mode_requires_explicit_false(self):
        self.assertFalse(Config(paper_trading=False).paper_trading)


if __name__ == "__main__":
    unittest.main()
