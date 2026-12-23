"""Only Playwright uses this isolated copy of the coordinator's API."""
import time
from pathlib import Path
from platform_app import examples
from platform_app.api import create_app


def execute(request, ports):
    if request["type"] == "input" and request["inputs"].get("slow"):
        time.sleep(2)
    return examples.execute(request, ports)


app = create_app(path=Path("test-results/platform.sqlite3").resolve(),
                 executor=execute, web_dist=Path("dist").resolve())
