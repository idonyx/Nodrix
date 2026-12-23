import json
import unittest
from pathlib import Path

from connectors.demo import demo_pr_input


class DemoPRTest(unittest.TestCase):
    def test_inputs_match_both_v1_snapshots(self):
        fixtures = Path(__file__).resolve().parents[2] / "contracts/fixtures/demo-pr"
        for passed, branch in ((False, "fix"), (True, "ok")):
            with self.subTest(branch=branch):
                snapshot = json.loads((fixtures / f"succeeded-{branch}.json").read_bytes())
                nodes = {node["nodeId"]: node for node in snapshot["nodes"]}
                data = demo_pr_input(passed=passed)
                self.assertEqual(data, nodes["diff"]["output"])
                self.assertIs(data["passed"], passed)
                self.assertEqual(nodes[branch]["status"], "succeeded")
                data.clear()
                self.assertEqual(demo_pr_input(passed=passed), nodes["diff"]["output"])

    def test_invalid_outcome(self):
        for value in ("false", 1, None):
            with self.assertRaises(TypeError):
                demo_pr_input(passed=value)
