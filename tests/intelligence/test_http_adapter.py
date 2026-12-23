"""Exercise the OpenAI-compatible adapter over a real loopback HTTP socket.

No third-party network or key is used: the deterministic model server below is
local test infrastructure, while the production adapter path is not mocked.
"""
import json
import threading
import unittest
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from intelligence import Model, complete, error
from intelligence.budget import RunBudget


class Handler(BaseHTTPRequestHandler):
    responses = []
    received = []
    delay = 0

    def log_message(self, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        type(self).received.append(dict(
            path=self.path, method=self.command, body=json.loads(raw),
            authorization=self.headers.get("Authorization"),
        ))
        import time
        if type(self).delay:
            time.sleep(type(self).delay)
        status, payload = type(self).responses.pop(0)
        raw = json.dumps(payload).encode()
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            pass


class Adapter:
    def __init__(self, port):
        self.models = {"local": Model(
            f"http://127.0.0.1:{port}/v1/chat/completions", "loopback-model", 32,
            lambda messages: 20, api_key="test-key", allow_external=False,
            tools_bound=lambda messages, tools: 24)}
        self.budget = RunBudget(1000)

    def reserve(self, execution, index, limit):
        return self.budget.reserve(execution, index, limit)

    def settle(self, key, usage):
        return self.budget.settle(key, usage)


class HttpAdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        Handler.responses = []
        Handler.received = []
        Handler.delay = 0

    def request(self, deadline=30):
        return dict(executionId="exec", deadline=(datetime.now(UTC) + timedelta(seconds=deadline)).isoformat())

    def test_success_headers_body_and_measured_usage(self):
        Handler.responses = [(200, dict(
            choices=[dict(message=dict(content="ok"), finish_reason="stop")],
            usage=dict(prompt_tokens=5, completion_tokens=2, total_tokens=7)))]
        ports = Adapter(self.port)
        answer = complete(self.request(), ports, "local",
                          [dict(role="user", content="hello")])
        self.assertEqual(answer["output"]["summary"], "ok")
        self.assertEqual(answer["usage"]["status"], "measured")
        self.assertEqual((answer["usage"]["inputTokens"], answer["usage"]["outputTokens"]), (5, 2))
        self.assertEqual((ports.budget.used, ports.budget.reserved), (7, 0))
        sent = Handler.received[0]
        self.assertEqual((sent["method"], sent["path"]), ("POST", "/v1/chat/completions"))
        self.assertEqual(sent["authorization"], "Bearer test-key")
        self.assertEqual(sent["body"]["model"], "loopback-model")
        self.assertEqual(sent["body"]["max_tokens"], 32)
        self.assertFalse(sent["body"]["stream"])

    def test_http_errors_are_classified_and_retryable(self):
        for status, retryable in ((500, True), (429, True), (400, False)):
            with self.subTest(status=status):
                Handler.responses = [(status, {"error": "nope"})]
                ports = Adapter(self.port)
                answer = complete(self.request(), ports, "local",
                                  [dict(role="user", content="hello")])
                self.assertEqual(answer["error"]["code"], "provider_error")
                self.assertIs(answer["error"]["retryable"], retryable)
                # Unknown usage keeps the reservation charged (not silently refunded).
                self.assertEqual(ports.budget.reserved, 52)

    def test_unknown_and_inconsistent_usage(self):
        Handler.responses = [(200, dict(choices=[dict(message=dict(content="ok"))]))]
        ports = Adapter(self.port)
        answer = complete(self.request(), ports, "local", [dict(role="user", content="x")])
        self.assertEqual(answer["usage"]["status"], "unknown")
        self.assertEqual(ports.budget.reserved, 52)

        Handler.responses = [(200, dict(
            choices=[dict(message=dict(content="ok"))],
            usage=dict(prompt_tokens=5, completion_tokens=2, total_tokens=20)))]
        ports = Adapter(self.port)
        answer = complete(self.request(), ports, "local", [dict(role="user", content="x")])
        self.assertEqual(answer["error"]["code"], "invalid_usage")
        self.assertEqual(ports.budget.reserved, 52)

    def test_provider_overrun_and_timeout(self):
        Handler.responses = [(200, dict(
            choices=[dict(message=dict(content="ok"))],
            usage=dict(prompt_tokens=25, completion_tokens=2)))]
        ports = Adapter(self.port)
        answer = complete(self.request(), ports, "local", [dict(role="user", content="x")])
        self.assertEqual(answer["error"]["code"], "token_overrun")
        self.assertEqual((ports.budget.used, ports.budget.reserved), (27, 0))

        Handler.delay = 1.2
        Handler.responses = [(200, dict(choices=[dict(message=dict(content="late"))]))]
        ports = Adapter(self.port)
        answer = complete(self.request(deadline=0.25), ports, "local",
                          [dict(role="user", content="x")])
        self.assertEqual(answer["error"]["code"], "timeout")
        self.assertTrue(answer["error"]["retryable"])
        self.assertEqual(ports.budget.reserved, 52)

    def test_external_model_requires_explicit_permission(self):
        model = Model(f"http://127.0.0.1:{self.port}/v1/chat/completions", "m", 10,
                      lambda messages: 10)
        ports = type("P", (), {"models": {"openai": model}})()
        answer = complete(self.request(), ports, "openai", [dict(role="user", content="x")])
        self.assertEqual(answer["error"]["code"], "external_denied")
        self.assertEqual(Handler.received, [])


if __name__ == "__main__":
    unittest.main()
