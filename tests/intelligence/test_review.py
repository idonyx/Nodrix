import json
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

from src.intelligence import Model, execute


def fixture(name):
    path = Path(__file__).resolve().parents[2] / "contracts/fixtures/demo-pr"
    return json.loads((path / (name + ".json")).read_text(encoding="utf-8"))


def request(provider, execution="a"):
    return dict(runId="run", type="review", config={"provider": provider}, executionId=execution,
                inputs={"diff": fixture("input")}, deadline="2099-01-01T00:00:00Z")


reply = {"choices": [{"message": {"content": "OK"}}],
         "usage": {"prompt_tokens": 8, "completion_tokens": 2}}


class Review(unittest.TestCase):
    workspace_id = "one"

    def authorize(self, run, execution):
        return run == "run" and execution in ("a", "b", "exec")

    def setUp(self):
        self.models = {"local": Model("http://127.0.0.1/v1/chat/completions", "test", 4, lambda _: 10)}
        self.lock = threading.Lock()
        self.remaining = 14
        self.settled = []

    def reserve(self, execution, index, limit):
        with self.lock:
            self.assertEqual((index, limit), (0, 14))
            if limit <= self.remaining:
                self.remaining -= limit
                return execution

    def settle(self, reservation, usage):
        self.settled.append((reservation, usage))

    def test_demo(self):
        for name, end in [("input", "succeeded-fix"), ("input-true", "succeeded-ok")]:
            expected = next(n["output"] for n in fixture(end)["nodes"] if n["nodeId"] == "review")
            req = request("demo")
            req["inputs"]["diff"] = fixture(name)
            self.assertEqual(execute(req, None), {"output": expected, "artifacts": []})

    def test_local_http(self):
        class Handler(BaseHTTPRequestHandler):
            def do_POST(handler):
                self.path = handler.path
                self.body = json.loads(handler.rfile.read(int(handler.headers["Content-Length"])))
                handler.send_response(200)
                handler.end_headers()
                handler.wfile.write(json.dumps(reply).encode())

            def log_message(self, *args):
                pass

        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            server.timeout = 3
            thread = threading.Thread(target=server.handle_request)
            thread.start()
            url = f"http://127.0.0.1:{server.server_port}/v1/chat/completions"
            self.models["local"] = replace(self.models["local"], endpoint=url)
            response = execute(request("local"), self)
            thread.join()
        self.assertEqual(self.path, "/v1/chat/completions")
        self.assertEqual(self.body["max_tokens"], 4)
        self.assertEqual(self.body["messages"][-1]["content"], fixture("input")["diff"])
        self.assertEqual(response["output"], {"summary": "OK", "sources": []})
        self.assertEqual(response["usage"]["inputTokens"], 8)
        self.assertEqual(self.settled, [("a", response["usage"])])

    @patch("src.intelligence.post", return_value=(200, reply))
    def test_external_and_concurrent_limit(self, post):
        barrier = threading.Barrier(2, timeout=3)
        model = replace(self.models["local"], endpoint="https://example.invalid/v1/chat/completions",
                        input_bound=lambda _: (barrier.wait(), 10)[1])
        self.models["openai"] = model
        self.assertEqual(execute(request("openai"), self)["error"]["code"], "external_denied")
        self.models["openai"] = replace(model, allow_external=True)
        with ThreadPoolExecutor(2) as pool:
            responses = list(pool.map(lambda x: execute(request("openai", x), self), ["a", "b"]))
        self.assertCountEqual([r.get("error", {}).get("code") for r in responses], [None, "token_limit"])
        post.assert_called_once()
        self.assertEqual(len(self.settled), 1)

    @patch("src.intelligence.post")
    def test_unknown_and_tool_denied(self, post):
        post.return_value = 200, {"choices": [{"message": {"tool_calls": [{"name": "shell"}]}}]}
        self.assertEqual(execute(request("local"), self)["error"]["code"], "tool_denied")
        self.assertEqual(self.settled[0][1]["status"], "unknown")
        self.assertIsNone(self.settled[0][1]["inputTokens"])

    @patch("src.intelligence.post", side_effect=TimeoutError)
    def test_timeout(self, post):
        self.assertEqual(execute(request("local"), self)["error"]["code"], "timeout")
        self.assertEqual(self.settled[0][1]["status"], "unknown")

    def test_no_bound(self):
        self.models["local"] = replace(self.models["local"], input_bound=lambda _: None)
        self.assertEqual(execute(request("local"), self)["error"]["code"], "unbounded_tokens")
        self.assertEqual(self.remaining, 14)
