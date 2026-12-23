"""Read-only GitHub connector. Bind one instance to an authorized connection."""

import hmac
import json
import re
from dataclasses import dataclass
from http.client import HTTPSConnection
from typing import Protocol, TypedDict
from uuid import UUID


class Delivery(TypedDict):
    deliveryId: str
    repoId: int
    number: int
    baseSha: str
    headSha: str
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

    def diff(self, delivery: Delivery, token: str, *, max_bytes: int) -> str:
        """Fetch using the trusted repository mapping, never a payload URL."""
        if _positive(delivery["repoId"]) != self.repo_id:
            raise PermissionError("Repository mismatch")
        if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", self.full_name):
            raise ValueError("Invalid repository name")
        base, head = _sha(delivery["baseSha"]), _sha(delivery["headSha"])
        if type(max_bytes) is not int or max_bytes <= 0:
            raise ValueError("Invalid diff limit")
        connection = HTTPSConnection("api.github.com", timeout=15)
        try:
            connection.request("GET", f"/repos/{self.full_name}/compare/{base}...{head}",
                               headers={"Accept": "application/vnd.github.diff",
                                        "Authorization": f"Bearer {token}",
                                        "User-Agent": "workflow-connectors"})
            response = connection.getresponse()
            if response.status != 200:
                raise OSError(f"GitHub compare HTTP {response.status}")
            data = response.read(max_bytes + 1)
            if len(data) > max_bytes:
                raise OverflowError("Diff exceeds limit")
            if response.length:
                raise OSError("Incomplete GitHub diff")
            return data.decode("utf-8")
        finally:
            connection.close()
