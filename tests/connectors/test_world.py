import json
import unittest
from time import monotonic
from unittest.mock import patch

from connectors.world import Episode, demo_agent, play, replay


class WorldTest(unittest.TestCase):
    def test_goal_conflict_and_replay(self):
        for seed in (0, 42, 2**32-1):
            record = play(seed, 100, demo_agent, monotonic()+1)
            self.assertEqual(record["result"]["status"], "goal")
            self.assertEqual(record["result"]["delivered"], 3)
            self.assertEqual(record["result"]["turns"], 15)
            self.assertEqual(record["actions"][3]["reason"], "occupied")
            self.assertEqual(record["actions"][4]["agent"], 1)
            self.assertEqual(replay(json.loads(json.dumps(record))), record)
            record["actions"][3]["reason"] = "ok"
            with self.assertRaises(ValueError):
                replay(record)

    def test_limit_no_extra_call(self):
        observations = []

        def wait(observation, deadline):
            observations.append(observation)
            return {"type": "wait"}

        result = play(7, 3, wait, monotonic()+1)
        self.assertEqual([o["agent"] for o in observations], [1, 2, 1])
        self.assertEqual(observations[0]["neighbors"]["east"], "base")
        self.assertEqual(result["result"]["status"], "limit")
        self.assertEqual(replay(result), result)

    @patch("connectors.world.monotonic", side_effect=[1, 3])
    def test_late_action_discarded(self, clock):
        result = play(3, 10, demo_agent, 2)
        self.assertEqual(result["result"]["status"], "timeout")
        self.assertEqual(result["actions"], [])
        self.assertEqual(replay(result), result)

    def test_isolation_validation_and_stop(self):
        first, second = Episode(1, 1), Episode(1, 1)
        for action in ({"type": "move", "direction": "up"}, {"type": "wait", "x": 1}, {}):
            with self.assertRaises(ValueError):
                first.step(action)
        self.assertEqual(first.snapshot(), second.snapshot())
        first.step({"type": "collect"})
        self.assertEqual(second.observe()["inventory"], 0)
        self.assertTrue(second.observe()["resource"])
        with self.assertRaises(ValueError):
            first.step({"type": "wait"})
        for limit in (True, 0, 101):
            with self.assertRaises(ValueError):
                Episode(1, limit)
