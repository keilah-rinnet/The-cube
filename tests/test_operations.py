import json
import tempfile
import unittest
from pathlib import Path

from live_runner import write_heartbeat


class OperationsTests(unittest.TestCase):
    def test_heartbeat_writes_status(self):
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "heartbeat.json")

            write_heartbeat(path, "ok")

            with open(path, "r", encoding="utf-8") as f:
                payload = json.load(f)
            self.assertEqual(payload["status"], "ok")
            self.assertIn("time", payload)

    def test_heartbeat_writes_error(self):
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "heartbeat.json")

            write_heartbeat(path, "error", "timeout")

            with open(path, "r", encoding="utf-8") as f:
                payload = json.load(f)
            self.assertEqual(payload["error"], "timeout")


if __name__ == "__main__":
    unittest.main()
