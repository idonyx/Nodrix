import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts"


def read(path):
    return json.loads((CONTRACTS / path).read_text(encoding="utf-8"))


def fixture(path):
    return read("fixtures/" + path)


class ContractTests(unittest.TestCase):
    def test_examples(self):
        schema = read("v1.schema.json")
        Draft202012Validator.check_schema(schema)
        checker = FormatChecker()
        for path, kind in fixture("index.json").items():
            with self.subTest(path=path):
                validator = Draft202012Validator(
                    {**schema, "$ref": "#/$defs/" + kind}, format_checker=checker
                )
                validator.validate(fixture(path))

    def test_unknown_node_option(self):
        graph = fixture("hello/definition.json")
        graph["nodes"][0]["config"]["unexpected"] = True
        self.assertFalse(Draft202012Validator(read("v1.schema.json")).is_valid(graph))

    def test_hello_consistency(self):
        draft = fixture("hello/draft.json")
        graph = fixture("hello/definition.json")
        self.assertEqual(draft["definition"], graph)
        self.assertEqual(fixture("hello/source.json"), {"source": draft["source"]})
        self.assertEqual(fixture("hello/parsed.json"), {"definition": graph, "issues": []})
        for name in ("running", "succeeded", "timeout", "cancelled"):
            snapshot = fixture(f"hello/{name}.json")
            self.assertCountEqual(
                [node["nodeId"] for node in snapshot["nodes"]],
                [node["id"] for node in graph["nodes"]],
            )
