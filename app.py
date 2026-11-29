import asyncio
import configparser
import hashlib
import json
import logging
import os
import sqlite3
import subprocess
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from auth import Auth, Settings
from dashboard import register_dashboard
from history import History

CONFIG_PATH = Path(__file__).parent / "config.ini"
QUEUE_CAPACITY = 100
COMMAND_TIMEOUT = 600

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

config = configparser.ConfigParser()
config.read(CONFIG_PATH)

if "folders" not in config:
    raise RuntimeError(
        "config.ini must contain a [folders] section with API keys and project directories"
    )

folders = dict(config["folders"])


@dataclass(frozen=True)
class UpdateJob:
    job_id: str
    project_path: Path


def extract_pulled_images(output: str) -> list[str]:
    """Return image references with a completed pull event, not necessarily changed images."""
    images = []
    seen = set()
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        resource = event.get("id")
        if (
            not isinstance(resource, str)
            or not resource.startswith("Image ")
            or event.get("status") != "Done"
            or event.get("text") != "Pulled"
        ):
            continue
        image = resource.removeprefix("Image ").strip()
        if image and image not in seen:
            seen.add(image)
            images.append(image)
    return images


def check_compose_file(project_path: Path) -> None:
    if not (project_path / "docker-compose.yml").is_file():
        raise FileNotFoundError(
            f"docker-compose.yml not found in configured directory: {project_path}"
        )


def run_compose(job: UpdateJob, *args: str) -> subprocess.CompletedProcess:
    step = " ".join(args)
    logger.info("Job %s: docker compose %s", job.job_id, step)
    try:
        result = subprocess.run(
            ["docker", "compose", *args],
            capture_output=True,
            text=True,
            cwd=job.project_path,
            timeout=COMMAND_TIMEOUT,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"docker compose {step} timed out") from exc

    if result.returncode != 0:
        raise RuntimeError(
            f"docker compose {step} failed (exit {result.returncode})\n"
            f"stdout: {result.stdout}\nstderr: {result.stderr}"
        )
    return result


def perform_update(job: UpdateJob) -> list[str]:
    # The file could have been removed while this job was waiting.
    check_compose_file(job.project_path)

    pull_result = run_compose(job, "--progress", "json", "pull")
    pulled_images = extract_pulled_images(
        pull_result.stdout + "\n" + pull_result.stderr
    )
    if pulled_images:
        logger.info(
            "Job %s completed pull operations for images: %s",
            job.job_id,
            ", ".join(pulled_images),
        )
    else:
        logger.info("Job %s: no completed image pull events detected", job.job_id)

    try:
        run_compose(job, "up", "-d")
    except Exception as exc:
        exc.pulled_images = pulled_images
        raise
    return pulled_images


def record_transition(history: History, job_id: str, status: str, **details) -> None:
    try:
        history.transition(job_id, status, **details)
    except sqlite3.Error:
        # A metadata write failure must not stop the deployment worker or shutdown.
        logger.exception("Unable to record %s state for job %s", status, job_id)


async def update_worker(
    queue: asyncio.Queue[UpdateJob | None], history: History
) -> None:
    while True:
        job = await queue.get()
        try:
            if job is None:
                return

            logger.info("Job %s started project=%s", job.job_id, job.project_path)
            record_transition(history, job.job_id, "running")
            images = await asyncio.to_thread(perform_update, job)
            record_transition(history, job.job_id, "succeeded", images=images)
            logger.info("Job %s completed project=%s", job.job_id, job.project_path)
        except Exception as exc:
            # Never persist raw Docker output: it can contain credentials or environment values.
            summary = "Update failed; inspect the updater logs."
            if isinstance(exc, FileNotFoundError):
                summary = "The configured docker-compose.yml is missing."
            elif isinstance(exc, RuntimeError) and str(exc).startswith(
                "docker compose "
            ):
                summary = str(exc).splitlines()[0]
            record_transition(
                history,
                job.job_id,
                "failed",
                images=getattr(exc, "pulled_images", []),
                error=summary,
            )
            logger.exception(
                "Update job %s failed project=%s", job.job_id, job.project_path
            )
        finally:
            queue.task_done()


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = Settings.from_env()
    app.state.auth = Auth(settings)
    if not settings.enabled:
        logger.warning(
            "Dashboard disabled: set UI credentials and DM_CI_SESSION_SECRET (at least 32 characters)"
        )
    history = History(
        Path(
            os.getenv(
                "DM_CI_HISTORY_PATH",
                str(Path(__file__).parent / "data" / "history.sqlite3"),
            )
        )
    )
    app.state.history = history
    app.state.service_cache = {}
    app.state.inspection_lock = asyncio.Lock()
    queue: asyncio.Queue[UpdateJob | None] = asyncio.Queue(maxsize=QUEUE_CAPACITY)
    app.state.update_queue = queue
    app.state.accepting_updates = True
    worker = asyncio.create_task(update_worker(queue, history), name="update-worker")
    try:
        yield
    finally:
        app.state.accepting_updates = False
        # Pending jobs are intentionally not persisted or drained on shutdown.
        # Do not cancel the active to_thread call: it cannot stop its subprocess.
        while not queue.empty():
            job = queue.get_nowait()
            queue.task_done()
            if job is not None:
                record_transition(
                    history,
                    job.job_id,
                    "discarded",
                    error="Discarded during graceful shutdown; this job was not replayed.",
                )
                logger.info("Job %s discarded during shutdown", job.job_id)
        queue.put_nowait(None)
        try:
            await worker
        finally:
            history.close()


