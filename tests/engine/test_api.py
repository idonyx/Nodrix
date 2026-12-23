import unittest
import json
from pathlib import Path
import engine


def fixture(name):
    return json.loads(
        (
            Path(__file__).resolve().parents[2]
            / "contracts/fixtures"
            / (name + ".json")
        ).read_text("utf8")
    )


class Editor(unittest.TestCase):
    def test_api(self):
        for req, res in [
            ("hello/source", "hello/parsed"),
            ("dsl/reference-request", "dsl/reference-response"),
            ("dsl/duplicate-request", "dsl/duplicate-response"),
        ]:
            self.assertEqual(engine.parse(**fixture(req)), fixture(res))
        for name in ("hello", "demo-pr"):
            d = fixture(name + "/definition")
            self.assertEqual(engine.validate(d)["issues"], [])
            self.assertEqual(engine.parse(**engine.format(d))["definition"], d)
        s = fixture("hello/source")["source"].replace("мир", "Nodrix")
        self.assertEqual(engine.format(engine.parse(s)["definition"])["source"], s)
        self.assertEqual(
            engine.validate(fixture("invalid-cycle"))["issues"][0]["code"], "CYCLE"
        )
