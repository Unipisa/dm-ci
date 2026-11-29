"""Dashboard API; project IDs resolve only to configured Compose directories."""

import asyncio
import hashlib
import json
import shlex
import subprocess
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

from auth import COOKIE, SESSION_SECONDS


def configured_projects(folders):
    projects = {}
    for key, directory in folders.items():
        directory = directory.strip()
        path_error = None
        try:
            path = (
                str((Path(__file__).parent / directory).resolve()) if directory else ""
            )
            valid = bool(path and (Path(path) / "docker-compose.yml").is_file())
        except (OSError, RuntimeError):
            path = str(Path(__file__).parent / directory)
            valid = False
            path_error = "The configured project directory cannot be resolved."
        project_id = hashlib.sha256(path.encode()).hexdigest()[:24]
        if project_id not in projects:
            projects[project_id] = {
                "id": project_id,
                "name": Path(path).name if path else "Unconfigured project",
                "directory": path,
                "configured": valid,
                "configuration_error": None
                if valid
                else path_error
                or "A regular docker-compose.yml is required in the configured directory.",
                "keys": [],
            }
        projects[project_id]["keys"].append(key)
    return projects


def inspect_services(directory):
    """Resolve Compose's service/image model, returning none of its environment or secrets."""
    try:
        result = subprocess.run(
            ["docker", "compose", "config", "--format", "json"],
            cwd=directory,
            capture_output=True,
            text=True,
            timeout=15,
        )
        if result.returncode != 0:
            return {
                "services": [],
                "services_error": "Unable to read Compose services. Check the project configuration on the host.",
            }
        model = json.loads(result.stdout)
        return {
            "services": [
                {"name": name, "image": value.get("image") or "(built locally)"}
                for name, value in model.get("services", {}).items()
            ],
            "services_error": None,
        }
    except (OSError, ValueError, subprocess.SubprocessError, AttributeError, TypeError):
        return {
            "services": [],
            "services_error": "Compose service information is unavailable. Check Docker and project configuration on the host.",
        }


class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=256)
    password: str = Field(min_length=1, max_length=4096)


def register_dashboard(app: FastAPI, get_folders, enqueue):
    def project(project_id):
        value = configured_projects(get_folders()).get(project_id)
        if value is None:
            raise HTTPException(404, "Project not found")
        return value

    def public_project(value):
        return {key: item for key, item in value.items() if key != "keys"} | {
            "key_count": len(value["keys"]),
            **app.state.history.project_summary(value["id"]),
        }

    @app.post("/api/login")
    async def login(request: Request, body: LoginInput, response: Response):
        token, session = app.state.auth.login(request, body.username, body.password)
        response.set_cookie(
            COOKIE,
            token,
            max_age=SESSION_SECONDS,
            httponly=True,
            secure=app.state.auth.settings.secure_cookie,
            samesite="strict",
            path="/",
        )
        return session

    @app.get("/api/session")
    async def session(request: Request):
        return app.state.auth.require(request)

    @app.post("/api/logout", status_code=204)
    async def logout(request: Request):
        app.state.auth.require(request, mutation=True)
        app.state.auth.revoke(request)
        response = Response(status_code=204)
        response.delete_cookie(
            COOKIE,
            path="/",
            secure=app.state.auth.settings.secure_cookie,
            httponly=True,
            samesite="strict",
        )
        return response

    @app.get("/api/projects")
    async def projects(request: Request):
        app.state.auth.require(request)
        values = [
            public_project(value)
            for value in configured_projects(get_folders()).values()
        ]
        return {
            "items": values,
            "overview": {"projects": len(values), **app.state.history.overview()},
            "accepting_updates": app.state.accepting_updates,
        }

    @app.get("/api/projects/{project_id}")
    async def project_detail(project_id: str, request: Request):
        app.state.auth.require(request)
        value = project(project_id)
        cache = app.state.service_cache
        async with app.state.inspection_lock:
            cached = cache.get(project_id)
            if cached is None or time.monotonic() - cached[0] > 60:
                details = (
                    await asyncio.to_thread(inspect_services, value["directory"])
                    if value["configured"]
                    else {
                        "services": [],
                        "services_error": value["configuration_error"],
                    }
                )
                # The cache is bounded by the startup configuration's project count.
                cache[project_id] = (time.monotonic(), details)
            else:
                details = cached[1]
        return public_project(value) | details

    @app.post("/api/projects/{project_id}/credentials")
    async def credentials(project_id: str, request: Request):
        app.state.auth.require(request, mutation=True)
        value = project(project_id)
        base = app.state.auth.settings.public_url or str(request.base_url).rstrip("/")
        return {
            "items": [
                {
                    "api_key": key,
                    "curl": "curl --fail-with-body -X POST "
                    + shlex.quote(base + "/update")
                    + " -H "
                    + shlex.quote("X-API-Key: " + key),
                }
                for key in value["keys"]
            ]
        }

    @app.post("/api/projects/{project_id}/updates", status_code=202)
    async def trigger_update(project_id: str, request: Request):
        app.state.auth.require(request, mutation=True)
        value = project(project_id)
        return enqueue(request, value["keys"][0], source="dashboard")

    @app.get("/api/jobs")
    async def jobs(
        request: Request,
        project_id: str | None = None,
        status: str | None = Query(
            None, pattern="^(queued|running|succeeded|failed|discarded|interrupted)$"
        ),
        limit: int = Query(50, ge=1, le=100),
        offset: int = Query(0, ge=0),
    ):
        app.state.auth.require(request)
        return app.state.history.list(project_id, status, limit, offset)

    @app.get("/api/jobs/{job_id}")
    async def job(job_id: str, request: Request):
        app.state.auth.require(request)
        value = app.state.history.get(job_id)
        if value is None:
            raise HTTPException(404, "Update not found")
        return value
