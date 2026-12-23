import unittest
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

from connectors import CONFIG_SCHEMAS, execute
from connectors.github import GitHub, GitHubError
from connectors.world import replay


class ExecutorTest(unittest.TestCase):
    def setUp(self):
        self.request = dict(runId="run", executionId="attempt", type="world_action",
                            config={"seed": 42}, inputs={},
                            deadline=(datetime.now(UTC)+timedelta(seconds=30)).isoformat())
        self.ports = SimpleNamespace(workspace_id="one",
                                     authorize=lambda r, e: (r, e) == ("run", "attempt"))

    def test_world(self):
        output = execute(self.request, self.ports)["output"]
        self.assertEqual(replay(output)["result"]["status"], "goal")
        self.request["config"]["limit"] = 2
        self.assertEqual(execute(self.request, self.ports)["output"]["result"]["status"], "limit")

    def test_closed_configs_and_expiry(self):
        for kind in CONFIG_SCHEMAS:
            self.assertFalse(CONFIG_SCHEMAS[kind]["additionalProperties"])
            self.request.update(type=kind, config={"url": "invalid"})
            self.assertEqual(execute(self.request, self.ports)["error"]["code"], "INVALID_INPUT")
        self.request.update(deadline="2020-01-01T00:00:00Z")
        self.assertEqual(execute(self.request, self.ports)["error"]["code"], "TIMEOUT")

    def test_denied_before_resolution(self):
        self.ports.resolve_pr = Mock()
        self.request.update(type="pr_diff", config={})
        for change in (dict(runId="other"), dict(executionId="old"), dict(workspaceId="two"),
                       dict(inputs={"parent": {"workspaceId": "two"}})):
            result = execute(dict(self.request, **change), self.ports)
            self.assertEqual(result["error"]["code"], "ACCESS_DENIED")
        self.ports.resolve_pr.assert_not_called()

    @patch.object(GitHub, "_get")
    def test_pinned_binding_and_http_failures(self, get):
        self.request.update(type="pr_diff", config={}, inputs={"input": {"repoId": 99}})
        snapshot = dict(repoId=202, number=7, baseSha="a"*40, headSha="b"*40)
        self.ports.resolve_pr = Mock(return_value=(GitHub(101, 202, "example/demo"), snapshot, ""))
        get.return_value = '{"base_commit":{"sha":"' + "a"*40 + '"},"files":[]}'
        result = execute(self.request, self.ports)
        self.assertEqual(result["output"]["repoId"], 202)
        for status, retry in ((403, False), (429, True), (503, True)):
            get.side_effect = GitHubError(status)
            self.assertIs(execute(self.request, self.ports)["error"]["retryable"], retry)
