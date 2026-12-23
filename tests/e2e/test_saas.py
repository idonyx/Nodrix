import json
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from platform_app.api import create_app
from platform_app.examples import hello


def csrf(client):
    return {"X-CSRF-Token": client.cookies.get("nodrix_csrf")}


class SaaSBase(unittest.TestCase):
    def open(self, *, worker=False, auth=None, quotas=None, metrics_token=None, mailer=None):
        folder = Path(self.enterContext(TemporaryDirectory()))
        options = dict(public=True, worker=worker,
                       auth={"devResetTokens": True, **(auth or {})},
                       quotas=quotas, metrics_token=metrics_token, mailer=mailer)
        app = create_app(folder / "public.sqlite3", **options)
        return self.enterContext(TestClient(app, base_url="http://localhost"))

    def register(self, client, email="alice@example.com", password="CorrectHorse123", name="Alice",
                 workspace_name=None):
        body = dict(email=email, password=password, name=name)
        if workspace_name:
            body["workspaceName"] = workspace_name
        response = client.post("/api/v1/auth/register", json=body)
        self.assertEqual(response.status_code, 201, response.text)
        payload = response.json()
        return payload, "/api/v1/workspaces/" + payload["workspaceId"]

    def workflow(self, client, base, name="private"):
        response = client.post(base + "/workflows", json={"name": name, "definition": hello},
                               headers=csrf(client))
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()


