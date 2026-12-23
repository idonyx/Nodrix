"""V1 node adapters. Platform ports are bound to an authorized execution."""
from datetime import UTC, datetime
from http.client import HTTPException
from time import monotonic

from .github import GitHubError
from .world import demo_agent, play

CONFIG_SCHEMAS = {
    "pr_diff": {"type": "object", "additionalProperties": False},
    "world_action": {
        "type": "object", "additionalProperties": False, "required": ["seed"],
        "properties": {
            "seed": {"type": "integer", "minimum": 0, "maximum": 4294967295},
            "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 100},
        },
    },
}


def error(code, message, retryable=False):
    return {"error": dict(code=code, message=message, retryable=retryable)}


def execute(request, ports):
    try:
        kind, config, inputs = request["type"], request["config"], request["inputs"]
        if not isinstance(inputs, dict) or not isinstance(config, dict):
            raise ValueError
        if ("workspaceId" in request or any(isinstance(v, dict) and "workspaceId" in v
                                            for v in inputs.values())
                or not getattr(ports, "workspace_id", None)
                or not getattr(ports, "authorize", lambda *_: False)(
                    request["runId"], request["executionId"])):
            raise PermissionError
        remaining = (datetime.fromisoformat(request["deadline"]) - datetime.now(UTC)).total_seconds()
        if remaining <= 0:
            raise TimeoutError
        deadline = monotonic() + remaining
        if kind == "world_action" and not config.keys() - {"seed", "limit"}:
            output = play(config["seed"], config.get("limit", 100),
                          getattr(ports, "decide", demo_agent), deadline)
        elif kind == "pr_diff" and not config:
            # Only the platform may select the pinned PR, never parent data.
            resolve = getattr(ports, "resolve_pr", None)
            if not resolve:
                return error("UNAVAILABLE", "Подключите GitHub к запуску.")
            github, snapshot, token = resolve(request["runId"], request["executionId"])
            if monotonic() >= deadline:
                raise TimeoutError
            output = github.review(snapshot, token, timeout=min(15, deadline - monotonic()))
            if monotonic() >= deadline:
                raise TimeoutError
        else:
            raise ValueError
        return {"output": output, "artifacts": []}
    except PermissionError:
        return error("ACCESS_DENIED", "Нет доступа к запуску или репозиторию.")
    except TimeoutError:
        return error("TIMEOUT", "Срок исполнения истёк.", True)
    except GitHubError as exc:
        return error("GITHUB_HTTP", f"GitHub HTTP {exc.status}", exc.status == 429 or exc.status >= 500)
    except (OSError, HTTPException):
        return error("UNAVAILABLE", "Соединение прервано.", True)
    except (KeyError, ValueError, TypeError, RecursionError):
        return error("INVALID_INPUT", "Проверьте конфигурацию и входные данные.")
