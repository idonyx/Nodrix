import secrets
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from platform_app.api import create_app
from platform_app.backup import copy
from platform_app.db import initialize
from platform_app.examples import hello


class AccessTests(unittest.TestCase):
    def test_scoped_tokens_audit_and_restore(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        path = folder / "first.db"
        engine, workspace = initialize(path)
        engine.dispose()
        engine, other = initialize(folder / "second.db")
        engine.dispose()
        accounts = {}
        def user(space, role):
            token = secrets.token_urlsafe()
            accounts[token] = space, role+"-user", role
            return {"Authorization": "Bearer " + token}

        owner, editor = user(workspace,"owner"), user(workspace,"editor")
        outsider, reader = user(other,"owner"), user(workspace,"viewer")
        url = "/api/v1/workspaces/"+workspace
        with TestClient(create_app(path, worker=False, accounts=accounts),base_url="http://localhost") as c:
            self.assertEqual(c.get("/api/v1/session").status_code,401)
            self.assertEqual(c.get(url+"/documents",headers=outsider).status_code,401)
            self.assertEqual(c.post(url+"/documents",headers=reader,json={}).status_code,403)
            body = dict(name="private",definition=hello)
            draft = c.post(url+"/workflows",json=body,headers=editor).json()
            key = url+"/workflows/"+draft["id"]
            self.assertEqual(c.get(key,headers=reader).status_code,200)
            self.assertEqual(c.get(key,headers=outsider).status_code,401)
            version = c.post(key+"/versions",headers=editor,json=dict(revision=1)).json()
            self.assertEqual(c.get(url+"/audit",headers=editor).status_code,403)
            log = c.get(url+"/audit",headers=owner)
            self.assertEqual(len(log.json()["items"]),2)
            self.assertNotIn("private",log.text)
            self.assertNotIn(editor["Authorization"],log.text)
        copy(path,folder/"backup.db")
        with self.assertRaises(FileExistsError):
            copy(path,folder/"backup.db")
        copy(folder/"backup.db",folder/"restored.db")
        app = create_app(folder/"restored.db",accounts=accounts,worker=False)
        with TestClient(app,base_url="http://localhost") as c:
            restored = c.get(url+"/versions/"+version["versionId"],headers=owner).json()
            self.assertEqual(restored["digest"],version["digest"])