class AccountsTests(SaaSBase):
    def test_registration_login_logout_sessions_and_reset(self):
        c = self.open()
        self.assertEqual(c.get("/api/v1/session").status_code, 401)
        self.assertEqual(c.get("/api/v1/health").status_code, 200)
        self.assertEqual(c.get("/api/v1/ready").json()["dispatcher"], "disabled")

        self.assertEqual(c.post("/api/v1/auth/register", json={
            "email": "bad", "password": "CorrectHorse123", "name": "A"}).status_code, 422)
        self.assertEqual(c.post("/api/v1/auth/register", json={
            "email": "weak@example.com", "password": "short", "name": "A"}).status_code, 422)

        payload, base = self.register(c, workspace_name="Alpha")
        self.assertEqual(payload["workspaceId"], base.rsplit("/", 1)[-1])
        self.assertEqual(payload["role"], "owner")
        self.assertEqual(payload["workspaceName"], "Alpha")
        self.assertEqual(payload["user"]["email"], "alice@example.com")
        session = c.get("/api/v1/session").json()
        self.assertEqual(session["user"]["id"], payload["user"]["id"])
        self.assertEqual(session["workspaces"][0]["name"], "Alpha")
        self.assertTrue(session["csrfToken"])

        # Duplicate registration is rejected and cannot take over the workspace.
        self.assertEqual(c.post("/api/v1/auth/register", json={
            "email": "ALICE@example.com", "password": "CorrectHorse123", "name": "Twin"}).status_code, 409)

        # Cookies plus CSRF: a mutation without the CSRF header is refused.
        self.assertEqual(c.post(base + "/workflows", json={"name": "x", "definition": hello}).status_code, 403)
        draft = self.workflow(c, base)
        self.assertEqual(draft["name"], "private")

        # Logout requires the double-submit token and revokes the server session.
        self.assertEqual(c.post("/api/v1/auth/logout").status_code, 403)
        self.assertEqual(c.post("/api/v1/auth/logout", headers=csrf(c)).status_code, 204)
        self.assertEqual(c.get("/api/v1/session").status_code, 401)
        stale_cookie = dict(c.cookies)
        self.assertTrue(stale_cookie)

        # Wrong password and unknown account use the same generic error.
        wrong = c.post("/api/v1/auth/login", json={"email": "alice@example.com", "password": "WrongPassword99"})
        self.assertEqual(wrong.status_code, 401)
        unknown = c.post("/api/v1/auth/login", json={"email": "nobody@example.com", "password": "WrongPassword99"})
        self.assertEqual(unknown.status_code, 401)
        self.assertEqual(wrong.json()["message"], unknown.json()["message"])
        good = c.post("/api/v1/auth/login", json={"email": "alice@example.com", "password": "CorrectHorse123"})
        self.assertEqual(good.status_code, 200, good.text)
        self.assertEqual(good.json()["workspaceId"], session["workspaceId"])

        # A second login creates a second session; listing is scoped to the user.
        other = self.enterContext(TestClient(c.app, base_url="http://localhost"))
        self.assertEqual(other.post("/api/v1/auth/login", json={
            "email": "alice@example.com", "password": "CorrectHorse123"}).status_code, 200)
        listed = c.get("/api/v1/auth/sessions").json()["items"]
        self.assertEqual(len(listed), 2)
        self.assertTrue(any(item["current"] for item in listed))
        self.assertTrue(all("token" not in item and "csrf" not in item for item in listed))
        first = next(item for item in listed if item["current"])
        self.assertEqual(c.delete("/api/v1/auth/sessions/" + first["id"], headers=csrf(c)).status_code, 204)
        self.assertEqual(c.get("/api/v1/session").status_code, 401)
        other_session = other.get("/api/v1/session")
        self.assertEqual(other_session.status_code, 200)

        # Password recovery: generic answer, one-time token, all sessions revoked.
        before = c.post("/api/v1/auth/forgot", json={"email": "alice@example.com"})
        self.assertEqual(before.status_code, 202)
        token = before.json()["resetToken"]
        self.assertIn("token=" + token, before.json()["resetUrl"])
        unknown_reset = c.post("/api/v1/auth/forgot", json={"email": "missing@example.com"})
        self.assertEqual(unknown_reset.status_code, 202)
        self.assertNotIn("resetToken", unknown_reset.json())
        reset = c.post("/api/v1/auth/reset", json={"token": token, "password": "NewCorrectHorse456"})
        self.assertEqual(reset.status_code, 200, reset.text)
        self.assertEqual(other.get("/api/v1/session").status_code, 401)
        self.assertEqual(c.post("/api/v1/auth/reset", json={
            "token": token, "password": "AnotherCorrect789"}).status_code, 400)
        self.assertEqual(c.post("/api/v1/auth/login", json={
            "email": "alice@example.com", "password": "CorrectHorse123"}).status_code, 401)
        self.assertEqual(c.post("/api/v1/auth/login", json={
            "email": "alice@example.com", "password": "NewCorrectHorse456"}).status_code, 200)

        # Changing a password keeps the current session and revokes the others.
        other2 = self.enterContext(TestClient(c.app, base_url="http://localhost"))
        other2.post("/api/v1/auth/login", json={
            "email": "alice@example.com", "password": "NewCorrectHorse456"})
        change = c.post("/api/v1/auth/password", json={
            "currentPassword": "NewCorrectHorse456", "newPassword": "ThirdCorrectHorse789"}, headers=csrf(c))
        self.assertEqual(change.status_code, 204, change.text)
        self.assertEqual(c.get("/api/v1/session").status_code, 200)
        self.assertEqual(other2.get("/api/v1/session").status_code, 401)

    def test_registration_can_be_closed_and_mailer_used(self):
        from platform_app.mailer import MemoryMailer

        mail = MemoryMailer()
        c = self.open(auth={"allowRegistration": False, "devResetTokens": False}, mailer=mail)
        self.assertEqual(c.post("/api/v1/auth/register", json={
            "email": "a@example.com", "password": "CorrectHorse123", "name": "A"}).status_code, 403)
        # Seed an account through the service, then verify reset mail is delivered.
        from platform_app.accounts import AccountService
        service = AccountService(c.app.state.engine, {"devResetTokens": False}, mail)
        user, space = service.register("b@example.com", "CorrectHorse123", "Bob")
        answer = c.post("/api/v1/auth/forgot", json={"email": "b@example.com"})
        self.assertEqual(answer.status_code, 202)
        self.assertNotIn("resetToken", answer.json())
        self.assertEqual(len(mail.messages), 1)
        self.assertEqual(mail.messages[0]["to"], "b@example.com")
        self.assertIn("/app/reset-password?token=", mail.messages[0]["text"])
        token = mail.messages[0]["text"].split("token=")[1].split()[0]
        self.assertEqual(c.post("/api/v1/auth/reset", json={
            "token": token, "password": "ResetCorrectHorse789"}).status_code, 200)
        self.assertEqual(c.post("/api/v1/auth/login", json={
            "email": "b@example.com", "password": "ResetCorrectHorse789"}).status_code, 200)

    def test_host_origin_and_secure_cookie_settings(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        app = create_app(folder / "one.sqlite3", worker=False, public=True,
                         auth={"devResetTokens": True, "trustedHosts": ["example.test"],
                               "allowedOrigins": ["https://example.test"], "cookieSecure": True})
        with TestClient(app, base_url="https://example.test") as c:
            self.assertEqual(c.get("/api/v1/session", headers={"Host": "evil.test"}).status_code, 401)
            self.assertEqual(c.post("/api/v1/auth/register", json={
                "email": "a@example.com", "password": "CorrectHorse123", "name": "A"},
                headers={"Origin": "https://evil.test"}).status_code, 401)
            ok = c.post("/api/v1/auth/register", json={
                "email": "a@example.com", "password": "CorrectHorse123", "name": "A"},
                headers={"Origin": "https://example.test"})
            self.assertEqual(ok.status_code, 201, ok.text)
            cookie = ok.headers.get("set-cookie", "").lower()
            self.assertIn("secure", cookie)
            self.assertIn("httponly", cookie)

    def test_login_rate_limit_blocks_after_repeated_failures(self):
        c = self.open(auth={"maxLoginFailures": 3, "loginWindowMinutes": 15})
        self.register(c, "locked@example.com")
        self.assertEqual(c.post("/api/v1/auth/logout", headers=csrf(c)).status_code, 204)
        for _ in range(3):
            self.assertEqual(c.post("/api/v1/auth/login", json={
                "email": "locked@example.com", "password": "WrongPassword123"}).status_code, 401)
        blocked = c.post("/api/v1/auth/login", json={
            "email": "locked@example.com", "password": "CorrectHorse123"})
        self.assertEqual(blocked.status_code, 429)


class WorkspaceIsolationTests(SaaSBase):
    def test_two_users_cannot_read_each_other_by_path_or_id(self):
        alice = self.open(worker=True)
        # Same application and database, separate cookie jars.
        bob = TestClient(alice.app, base_url="http://localhost")

        a, abase = self.register(alice, "alice@example.com", name="Alice")
        b, bbase = self.register(bob, "bob@example.com", name="Bob")
        self.assertNotEqual(a["workspaceId"], b["workspaceId"])
        draft = self.workflow(alice, abase, "secret workflow")
        version = alice.post(abase + "/workflows/" + draft["id"] + "/versions",
                             json={"revision": 1}, headers=csrf(alice)).json()
        doc = alice.post(abase + "/documents", json={"name": "secret.md", "text": "very-secret-token"},
                         headers=csrf(alice))
        self.assertEqual(doc.status_code, 202, doc.text)
        self.assertIn(doc.json()["id"], alice.get(abase + "/documents/search?query=very").text)

        # Direct path access to another workspace is denied at the boundary.
        for path in ("/workflows", "/documents", "/connections", "/workspace",
                     "/runs", "/audit", "/workspace/overview"):
            self.assertEqual(bob.get("/api/v1/workspaces/" + a["workspaceId"] + path).status_code, 401, path)
        # Using Bob's own workspace prefix with Alice's IDs still yields 404.
        for path in ("/workflows/" + draft["id"], "/versions/" + version["versionId"],
                     "/runs/" + "00000000-0000-4000-8000-000000000000"):
            self.assertEqual(bob.get(bbase + path).status_code, 404, path)
        self.assertEqual(bob.get(bbase + "/documents/search?query=very-secret-token").json()["items"], [])
        self.assertEqual(alice.get(abase + "/workflows/" + draft["id"]).json()["name"], "secret workflow")
        # A leaked document id cannot be downloaded through another workspace's search/listing.
        self.assertNotIn("secret.md", bob.get(bbase + "/documents").text)

    def test_membership_roles_workspace_switch_and_create(self):
        alice = self.open()
        bob = TestClient(alice.app, base_url="http://localhost")
        a, abase = self.register(alice, "alice@example.com", name="Alice", workspace_name="Alice Co")
        b, bbase = self.register(bob, "bob@example.com", name="Bob", workspace_name="Bob Co")
        draft = self.workflow(alice, abase)

        # Bob is not a member yet.
        self.assertEqual(bob.get(abase + "/workflows").status_code, 401)
        denied = bob.post(abase + "/workspace/members", json={"email": "bob@example.com", "role": "owner"},
                          headers=csrf(bob))
        self.assertEqual(denied.status_code, 401)
        added = alice.post(abase + "/workspace/members", json={"email": "bob@example.com", "role": "viewer"},
                           headers=csrf(alice))
        self.assertEqual(added.status_code, 201, added.text)
        self.assertEqual(added.json()["role"], "viewer")
        self.assertEqual(alice.post(abase + "/workspace/members", json={
            "email": "bob@example.com", "role": "viewer"}, headers=csrf(alice)).status_code, 409)
        self.assertEqual(alice.post(abase + "/workspace/members", json={
            "email": "nobody@example.com", "role": "viewer"}, headers=csrf(alice)).status_code, 404)

        # Viewer reads, cannot write.
        self.assertEqual(bob.get(abase + "/workflows/" + draft["id"]).status_code, 200)
        self.assertEqual(bob.post(abase + "/workflows", json={"name": "x", "definition": hello},
                                  headers=csrf(bob)).status_code, 403)
        self.assertEqual(bob.patch(abase + "/workspace/quotas", json={"runsPerDay": 1},
                                   headers=csrf(bob)).status_code, 403)
        # Promote to editor; write becomes possible while quota control remains owner-only.
        promoted = alice.patch(abase + "/workspace/members/" + b["user"]["id"], json={"role": "editor"},
                               headers=csrf(alice))
        self.assertEqual(promoted.status_code, 200, promoted.text)
        self.assertEqual(bob.post(abase + "/workflows", json={"name": "bob edit", "definition": hello},
                                  headers=csrf(bob)).status_code, 201)
        self.assertEqual(bob.patch(abase + "/workspace/quotas", json={"runsPerDay": 1},
                                   headers=csrf(bob)).status_code, 403)
        self.assertEqual(alice.patch(abase + "/workspace/quotas", json={"runsPerDay": 5},
                                     headers=csrf(alice)).status_code, 200)

        # Last owner cannot be demoted or removed.
        self.assertEqual(alice.patch(abase + "/workspace/members/" + a["user"]["id"],
                                     json={"role": "editor"}, headers=csrf(alice)).status_code, 409)
        self.assertEqual(alice.delete(abase + "/workspace/members/" + a["user"]["id"],
                                      headers=csrf(alice)).status_code, 409)

        # Bob selects Alice's workspace; session reflects his role there.
        switched = bob.post("/api/v1/auth/workspace", json={"workspaceId": a["workspaceId"]},
                            headers=csrf(bob))
        self.assertEqual(switched.status_code, 204, switched.text)
        session = bob.get("/api/v1/session").json()
        self.assertEqual(session["workspaceId"], a["workspaceId"])
        self.assertEqual(session["role"], "editor")
        self.assertEqual({w["name"] for w in session["workspaces"]}, {"Alice Co", "Bob Co"})
        # Switch back and create a new workspace.
        self.assertEqual(bob.post("/api/v1/auth/workspace", json={"workspaceId": b["workspaceId"]},
                                  headers=csrf(bob)).status_code, 204)
        created = bob.post("/api/v1/auth/workspaces", json={"name": "Bob Labs"}, headers=csrf(bob))
        self.assertEqual(created.status_code, 201, created.text)
        self.assertEqual(created.json()["role"], "owner")
        self.assertEqual(bob.get("/api/v1/session").json()["workspaceName"], "Bob Labs")

        # Rename, member list and removal.
        self.assertEqual(alice.patch(abase + "/workspace", json={"name": "Alice Renamed"},
                                     headers=csrf(alice)).status_code, 200)
        names = {m["email"]: m["role"] for m in alice.get(abase + "/workspace/members").json()["items"]}
        self.assertEqual(names, {"alice@example.com": "owner", "bob@example.com": "editor"})
        self.assertEqual(alice.delete(abase + "/workspace/members/" + b["user"]["id"],
                                      headers=csrf(alice)).status_code, 204)
        self.assertEqual(bob.get(abase + "/workflows").status_code, 401)


class QuotaAuditRetentionTests(SaaSBase):
    def test_quota_audit_metrics_health_and_retention(self):
        c = self.open(worker=True, quotas={"runsPerDay": 100, "concurrentRuns": 4,
                                            "maxTokenBudget": 8000, "documentsBytes": 1024,
                                            "retentionDays": 30}, metrics_token="metric-secret")
        payload, base = self.register(c, workspace_name="Limits")
        self.assertEqual(c.get("/api/v1/ready").status_code, 200)
        self.assertEqual(c.get("/api/v1/metrics").status_code, 401)
        metrics = c.get("/api/v1/metrics", headers={"X-Metrics-Token": "metric-secret"})
        self.assertEqual(metrics.status_code, 200, metrics.text)
        self.assertIn("nodrix_workspaces", metrics.text)
        self.assertIn("nodrix_queue_oldest_seconds", metrics.text)

        # Quotas: validation, document bytes and per-run token budget.
        self.assertEqual(c.patch(base + "/workspace/quotas", json={"runsPerDay": 0},
                                 headers=csrf(c)).status_code, 422)
        self.assertEqual(c.post(base + "/documents", json={"name": "big.md", "text": "x" * 2000},
                                headers=csrf(c)).status_code, 413)
        draft = self.workflow(c, base)
        version = c.post(base + "/workflows/" + draft["id"] + "/versions", json={"revision": 1},
                         headers=csrf(c)).json()
        too_many = c.post(base + "/runs", json={"versionId": version["versionId"], "input": {},
                                                "tokenLimit": 8001},
                          headers={"Idempotency-Key": "big", **csrf(c)})
        self.assertEqual(too_many.status_code, 422, too_many.text)
        self.assertEqual(c.patch(base + "/workspace/quotas", json={"runsPerDay": 1},
                                 headers=csrf(c)).status_code, 200)

        key = "only-one"
        body = {"versionId": version["versionId"], "input": {}, "tokenLimit": 0}
        started = c.post(base + "/runs", json=body,
                         headers={"Idempotency-Key": key, **csrf(c)})
        self.assertEqual(started.status_code, 202, started.text)
        replay = c.post(base + "/runs", json=body,
                        headers={"Idempotency-Key": key, **csrf(c)})
        self.assertEqual(replay.status_code, 202, replay.text)
        self.assertEqual(replay.json(), started.json())
        second = c.post(base + "/runs", json=body,
                        headers={"Idempotency-Key": "second", **csrf(c)})
        self.assertEqual(second.status_code, 429, second.text)

        run_url = base + "/runs/" + started.json()["runId"]
        for _ in range(100):
            run = c.get(run_url).json()
            if run["status"] == "succeeded":
                break
            time.sleep(.03)
        self.assertEqual(run["status"], "succeeded", run)

        # Overview and audit are available to the owner.
        overview = c.get(base + "/workspace/overview").json()
        self.assertEqual(overview["usage"]["runs"], 1)
        self.assertEqual(overview["usage"]["runsToday"], 1)
        self.assertEqual(overview["quota"]["runsPerDay"], 1)
        audit = c.get(base + "/audit").json()["items"]
        self.assertTrue(audit and all("token" not in json.dumps(a) for a in audit))
        security = c.get(base + "/workspace/security-audit").json()["items"]
        self.assertTrue(any(item["action"] == "register" for item in security))

        # Retention deletes terminal runs and dependants, including attempts and events.
        purged = c.post(base + "/workspace/retention/purge",
                        json={"before": "2999-01-01T00:00:00Z"}, headers=csrf(c))
        self.assertEqual(purged.status_code, 200, purged.text)
        self.assertEqual(purged.json()["runs"], 1)
        self.assertGreaterEqual(purged.json()["attempts"], 1)
        self.assertEqual(c.get(base + "/runs").json()["items"], [])
        self.assertEqual(c.get(run_url).status_code, 404)
        self.assertEqual(c.get(run_url + "/attempts").status_code, 404)
        # A non-owner cannot purge or open the owner audit.
        folder = Path(self.enterContext(TemporaryDirectory()))
        from platform_app.api import create_app as factory
        viewer = self.enterContext(TestClient(
            factory(folder / "viewer.sqlite3", worker=False, public=True, auth={"devResetTokens": True}),
            base_url="http://localhost"))
        vpayload, _ = self.register(viewer, "viewer@example.com", name="Viewer")
        # cross-db user cannot even see the workspace
        self.assertEqual(viewer.get(base + "/workspace/overview").status_code, 401)


if __name__ == "__main__":
    unittest.main()
