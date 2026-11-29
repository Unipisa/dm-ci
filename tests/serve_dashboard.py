"""Isolated browser-test server. All Docker operations use fixtures, never a daemon."""

import os
import sys
import tempfile
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app as updater
import dashboard


@asynccontextmanager
async def test_lifespan(app):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        projects = {}
        for name in ["website", "research-api", "student-portal"]:
            path = root / name
            path.mkdir()
            (path / "docker-compose.yml").write_text("services: {}\n")
            projects[f"example-{name}-key"] = str(path)
        updater.folders = projects
        os.environ.update(
            {
                "DM_CI_UI_USERNAME": "operator",
                "DM_CI_UI_PASSWORD": "browser-test-password",
                "DM_CI_SESSION_SECRET": "browser-tests-only-" * 3,
                "DM_CI_PUBLIC_URL": "http://127.0.0.1:8765",
                "DM_CI_COOKIE_SECURE": "false",
                "DM_CI_HISTORY_PATH": str(root / "history.sqlite3"),
            }
        )
        async with original_lifespan(app):
            history = app.state.history
            for index, project in enumerate(
                dashboard.configured_projects(projects).values()
            ):
                job_id = f"00000000-0000-4000-8000-00000000000{index}"
                history.add(job_id, project["id"], project["directory"], "api")
                history.transition(job_id, "running")
                history.transition(
                    job_id,
                    "failed" if index == 1 else "succeeded",
                    images=["nginx:stable"] if index != 1 else [],
                    error="docker compose --progress json pull failed (exit 1)"
                    if index == 1
                    else None,
                )
                instant = datetime.now(UTC) - timedelta(minutes=(index + 1) * 25)
                history.db.execute(
                    "UPDATE jobs SET queued_at=?, started_at=?, finished_at=? WHERE job_id=?",
                    (
                        instant.isoformat(),
                        (instant + timedelta(seconds=2)).isoformat(),
                        (instant + timedelta(seconds=14)).isoformat(),
                        job_id,
                    ),
                )
            history.db.commit()
            yield


def perform_update(job):
    time.sleep(0.3)
    return ["nginx:stable"]


def inspect_services(directory):
    return {
        "services": [
            {"name": "web", "image": "nginx:stable"},
            {"name": "cache", "image": "redis:7"},
        ],
        "services_error": None,
    }


original_lifespan = updater.app.router.lifespan_context
updater.app.router.lifespan_context = test_lifespan
updater.perform_update = perform_update
dashboard.inspect_services = inspect_services

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(updater.app, host="127.0.0.1", port=8765, access_log=False)
