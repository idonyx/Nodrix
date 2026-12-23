import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from platform_app.api import create_app
from platform_app.examples import fixture


class EditorContract(unittest.TestCase):
    def test_graph_to_text_and_back(self):
        with TemporaryDirectory() as folder:
            app = create_app(Path(folder) / "editor.db", worker=False)
            with TestClient(app, base_url="http://127.0.0.1") as client:
                workspace = client.get("/api/v1/session").json()["workspaceId"]
                base = f"/api/v1/workspaces/{workspace}"
                source = client.post(base + "/dsl/format", json={
                    "definition": fixture("hello/definition")
                })
                self.assertEqual(source.json(), fixture("hello/source"))
                parsed = client.post(base + "/dsl/parse", json=source.json())
                self.assertEqual(parsed.json(), fixture("hello/parsed"))
                for kind in ("duplicate", "reference"):
                    with self.subTest(kind=kind):
                        result = client.post(base + "/dsl/parse",
                                             json=fixture(f"dsl/{kind}-request"))
                        self.assertEqual(result.status_code, 200)
                        self.assertEqual(result.json(), fixture(f"dsl/{kind}-response"))

                draft = client.post(base + "/workflows", json={
                    "name": "hello", "definition": parsed.json()["definition"]
                }).json()
                self.assertEqual((draft["source"], draft["sourceDirty"], draft["layout"]),
                                 ("", False, {}))
                url = base + "/workflows/" + draft["id"] + "/validate"
                valid = client.post(url, json={"definition": draft["definition"]}).json()
                self.assertEqual(valid, dict(order=["start", "message", "result"], issues=[]))
                cycle = client.post(url, json={"definition": fixture("invalid-cycle")})
                self.assertEqual(cycle.status_code, 200)
                self.assertTrue(cycle.json()["issues"])
