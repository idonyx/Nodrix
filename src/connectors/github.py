"""Read-only GitHub connector. Bind one instance to an authorized connection."""

import hmac
import json
import re
from dataclasses import dataclass
from http.client import HTTPSConnection
from typing import Protocol, TypedDict
from uuid import UUID


class Snapshot(TypedDict):
    repoId: int
    number: int
    baseSha: str
    headSha: str


class Delivery(Snapshot):
    deliveryId: str
    action: str


class RegisterDelivery(Protocol):
    def __call__(self, installation_id: int, delivery: Delivery) -> bool:
        """Atomically register and create run. False only on duplicate."""
        ...


def _sha(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{40}", value):
        raise ValueError("Invalid commit SHA")
    return value


def _positive(value: int) -> int:
    if type(value) is not int or value <= 0:
        raise ValueError("Invalid GitHub identifier")
    return value


@dataclass(frozen=True)
class GitHub:
    installation_id: int
    repo_id: int
    full_name: str

    def __post_init__(self):
        _positive(self.installation_id)
        _positive(self.repo_id)
        if not re.fullmatch(r"[A-Za-z0-9-]+/(?!\.{1,2}$)[A-Za-z0-9_.-]+", self.full_name):
            raise ValueError("Invalid repository name")

    def webhook(self, body: bytes, headers, secret: bytes, register: RegisterDelivery) -> int:
        """Pass original bytes and case-insensitive HTTP headers."""
        expected = "sha256=" + hmac.digest(secret, body, "sha256").hex()
        signature = headers.get("X-Hub-Signature-256", "")
        if not secret or not signature.isascii() or not hmac.compare_digest(expected, signature):
            return 401
        if headers.get("X-GitHub-Event") != "pull_request":
            return 200
        try:
            event = json.loads(body.decode("utf-8"))
            if event["action"] not in ("opened", "reopened", "synchronize"):
                return 200
            repo = event["repository"]
            if (_positive(event["installation"]["id"]) != self.installation_id
                    or _positive(repo["id"]) != self.repo_id
                    or repo["full_name"] != self.full_name):
                return 404
            pr = event["pull_request"]
            delivery = Delivery(
                deliveryId=str(UUID(headers.get("X-GitHub-Delivery", ""))),
                repoId=self.repo_id,
                number=_positive(event["number"]),
                baseSha=_sha(pr["base"]["sha"]),
                headSha=_sha(pr["head"]["sha"]),
                action=event["action"],
            )
        except (KeyError, TypeError, ValueError, RecursionError):
            return 422
        return 202 if register(self.installation_id, delivery) else 200

    def _get(self, path, token, media, max_bytes, timeout=15):
        if type(max_bytes) is not int or max_bytes <= 0:
            raise ValueError("Invalid diff limit")
        headers = {"Accept": media, "User-Agent": "Nodrix"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        connection = HTTPSConnection("api.github.com", timeout=timeout)
        try:
            connection.request("GET", f"/repos/{self.full_name}/{path}",
                               headers=headers)
            response = connection.getresponse()
            if response.status != 200:
                raise GitHubError(response.status)
            data = response.read(max_bytes + 1)
            if len(data) > max_bytes:
                raise OverflowError("GitHub response exceeds limit")
            if response.length:
                raise OSError("Incomplete GitHub response")
            return data.decode("utf-8")
        finally:
            connection.close()

    def pull(self, number: int, token: str) -> Snapshot:
        """Resolve a manual import or refresh metadata using the configured repository."""
        data = json.loads(self._get(f"pulls/{_positive(number)}", token,
                                    "application/vnd.github+json", 2 << 20))
        repo = data["base"]["repo"]
        if (_positive(repo["id"]) != self.repo_id or repo["full_name"] != self.full_name
                or _positive(data["number"]) != number):
            raise PermissionError("Pull request mismatch")
        return Snapshot(repoId=self.repo_id, number=number, baseSha=_sha(data["base"]["sha"]),
                        headSha=_sha(data["head"]["sha"]))

    def _compare(self, snapshot: Snapshot):
        if _positive(snapshot["repoId"]) != self.repo_id:
            raise PermissionError("Repository mismatch")
        _positive(snapshot["number"])
        return f'compare/{_sha(snapshot["baseSha"])}...{_sha(snapshot["headSha"])}'

    def diff(self, delivery: Snapshot, token: str, *, max_bytes: int) -> str:
        return self._get(self._compare(delivery), token, "application/vnd.github.diff", max_bytes)

    def review(self, snapshot: Snapshot, token: str, *, max_bytes: int = 256 << 10, timeout=15):
        """Keep whole file patches within the analysis budget."""
        from .review import analyze

        path = self._compare(snapshot)
        _positive(max_bytes)
        try:
            comparison = json.loads(self._get(path + "?per_page=1", token,
                                              "application/vnd.github+json", 16 << 20, timeout))
        except OverflowError:
            return analyze(snapshot, [], max_bytes, "response_limit")
        if _sha(comparison["base_commit"]["sha"]) != snapshot["baseSha"]:
            raise ValueError("Unexpected comparison base")
        return analyze(snapshot, comparison["files"], max_bytes)

    def report(self, review: dict, token: str):
        """Call at display time. Never silently replace the reviewed SHA."""
        self._compare(review)
        current = self.pull(review["number"], token)
        return {**review, "currentHeadSha": current["headSha"],
                "stale": review["headSha"] != current["headSha"]}


class GitHubError(OSError):
    def __init__(self, status):
        self.status = status
        super().__init__(f"GitHub HTTP {status}")
