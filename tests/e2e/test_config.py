import base64
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from fastapi.testclient import TestClient

from platform_app.api import create_app_from_config
from platform_app.config import ConfigurationError, connection_state, load_config


class ConfigTests(unittest.TestCase):
    def write(self, folder, data):
        path = folder / "nodrix.json"
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return path

    def test_public_config_builds_real_adapters_without_leaking_secrets(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        env = {"LOCAL_MODEL_KEY": "local-secret-value-123", "GH_TOKEN": "gh-token-value",
               "GH_WEBHOOK": "webhook-secret-value-987", "METRICS_KEY": "metrics-value"}
        version_id = str(uuid4())
        data = {
            "profile": "public",
            "database": {"path": "data/public.sqlite3"},
            "webDist": str(Path("web") / "dist"),
            "worker": False,
            "metricsTokenEnv": "METRICS_KEY",
            "models": {
                "local": {"endpoint": "http://127.0.0.1:11434/v1/chat/completions",
                           "model": "qwen-test", "maxTokens": 128, "inputBound": 1024,
                           "toolsBound": 2048, "apiKeyEnv": "LOCAL_MODEL_KEY"},
                "openai": {"endpoint": "https://api.example.test/v1/chat/completions",
                            "model": "hosted-test", "maxTokens": 64, "inputBound": 500,
                            "allowExternal": True, "apiKeyEnv": "OPENAI_KEY"},
            },
            "auth": {"devResetTokens": True, "publicBaseUrl": "https://nodrix.example"},
            "quotas": {"runsPerDay": 10},
            "github": {"installationId": 11, "repoId": 22, "fullName": "example/repo",
                       "versionId": version_id, "tokenEnv": "GH_TOKEN",
                       "webhookSecretEnv": "GH_WEBHOOK"},
            "snapshots": [{
                "versionId": version_id, "snapshotId": str(uuid4()), "revision": "a" * 40,
                "workflowId": str(uuid4()), "userId": str(uuid4()), "workspaceId": "current",
                "files": {"main.py": "print('hi')\n",
                          "check.py": {"base64": base64.b64encode(b"assert True\n").decode()}},
                "tests": ["check.py"],
            }],
        }
        env["OPENAI_KEY"] = "openai-secret-value"
        path = self.write(folder, data)
        config = load_config(path, env)
        self.assertEqual(config.profile, "public")
        self.assertEqual(config.metrics_token, "metrics-value")
        self.assertEqual(config.models["local"].api_key, "local-secret-value-123")
        self.assertTrue(config.models["openai"].allow_external)
        self.assertTrue(config.models["local"].input_bound([]))
        self.assertIsNotNone(config.github)
        state = json.dumps(connection_state(config))
        for secret in ("local-secret-value-123", "openai-secret-value", "gh-token-value",
                       "webhook-secret-value-987", "metrics-value"):
            self.assertNotIn(secret, state)
        self.assertNotIn("gh-token-value", repr(config))
        self.assertNotIn("webhook-secret-value-987", repr(config))

        app = create_app_from_config(path, env)
        with TestClient(app, base_url="http://localhost") as c:
            registered = c.post("/api/v1/auth/register", json={
                "email": "owner@example.com", "password": "CorrectHorse123", "name": "Owner"})
            self.assertEqual(registered.status_code, 201, registered.text)
            base = "/api/v1/workspaces/" + registered.json()["workspaceId"]
            connections = c.get(base + "/connections")
            self.assertEqual(connections.status_code, 200, connections.text)
            self.assertNotIn("secret-value", connections.text.lower())
            self.assertNotIn("gh-token", connections.text.lower())
            items = {i["provider"]: i for i in connections.json()["items"]}
            self.assertTrue(items["local"]["available"])
            self.assertTrue(items["openai"]["available"])
            self.assertEqual(items["openai"]["mode"], "external")
            self.assertTrue(items["openai"]["allowExternal"])
            self.assertTrue(items["openai"]["apiKeyConfigured"])
            self.assertEqual(connections.json()["profile"], "public")
            self.assertEqual(c.app.state.config.settings if False else c.app.state.config.profile, "public")
            # The "current" snapshot was bound to the initial workspace, not a placeholder.
            for snapshot in app.state.config.snapshots.values():
                self.assertNotEqual(snapshot.scope.workspace, "__current__")
                self.assertEqual(snapshot.files["main.py"], b"print('hi')\n")
            self.assertEqual(c.get("/api/v1/metrics").status_code, 401)
            self.assertEqual(c.get("/api/v1/metrics", headers={"X-Metrics-Token": "metrics-value"}).status_code, 200)

    def test_bad_configurations_are_rejected_without_echoing_secrets(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        good = {"profile": "local", "models": {"local": {
            "endpoint": "http://127.0.0.1:8000/v1/chat", "model": "m",
            "maxTokens": 10, "inputBound": 20}}}
        variants = [
            {**good, "unknown": True},
            {**good, "profile": "magic"},
            {**good, "models": {"local": {**good["models"]["local"],
                                          "endpoint": "http://192.168.1.10:8000/v1/chat"}}},
            {**good, "models": {"local": {**good["models"]["local"], "allowExternal": True}}},
            {**good, "models": {"local": {**good["models"]["local"], "inputBound": 0}}},
            {**good, "models": {"local": {**good["models"]["local"], "maxTokens": 0}}},
            {**good, "models": {"openai": {"endpoint": "https://api.example.test/v1/chat", "model": "m",
                                            "maxTokens": 10, "inputBound": 20}}},
            {**good, "models": {"openai": {"endpoint": "http://api.example.test/v1/chat", "model": "m",
                                            "maxTokens": 10, "inputBound": 20, "allowExternal": True}}},
            {**good, "github": {"installationId": 1, "repoId": 2, "fullName": "a/b",
                                 "versionId": str(uuid4()), "webhookSecretEnv": "MISSING"}},
            {**good, "snapshots": [{"versionId": str(uuid4()), "snapshotId": str(uuid4()),
                                     "revision": "a" * 40, "workflowId": str(uuid4()),
                                     "userId": "not-uuid", "files": {"a.txt": "x"}, "tests": ["a.txt"]}]},
            {**good, "auth": {"maxLoginFailures": 0}},
            {**good, "quotas": {"runsPerDay": -1}},
        ]
        for index, value in enumerate(variants):
            path = self.write(folder, value)
            with self.subTest(index=index):
                with self.assertRaises(ConfigurationError):
                    load_config(path, {"MISSING": "value"})

        # Missing secret variables are reported by name, never with a value.
        config = {**good, "models": {"openai": {"endpoint": "https://api.example.test/v1/chat",
                                                 "model": "m", "maxTokens": 10, "inputBound": 20,
                                                 "allowExternal": True, "apiKeyEnv": "NEEDED_KEY"}}}
        path = self.write(folder, config)
        with self.assertRaises(ConfigurationError) as caught:
            load_config(path, {})
        self.assertIn("NEEDED_KEY", str(caught.exception))

    def test_public_requires_recovery_channel_and_safe_urls(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        config = {"profile": "public"}
        path = self.write(folder, config)
        with self.assertRaises(ConfigurationError):
            load_config(path, {})
        config = {"profile": "public", "auth": {"devResetTokens": True, "publicBaseUrl": "http://example.com"}}
        path = self.write(folder, config)
        with self.assertRaises(ConfigurationError):
            load_config(path, {})
        config = {"profile": "public", "auth": {"smtp": {
            "host": "smtp.example.test", "from": "n@example.test"}, "publicBaseUrl": "https://example.test"}}
        path = self.write(folder, config)
        loaded = load_config(path, {})
        self.assertEqual(loaded.profile, "public")
        self.assertIsNotNone(loaded.auth["smtp"])


if __name__ == "__main__":
    unittest.main()
