import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from fastapi.testclient import TestClient

from platform_app.api import create_app
from platform_app.examples import fixture


class EditorTests(unittest.TestCase):
    def test_reopen_edits_preserves_published_version(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "test.db"
            hello = fixture("hello/draft")
            fields = ("name", "definition", "layout", "source", "sourceDirty")
            data = {key: hello[key] for key in fields}
            with TestClient(create_app(path, worker=False), base_url="http://127.0.0.1") as client:
                workspace = client.get("/api/v1/session").json()["workspaceId"]
                base = f"/api/v1/workspaces/{workspace}"
                draft = client.post(base + "/workflows", json=data).json()
                url = base + "/workflows/" + draft["id"]
                revision = {"revision": draft["revision"]}
                version = client.post(url + "/versions", json=revision).json()
                history = base + "/versions/" + version["versionId"]
                original = client.get(history).json()
                self.assertEqual(original["definition"], hello["definition"])
                self.assertEqual(original["layout"], hello["layout"])

                moved = dict(data, **revision, layout={"message": {"x": 120, "y": -20}})
                saved = client.put(url, json=moved).json()
                self.assertEqual(client.put(url, json=dict(data, **revision)).status_code, 409)
                self.assertEqual(client.post(url + "/versions", json=revision).status_code, 409)

            with TestClient(create_app(path, worker=False), base_url="http://127.0.0.1") as client:
                client.get("/api/v1/session")
                self.assertEqual(client.get(url).json(), saved)
                self.assertEqual(saved["layout"], moved["layout"])
                # The editor supplies both representations. DSL conversion is tested separately.
                moved["revision"] = saved["revision"]
                moved["source"] = moved["source"].replace("Привет, мир!", "Привет, Марк!")
                moved["definition"]["nodes"][1]["config"]["text"] = "Привет, Марк!"
                self.assertEqual(client.put(url, json=moved).status_code, 200)
                current = client.get(url).json()
                for key in fields:
                    self.assertEqual(current[key], moved[key])
                self.assertEqual(current["latestVersionId"], version["versionId"])
                self.assertEqual(client.get(history).json(), original)

    def test_direct_link_and_session_boundary(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            dist = root / "dist"
            (dist / "assets").mkdir(parents=True)
            (dist / "index.html").write_text("editor", encoding="utf8")
            (dist / "assets/main.js").write_text("app", encoding="utf8")
            app = create_app(root / "test.db", worker=False, web_dist=dist)
            with TestClient(app, base_url="http://127.0.0.1") as client:
                self.assertEqual(client.get("/").text, "editor")
                self.assertEqual(client.get("/app/workflows").text, "editor")
                self.assertEqual(client.get(f"/app/workflows/{uuid4()}").text, "editor")
                self.assertEqual(client.get("/assets/main.js").text, "app")
                self.assertEqual(client.get("/assets/missing.js").status_code, 404)
                self.assertEqual(client.get("/", headers={"Host": "example.org"}).status_code, 401)
                self.assertEqual(client.get("/api/v1/workspaces/x/workflows").status_code, 401)
                client.get("/api/v1/session")
                self.assertEqual(client.get("/api/v1/missing").status_code, 404)

    def test_open_older_draft_from_list(self):
        with TemporaryDirectory() as folder:
            app = create_app(Path(folder) / "test.db", worker=False)
            with TestClient(app, base_url="http://127.0.0.1") as client:
                workspace = client.get("/api/v1/session").json()["workspaceId"]
                url = f"/api/v1/workspaces/{workspace}/workflows"
                graph = fixture("empty")["definition"]
                ids = []
                for i in range(26):
                    draft = client.post(url, json={"name": str(i), "definition": graph})
                    self.assertEqual(draft.status_code, 201)
                    ids.append(draft.json()["id"])
                first = client.get(url).json()
                self.assertEqual(len(first["items"]), 25)
                second = client.get(url, params={"cursor": first["nextCursor"]}).json()
                self.assertIsNone(second["nextCursor"])
                items = first["items"] + second["items"]
                self.assertCountEqual([item["id"] for item in items], ids)
                older = second["items"][0]
                reopened = client.get(url + "/" + older["id"]).json()
                self.assertEqual(older, {key: reopened[key] for key in
                                         ("id", "name", "revision", "latestVersionId")})

    def test_reopen_unapplied_source(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "test.db"
            draft = fixture("hello/draft")
            data = {key: draft[key] for key in ("name", "definition", "source", "sourceDirty")}
            data["layout"] = {"start": {"x": 12, "y": -3}}
            with TestClient(create_app(path, worker=False), base_url="http://127.0.0.1") as client:
                workspace = client.get("/api/v1/session").json()["workspaceId"]
                base = f"/api/v1/workspaces/{workspace}"
                created = client.post(base + "/workflows", json=data).json()
                self.assertEqual(created["source"], data["source"])
                url = base + "/workflows/" + created["id"]
                data.update(revision=created["revision"], sourceDirty=True,
                            **fixture("dsl/duplicate-request"))
                saved = client.put(url, json=data)
                self.assertEqual(saved.status_code, 200)

            with TestClient(create_app(path, worker=False), base_url="http://127.0.0.1") as client:
                client.get("/api/v1/session")
                reopened = client.get(url).json()
                self.assertEqual(reopened, saved.json())
                for key in ("source", "sourceDirty", "definition", "layout"):
                    self.assertEqual(reopened[key], data[key])
                response = client.post(url + "/versions", json={"revision": reopened["revision"]})
                self.assertEqual(response.status_code, 422)
