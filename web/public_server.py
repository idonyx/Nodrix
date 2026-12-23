"""Isolated public-profile browser test server.

Only Playwright launches this module.  Each invocation gets a fresh temporary
SQLite database, real password/session/CSRF handling and the built web bundle.
"""
from pathlib import Path
from tempfile import TemporaryDirectory

from platform_app.api import create_app

_folder = TemporaryDirectory(prefix="nodrix-public-browser-")
_base = Path(__file__).resolve().parent
app = create_app(
    Path(_folder.name) / "public.sqlite3",
    public=True,
    worker=True,
    web_dist=_base / "dist",
    auth={"devResetTokens": True, "cookieSecure": False, "allowRegistration": True},
    quotas={"runsPerDay": 500, "concurrentRuns": 4, "maxTokenBudget": 8000,
            "documentsBytes": 20 * 1024 * 1024, "retentionDays": 30},
)
