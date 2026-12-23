"""Local demo only. Never fetch GitHub data or run tests here."""

import json
from pathlib import Path


_FIXTURES = Path(__file__).resolve().parents[2] / "contracts/fixtures/demo-pr"


def demo_pr_input(*, passed: bool) -> dict:
    """Return a fresh V1 run input for a simulated test outcome."""
    if type(passed) is not bool:
        raise TypeError("Demo outcome must be a boolean")
    name = "input-true.json" if passed else "input.json"
    return json.loads((_FIXTURES / name).read_bytes())
