import json
import tempfile
import unittest
from pathlib import Path

from live_runner import append_jsonl


class AuditTests(unittest.TestCase):
    def test_append_jsonl_writes_machine_readable_event(self):
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "audit.jsonl")

            append_jsonl(path, {"event": "test", "value": 1})

            with open(path, "r", encoding="utf-8") as f:
                event = json.loads(f.readline())
            self.assertEqual(event["event"], "test")
            self.assertEqual(event["value"], 1)
            self.assertIn("time", event)


if __name__ == "__main__":
    unittest.main()
