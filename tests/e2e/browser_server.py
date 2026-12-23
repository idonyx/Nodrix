"""Run the web role's delayed-input fixture with fresh SQLite on every invocation."""
import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from platform_app.db import ROOT

sandbox = TemporaryDirectory()
previous = Path.cwd()
try:
    os.chdir(sandbox.name)
    shutil.copytree(ROOT / "web" / "dist", "dist")
    from web.test_server import app
finally:
    os.chdir(previous)
