"""End-to-end RAG against a loopback OpenAI-compatible HTTP server.

The model is deterministic test infrastructure, but the platform runs the real
worker, reserves real budget, posts real HTTP and persists real run history.
"""
import json
import threading
import time
import unittest
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from intelligence import Model
from platform_app.api import create_app
from platform_app.examples import fixture


class Handler(BaseHTTPRequestHandler):
    responses = []
    received = []

    def log_message(self, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length))
        type(self).received.append(dict(path=self.path, body=body,
                                         authorization=self.headers.get("Authorization")))
        status, data = type(self).responses.pop(0)
        raw = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class RealRagTests(unittest.TestCase):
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

    def model(self):
        return Model(f"http://127.0.0.1:{self.port}/v1/chat/completions", "loopback",
                     64, lambda messages: 500, api_key="server-key",
                     tools_bound=lambda messages, tools: 700)

    def test_documents_sources_delete_and_token_accounting_over_http(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        Handler.responses = [
            (200, {"choices": [{"message": {"content": "Порт 8090."},
                                "finish_reason": "stop"}],
                   "usage": {"prompt_tokens": 21, "completion_tokens": 5, "total_tokens": 26}}),
        ]
        app = create_app(folder / "rag.sqlite", worker=True, models={"local": self.model()})
        with TestClient(app, base_url="http://127.0.0.1") as c:
            workspace = c.get("/api/v1/session").json()["workspaceId"]
            base = "/api/v1/workspaces/" + workspace
            doc = c.post(base + "/documents", json={
                "name": "guide.md", "text": "Обзор\n\nПорт сервиса 8090.\n\nДругая секция"}).json()
            self.assertEqual(doc["status"], "ready")
            graph = fixture("hello/definition")
            graph["nodes"][1].update(
                type="llm", config={"provider": "local", "query": "Какой порт сервиса?",
                                    "instruction": "Ответь кратко."})
            draft = c.post(base + "/workflows", json={"name": "rag", "definition": graph}).json()
            version = c.post(base + "/workflows/" + draft["id"] + "/versions",
                             json={"revision": 1}).json()
            started = c.post(base + "/runs", headers={"Idempotency-Key": "rag-1"},
                             json={"versionId": version["versionId"], "input": {}, "tokenLimit": 700})
            self.assertEqual(started.status_code, 202, started.text)
            url = base + "/runs/" + started.json()["runId"]
            for _ in range(150):
                run = c.get(url).json()
                if run["status"] in ("succeeded", "failed"):
                    break
                time.sleep(.03)
            self.assertEqual(run["status"], "succeeded", run)
            self.assertEqual(run["result"]["summary"], "Порт 8090.")
            source, = run["result"]["sources"]
            self.assertEqual(source["documentId"], doc["id"])
            self.assertEqual((source["ordinal"], source["text"]), (2, "Порт сервиса 8090."))
            self.assertEqual(len(run["usage"]), 1)
            self.assertEqual(run["usage"][0]["status"], "measured")
            self.assertEqual(run["usage"][0]["inputTokens"], 21)
            # Budget reservation was settled to the measured total.
            self.assertEqual(len(Handler.received), 1)
            sent = Handler.received[0]
            self.assertEqual(sent["path"], "/v1/chat/completions")
            self.assertEqual(sent["authorization"], "Bearer server-key")
            self.assertIn("Инструкция шага", sent["body"]["messages"][0]["content"])
            user = json.loads(sent["body"]["messages"][-1]["content"])
            self.assertEqual(user["sources"][0]["documentId"], doc["id"])

            # Deleting the source immediately removes it from retrieval and avoids a model call.
            self.assertEqual(c.delete(base + "/documents/" + doc["id"]).status_code, 204)
            started2 = c.post(base + "/runs", headers={"Idempotency-Key": "rag-2"},
                              json={"versionId": version["versionId"], "input": {}, "tokenLimit": 700}).json()
            url2 = base + "/runs/" + started2["runId"]
            for _ in range(150):
                run2 = c.get(url2).json()
                if run2["status"] in ("succeeded", "failed"):
                    break
                time.sleep(.03)
            self.assertEqual(run2["status"], "succeeded", run2)
            self.assertEqual(run2["result"]["summary"], "Источники не найдены.")
            self.assertEqual(run2["result"]["sources"], [])
            self.assertEqual(len(Handler.received), 1)

    def test_agent_tool_calling_and_usage_sum(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        call = {"id": "call-1", "type": "function",
                "function": {"name": "search_knowledge", "arguments": '{"query":"порт"}'}}
        Handler.responses = [
            (200, {"choices": [{"message": {"content": None, "tool_calls": [call]},
                                "finish_reason": "tool_calls"}],
                   "usage": {"prompt_tokens": 30, "completion_tokens": 7, "total_tokens": 37}}),
            (200, {"choices": [{"message": {"content": "8090"},
                                "finish_reason": "stop"}],
                   "usage": {"prompt_tokens": 45, "completion_tokens": 2, "total_tokens": 47}}),
        ]
        app = create_app(folder / "agent.sqlite", worker=True, models={"local": self.model()})
        with TestClient(app, base_url="http://127.0.0.1") as c:
            workspace = c.get("/api/v1/session").json()["workspaceId"]
            base = "/api/v1/workspaces/" + workspace
            doc = c.post(base + "/documents", json={"name": "port.txt", "text": "порт 8090"}).json()
            graph = fixture("hello/definition")
            graph["nodes"][1].update(type="llm", config={
                "provider": "local", "query": "Какой порт?", "tools": ["search_knowledge"]})
            draft = c.post(base + "/workflows", json={"name": "tool", "definition": graph}).json()
            version = c.post(base + "/workflows/" + draft["id"] + "/versions",
                             json={"revision": 1}).json()
            started = c.post(base + "/runs", headers={"Idempotency-Key": "agent-1"},
                             json={"versionId": version["versionId"], "input": {}, "tokenLimit": 1500})
            self.assertEqual(started.status_code, 202, started.text)
            url = base + "/runs/" + started.json()["runId"]
            for _ in range(150):
                run = c.get(url).json()
                if run["status"] in ("succeeded", "failed"):
                    break
                time.sleep(.03)
            self.assertEqual(run["status"], "succeeded", run)
            self.assertEqual(run["result"]["summary"], "8090")
            self.assertEqual(run["result"]["sources"][0]["documentId"], doc["id"])
            # Every HTTP call is settled separately for auditing; the totals agree
            # with the aggregated usage returned by the agent loop.
            self.assertEqual(len(run["usage"]), 2)
            self.assertTrue(all(item["status"] == "measured" for item in run["usage"]))
            self.assertEqual(sum(item["inputTokens"] for item in run["usage"]), 75)
            self.assertEqual(sum(item["outputTokens"] for item in run["usage"]), 9)
            self.assertEqual(len(Handler.received), 2)
            second = Handler.received[1]["body"]["messages"]
            self.assertEqual(second[-1]["role"], "tool")
            self.assertEqual(json.loads(second[-1]["content"])["sources"][0]["documentId"], doc["id"])
            self.assertIn("tools", Handler.received[0]["body"])


if __name__ == "__main__":
    unittest.main()
