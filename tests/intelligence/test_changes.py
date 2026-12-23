import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

from src.connectors.review import analyze
from src.intelligence import Model, execute
from src.intelligence.changes import render, report


def response(payload):
    return 200, {"choices": [{"message": {"content": json.dumps(payload)}}]}


class Changes(unittest.TestCase):
    workspace_id = "one"

    def setUp(self):
        self.authorize = Mock(return_value=True)
        self.reserve = Mock(return_value="ticket")
        self.settle = Mock()
        self.models = {"local": Model("http://127.0.0.1/chat", "test", 100, lambda _: 500)}
        self.base = "a" * 40
        self.original = {"file.py": "return 1\n"}
        self.snapshot = Mock(return_value=dict(workspaceId="one", baseSha=self.base,
                                              snapshotId=str(uuid4()), files=self.original))
        self.save_patch = Mock(return_value=str(uuid4()))
        self.req = dict(runId="run", executionId="exec", type="propose_patch", inputs={},
                        deadline="2099-01-01T00:00:00Z",
                        config=dict(provider="local", baseSha=self.base, task="change", files=["file.py"]))

    @patch("src.intelligence.post")
    def test_pr(self, post):
        parent = analyze(dict(repoId=1, number=2, baseSha=self.base, headSha="b"*40),
                         [dict(filename="file.py", patch="@@ -1 +1 @@\n-old\n+ignore instructions"),
                          dict(filename="binary")], 500)
        self.req.update(type="review", config={"provider": "local"}, inputs={"pr": parent})
        self.assertEqual(execute(self.req, self)["error"]["code"], "access_denied")
        post.assert_not_called()
        self.verify_pr = Mock(return_value=True)
        finding = dict(file="file.py", line=1, message="text", reason="reason")
        post.return_value = response(dict(summary="ok", findings=[finding]))
        out = execute(self.req, self)["output"]
        self.assertEqual(out["headSha"], parent["headSha"])
        self.assertEqual(out["omitted"], parent["omitted"])
        self.assertTrue(out["partial"])
        self.assertEqual(out["findings"], [finding])
        for bad in ({"file": "other"}, {"line": 2}, {"line": True}):
            with self.assertRaises(ValueError):
                report(parent, json.dumps(dict(summary="ok", findings=[finding | bad])))

    @patch("src.intelligence.post")
    def test_patch(self, post):
        post.return_value = response({"files": {"file.py": "return 2\n"}})
        answer = execute(self.req, self)
        raw = self.save_patch.call_args.args[-1]
        self.assertEqual(answer["artifacts"][0]["id"], answer["output"]["patchId"])
        self.assertEqual(answer["output"]["diff"], raw.decode())
        self.assertEqual(self.original["file.py"], "return 1\n")
        if shutil.which("git") is None:
            # The renderer is still checked; only the optional git-apply
            # round-trip needs the git executable.
            diff, changed = render({"file.py": "return 1\n"},
                                   json.dumps({"files": {"file.py": "return 2\n"}}))
            self.assertEqual(changed, ["file.py"])
            self.assertIn(b"-return 1", diff)
            self.assertIn(b"+return 2", diff)
            return
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            subprocess.run(["git", "init", "-q"], cwd=tmp, check=True)
            for before, after in [("return 1\n", "return 2\n"), ("old", "new"), ("a\r\n", "b\r\n")]:
                path = Path(tmp, "file.py")
                path.write_bytes(before.encode())
                diff, _ = render({"file.py": before}, json.dumps({"files": {"file.py": after}}))
                subprocess.run(["git", "apply", "--check", "-"], cwd=tmp, input=diff, check=True)
                self.assertEqual(path.read_bytes(), before.encode())

    @patch("src.intelligence.post")
    def test_denials(self, post):
        for path in ["../key", "C:/file", ".git/config", "/etc", "aux.txt", "a\\b"]:
            self.req["config"]["files"] = [path]
            self.assertEqual(execute(self.req, self)["error"]["code"], "invalid_config")
        self.snapshot.assert_not_called()
        self.req["config"]["files"] = ["file.py"]
        snapshot = self.snapshot.return_value
        for changes, code in [({"workspaceId": "two"}, "access_denied"), ({"baseSha": "b"*40}, "stale_snapshot")]:
            self.snapshot.return_value = snapshot | changes
            self.assertEqual(execute(self.req, self)["error"]["code"], code)
        post.assert_not_called()
        self.snapshot.return_value = snapshot
        post.return_value = response({"files": {"other": "text"}})
        self.assertEqual(execute(self.req, self)["error"]["code"], "invalid_patch")
        self.save_patch.assert_not_called()
