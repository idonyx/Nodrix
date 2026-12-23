import json
import unittest
from unittest.mock import Mock, patch

from src.intelligence import Model, execute
from src.intelligence.knowledge import Knowledge


class KnowledgeTests(unittest.TestCase):
    workspace_id = "one"

    def authorize(self, run, execution):
        return run == "run" and execution in ("a", "b", "exec")

    def setUp(self):
        self.knowledge = Knowledge("one")
        self.models = {"local": Model("http://127.0.0.1/v1/chat/completions", "test", 20, lambda _: 500)}
        self.reserve = Mock(return_value="reservation")
        self.settle = Mock()

    def run_node(self, kind, config, inputs=None):
        return execute(dict(runId="run", type=kind, config=config, inputs=inputs or {},
                            executionId="exec", deadline="2099-01-01T00:00:00Z"), self)

    @patch("src.intelligence.post")
    def test_answer_then_delete(self, post):
        self.knowledge.index("doc", "guide.md", "# Запуск\n\nПорт сервиса 8090.".encode())
        post.return_value = 200, {"choices": [{"message": {"content": "8090"}}]}
        config = {"provider": "local", "query": "Какой порт сервиса?"}
        answer = self.run_node("llm", config)
        source, = answer["output"]["sources"]
        self.assertEqual((source["documentId"], source["ordinal"]), ("doc", 2))
        self.assertEqual(answer["output"]["summary"], "8090")
        messages = json.loads(post.call_args.args[2])["messages"]
        self.assertEqual(json.loads(messages[-1]["content"])["sources"], [source])
        self.reserve.assert_called_once_with("exec", 0, 520)
        self.settle.assert_called_once_with("reservation", answer["usage"])
        self.assertEqual(answer["usage"]["status"], "unknown")
        self.knowledge.delete("doc")
        self.assertEqual(self.run_node("llm", config)["output"],
                         {"summary": "Источники не найдены.", "sources": []})
        post.assert_called_once()
        self.reserve.assert_called_once()

    def test_versions_scope_and_ranking(self):
        raw = b"old\r\n\r\nvalue"
        self.knowledge.index("a", "file.txt", raw)
        self.assertEqual(self.knowledge.index("b", "copy.md", b"old\n\nvalue"), "a")
        self.assertEqual(len(self.knowledge.search("old")), 1)
        other = Knowledge("two")
        other.index("a", "private.txt", b"secret")
        self.assertEqual(self.knowledge.search("secret"), [])
        self.knowledge.index("a", "file.txt", b"hit\n\n" * 7 + b"hit best")
        self.assertFalse(self.knowledge.search("old"))
        hits = self.run_node("retrieve", {"query": "hit best"})["output"]["sources"]
        self.assertEqual([x["ordinal"] for x in hits], [8, 1, 2, 3, 4])
        self.assertEqual(other.search("secret")[0]["text"], "secret")

    def test_reject_invalid_document(self):
        for name, raw in [("a.pdf", b"text"), ("a.md", b"\xff"), ("a.txt", b"x" * (2**21 + 1))]:
            with self.assertRaises(ValueError):
                self.knowledge.index("a", name, raw)

    def test_tools(self):
        def call(name, args):
            return self.run_node("tool", {"name": name, "arguments": args}, {"selected": {"diff": "+ x"}})

        self.assertEqual(call("read_diff", {})["output"], {"diff": "+ x"})
        self.assertEqual(call("shell", {})["error"]["code"], "tool_denied")
        self.assertEqual(call("read_diff", {"path": "x"})["error"]["code"], "invalid_arguments")
        self.knowledge.index("a", "a.txt", b"hello")
        for args in ({"query": "hello", "workspaceId": "other"}, {"query": []}, {"query": " "}):
            self.assertEqual(call("search_knowledge", args)["error"]["code"], "invalid_arguments")
        self.assertEqual(call("search_knowledge", {"query": "hello"})["output"]["sources"][0]["text"], "hello")
        self.reserve.assert_not_called()

    def test_missing_ports(self):
        req = dict(runId="run", executionId="exec", type="retrieve", config={"query": "hello"}, inputs={})
        self.assertEqual(execute(req, None)["error"]["code"], "access_denied")
        self.knowledge.index("a", "a.txt", b"hello")
        self.settle = None
        req.update(type="llm", deadline="2099-01-01T00:00:00Z")
        req["config"]["provider"] = "local"
        self.assertEqual(execute(req, self)["error"]["code"], "budget_unavailable")
        self.reserve.assert_not_called()

    @patch("src.intelligence.post")
    def test_step_instruction_and_handoff(self, post):
        self.knowledge.index("doc", "guide.md", b"port 8080")
        post.return_value = 200, {"choices": [{"message": {"content": "8080"}}]}
        config = {"provider": "local", "query": "port?",
                  "instruction": "Ответь одним числом.", "handoff": True}
        answer = self.run_node("llm", config, {"prior": {"summary": "Первый агент"}})
        self.assertEqual(answer["output"]["summary"], "8080")
        messages = json.loads(post.call_args.args[2])["messages"]
        self.assertIn("Ответь одним числом.", messages[0]["content"])
        user = json.loads(messages[-1]["content"])
        self.assertEqual(user["previousResults"], {"prior": {"summary": "Первый агент"}})
        self.assertEqual(user["sources"][0]["documentId"], "doc")
        # Unknown/extra config fields remain rejected rather than silently ignored.
        bad = dict(config, command="shell")
        self.assertEqual(self.run_node("llm", bad)["error"]["code"], "invalid_config")
        bad = dict(config, handoff="yes")
        self.assertEqual(self.run_node("llm", bad)["error"]["code"], "invalid_config")
        bad = dict(config, instruction="x" * 4001)
        self.assertEqual(self.run_node("llm", bad)["error"]["code"], "invalid_config")
