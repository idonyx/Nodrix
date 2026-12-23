import hmac
import json
import secrets
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from connectors.github import GitHub


class GitHubTest(unittest.TestCase):
    def setUp(self):
        self.github = GitHub(101, 202, "example/demo")
        self.event = json.loads(Path(__file__).with_name("pr.json").read_bytes())
        self.secret = secrets.token_bytes()
        self.headers = {"X-GitHub-Event": "pull_request", "X-GitHub-Delivery": str(uuid4())}
        self.runs = {}

    def register(self, installation, delivery):
        key = installation, delivery["deliveryId"]
        if key in self.runs:
            return False
        self.runs[key] = delivery
        return True

    def send(self):
        body = json.dumps(self.event, indent=2).encode()
        self.headers["X-Hub-Signature-256"] = "sha256=" + hmac.digest(
            self.secret, body, "sha256").hex()
        return self.github.webhook(body, self.headers, self.secret, self.register)

    def test_signature_before_parse(self):
        self.headers["X-Hub-Signature-256"] = "sha256=" + "0" * 64
        self.assertEqual(self.github.webhook(b"{", self.headers, self.secret, self.register), 401)
        self.assertFalse(self.runs)

    def test_filters(self):
        self.headers["X-GitHub-Event"] = "push"
        self.assertEqual(self.send(), 200)
        self.headers["X-GitHub-Event"] = "pull_request"
        self.event["action"] = "closed"
        self.assertEqual(self.send(), 200)
        self.event["action"] = "reopened"
        self.event["installation"]["id"] = 102
        self.assertEqual(self.send(), 404)
        self.event["installation"]["id"] = 101
        self.event["repository"]["id"] = 203
        self.assertEqual(self.send(), 404)
        self.event["repository"]["id"] = 202
        self.event["pull_request"]["base"]["sha"] = "main"
        self.assertEqual(self.send(), 422)
        self.assertFalse(self.runs)

    @patch("connectors.github.HTTPSConnection")
    def test_replay_and_new_head(self, https):
        self.assertEqual(self.send(), 202)
        self.assertEqual(self.send(), 200)
        self.assertEqual(len(self.runs), 1)
        self.event["action"] = "synchronize"
        self.event["pull_request"]["head"]["sha"] = "c" * 40
        self.headers["X-GitHub-Delivery"] = str(uuid4())
        self.assertEqual(self.send(), 202)
        old, new = self.runs.values()
        self.assertEqual(old["headSha"], "b" * 40)
        self.assertEqual(new["headSha"], "c" * 40)
        fixture = Path(__file__).resolve().parents[2] / "contracts/fixtures/demo-pr/input.json"
        diff = json.loads(fixture.read_bytes())["diff"]
        connection = https.return_value
        response = connection.getresponse.return_value
        response.status, response.length = 200, 0
        response.read.return_value = diff.encode()
        self.assertEqual(self.github.diff(new, "", max_bytes=100), diff)
        self.assertEqual(connection.request.call_args.args,
                         ("GET", "/repos/example/demo/compare/" + "a"*40 + "..." + "c"*40))
        with self.assertRaises(OverflowError):
            self.github.diff(new, "", max_bytes=1)
        response.status = 302
        with self.assertRaises(OSError):
            self.github.diff(new, "", max_bytes=100)

    def test_concurrent_redelivery_and_rollback(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Lock

        body = json.dumps(self.event).encode()
        self.headers["X-Hub-Signature-256"] = "sha256=" + hmac.digest(
            self.secret, body, "sha256").hex()
        lock = Lock()

        def register(installation, delivery):
            with lock:
                return self.register(installation, delivery)

        def fail(*args):
            raise OSError("transaction aborted")

        with self.assertRaises(OSError):
            self.github.webhook(body, self.headers, self.secret, fail)
        with ThreadPoolExecutor(max_workers=4) as pool:
            codes = list(pool.map(lambda _: self.github.webhook(
                body, self.headers, self.secret, register), range(12)))
        self.assertEqual(codes.count(202), 1)
        self.assertEqual(codes.count(200), 11)
        self.assertEqual(len(self.runs), 1)