app = FastAPI(title="Custom Script Updater", lifespan=lifespan)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/") or request.url.path in ("/", "/update"):
        response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    if request.url.path in ("/",) or request.url.path.startswith(("/api/", "/assets/")):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
            "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    # FastAPI's default validation body echoes input, including passwords and API keys.
    return JSONResponse(
        status_code=422,
        content={
            "detail": [
                {"loc": error["loc"], "msg": error["msg"], "type": error["type"]}
                for error in exc.errors()
            ]
        },
    )


def enqueue_update(request: Request, api_key: str, source: str = "api"):
    if api_key not in folders:
        raise HTTPException(status_code=401, detail="Invalid API key")

    project_dir = folders[api_key].strip()
    if not project_dir:
        raise HTTPException(
            status_code=500, detail="No project directory configured for this API key"
        )

    try:
        project_path = (Path(__file__).parent / project_dir).resolve()
        check_compose_file(project_path)
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    if not request.app.state.accepting_updates:
        raise HTTPException(status_code=503, detail="Updater is shutting down")

    if request.app.state.update_queue.full():
        raise HTTPException(status_code=503, detail="Update queue is full")
    job = UpdateJob(job_id=str(uuid4()), project_path=project_path)
    project_id = hashlib.sha256(str(project_path).encode()).hexdigest()[:24]
    # No awaits between capacity check, durable record and enqueue: these operations
    # run on the event loop and cannot race with another request or the worker.
    try:
        request.app.state.history.add(job.job_id, project_id, str(project_path), source)
    except sqlite3.Error:
        logger.exception("Unable to record new update job %s", job.job_id)
        raise HTTPException(
            503, "Update history is unavailable; no update was queued"
        ) from None
    try:
        request.app.state.update_queue.put_nowait(job)
    except asyncio.QueueFull:
        request.app.state.history.transition(
            job.job_id, "discarded", error="Update queue is full."
        )
        raise HTTPException(status_code=503, detail="Update queue is full") from None

    logger.info("Job %s queued project=%s", job.job_id, job.project_path)
    return {
        "status": "queued",
        "job_id": job.job_id,
        "project_dir": str(job.project_path),
    }


@app.post("/update", status_code=202)
async def update(
    request: Request,
    api_key: str | None = Query(None),
    header_key: str | None = Header(None, alias="X-API-Key"),
):
    if api_key is None and header_key is None:
        raise HTTPException(
            422, "An api_key query parameter or X-API-Key header is required"
        )
    if api_key is not None and header_key is not None and api_key != header_key:
        raise HTTPException(400, "Conflicting API keys")
    return enqueue_update(request, header_key if header_key is not None else api_key)


register_dashboard(app, lambda: folders, enqueue_update)

FRONTEND_DIST = Path(__file__).parent / "frontend" / "dist"
if (FRONTEND_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")


@app.get("/", include_in_schema=False)
async def dashboard():
    index = FRONTEND_DIST / "index.html"
    if not index.is_file():
        raise HTTPException(
            503,
            "Dashboard assets are not built; run npm ci and npm run build in frontend/",
        )
    return FileResponse(index)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app:app",
        host="0.0.0.0",
        port=8000,
        log_level="info",
        workers=1,
        access_log=False,
    )
