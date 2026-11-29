import asyncio
import json
import os
import secrets
import shlex
import sqlite3
import subprocess
import tempfile
import threading
import time
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import app as updater
from auth import COOKIE
from dashboard import inspect_services
from history import History


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.project = self.root / "website"
        self.project.mkdir()
        (self.project / "docker-compose.yml").write_text("services: {}\n")
        self.key = "secret ' $value; echo unsafe"
        self.env = {
            "DM_CI_UI_USERNAME": "operator",
            "DM_CI_UI_PASSWORD": "test-password",
            "DM_CI_SESSION_SECRET": "a" * 48,
            "DM_CI_PUBLIC_URL": "https://ci.example.org",
            "DM_CI_COOKIE_SECURE": "true",
            "DM_CI_HISTORY_PATH": str(self.root / "history.sqlite3"),
        }
        for patcher in [
            patch.dict(os.environ, self.env),
            patch.object(
                updater,
                "folders",
                {
                    self.key: str(self.project),
                    "alias_key": str(self.project),
                    "missing_key": str(self.root / "missing"),
                },
            ),
        ]:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.perform = patch.object(
            updater, "perform_update", return_value=["nginx:stable"]
        )
        self.perform.start()
        self.addCleanup(self.perform.stop)
        self.client = TestClient(updater.app, base_url="https://ci.example.org")
        self.client.__enter__()
        self.addCleanup(lambda: self.client.__exit__(None, None, None))

    def login(self):
        result = self.client.post(
            "/api/login",
            json={"username": "operator", "password": "test-password"},
            headers={"Origin": "https://ci.example.org"},
        )
        self.assertEqual(result.status_code, 200)
        self.csrf = result.json()["csrf_token"]
        return result

    def headers(self):
        return {"X-CSRF-Token": self.csrf, "Origin": "https://ci.example.org"}

    def project_id(self):
        return next(
            value["id"]
            for value in self.client.get("/api/projects").json()["items"]
            if value["configured"]
        )

    def wait_for_jobs(self):
        self.client.portal.call(updater.app.state.update_queue.join)

    def test_every_dashboard_resource_requires_login(self):
        for method, path in [
            ("GET", "/api/session"),
            ("GET", "/api/projects"),
            ("GET", "/api/projects/example"),
            ("GET", "/api/jobs"),
            ("GET", "/api/jobs/example"),
            ("POST", "/api/projects/example/credentials"),
            ("POST", "/api/projects/example/updates"),
            ("POST", "/api/logout"),
        ]:
            with self.subTest(path=path):
                response = self.client.request(method, path)
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.headers["cache-control"], "no-store")
                self.assertNotIn(self.key, response.text)

    def test_login_cookie_and_logout_revoke_copied_session(self):
        result = self.login()
        cookie = result.headers["set-cookie"]
        for value in ["HttpOnly", "Secure", "SameSite=strict", "Max-Age=28800"]:
            self.assertIn(value, cookie)
        self.assertNotIn("test-password", cookie)
        self.assertNotIn("test-password", result.text)
        token = self.client.cookies.get(COOKIE)
        self.assertEqual(self.client.get("/api/session").json()["username"], "operator")
        self.assertEqual(
            self.client.post("/api/logout", headers=self.headers()).status_code, 204
        )
        self.client.cookies.set(COOKIE, token)
        self.assertEqual(self.client.get("/api/session").status_code, 401)

    def test_expired_session_is_rejected(self):
        self.login()
        for session in updater.app.state.auth.sessions.values():
            session["expires"] = time.time() - 1
        self.assertEqual(self.client.get("/api/projects").status_code, 401)

    def test_login_throttling_and_generic_failures(self):
        for _ in range(10):
            response = self.client.post(
                "/api/login", json={"username": "unknown", "password": "wrong"}
            )
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response.json()["detail"], "Invalid username or password")
        response = self.client.post(
            "/api/login", json={"username": "operator", "password": "test-password"}
        )
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.headers["retry-after"], "300")

    def test_origin_csrf_and_json_requirements(self):
        bad = self.client.post(
            "/api/login",
            json={"username": "operator", "password": "test-password"},
            headers={"Origin": "https://evil.example"},
        )
        self.assertEqual(bad.status_code, 403)
        self.assertEqual(
            self.client.post(
                "/api/login",
                content="username=operator&password=test-password",
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            ).status_code,
            422,
        )
        self.login()
        project_id = self.project_id()
        for path in [
            "/api/logout",
            f"/api/projects/{project_id}/credentials",
            f"/api/projects/{project_id}/updates",
        ]:
            self.assertEqual(self.client.post(path).status_code, 403)
            self.assertEqual(
                self.client.post(path, headers={"X-CSRF-Token": "wrong"}).status_code,
                403,
            )
            self.assertEqual(
                self.client.post(
                    path, headers={**self.headers(), "Origin": "https://evil.example"}
                ).status_code,
                403,
            )
        self.assertEqual(updater.app.state.history.list()["items"], [])

    def test_validation_errors_do_not_echo_password_or_bad_key(self):
        secret = "password-sensitive-" * 400
        response = self.client.post(
            "/api/login", json={"username": "operator", "password": secret}
        )
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("password-sensitive", response.text)

    def test_projects_group_aliases_exclude_keys_and_keep_invalid_configuration(self):
        self.login()
        response = self.client.get("/api/projects")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(self.key, response.text)
        self.assertNotIn("alias_key", response.text)
        self.assertNotIn("missing_key", response.text)
        self.assertEqual(response.json()["overview"]["projects"], 2)
        projects = response.json()["items"]
        self.assertEqual(
            next(value for value in projects if value["configured"])["key_count"], 2
        )
        self.assertIsNotNone(
            next(value for value in projects if not value["configured"])[
                "configuration_error"
            ]
        )
        self.assertEqual(self.client.get("/api/projects/unknown").status_code, 404)

    def test_explicit_credentials_are_shell_escaped_and_do_not_enqueue(self):
        self.login()
        response = self.client.post(
            f"/api/projects/{self.project_id()}/credentials", headers=self.headers()
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        item = response.json()["items"][0]
        self.assertEqual(item["api_key"], self.key)
        self.assertEqual(
            shlex.split(item["curl"]),
            [
                "curl",
                "--fail-with-body",
                "-X",
                "POST",
                "https://ci.example.org/update",
                "-H",
                "X-API-Key: " + self.key,
            ],
        )
        self.assertEqual(updater.app.state.history.list()["items"], [])

    def test_service_inspection_is_cached_and_does_not_return_environment(self):
        self.login()
        project_id = self.project_id()
        environment_value = secrets.token_urlsafe(24)
        model = {
            "services": {
                "web": {
                    "image": "nginx:stable",
                    "environment": {"PASSWORD": environment_value},
                }
            },
            "secrets": {"hidden": {"file": "/secret"}},
        }
        result = subprocess.CompletedProcess([], 0, stdout=json.dumps(model), stderr="")
        with patch("dashboard.subprocess.run", return_value=result) as run:
            first = self.client.get(f"/api/projects/{project_id}")
            second = self.client.get(f"/api/projects/{project_id}")
        self.assertEqual(first.status_code, 200)
        self.assertEqual(
            first.json()["services"], [{"name": "web", "image": "nginx:stable"}]
        )
        self.assertNotIn(environment_value, first.text)
        self.assertNotIn("secrets", first.text)
        self.assertEqual(first.json(), second.json())
        run.assert_called_once()
        self.assertEqual(
            run.call_args.args[0], ["docker", "compose", "config", "--format", "json"]
        )
        self.assertNotIn("shell", run.call_args.kwargs)

    def test_api_and_dashboard_share_history_and_queue(self):
        self.login()
        project_id = self.project_id()
        first = self.client.post("/update", headers={"X-API-Key": self.key})
        second = self.client.post(
            f"/api/projects/{project_id}/updates", headers=self.headers()
        )
        self.assertEqual(first.status_code, 202)
        self.assertEqual(second.status_code, 202)
        self.wait_for_jobs()
        jobs = self.client.get("/api/jobs").json()["items"]
        self.assertEqual(len(jobs), 2)
        self.assertEqual({job["source"] for job in jobs}, {"api", "dashboard"})
        for job in jobs:
            self.assertEqual(job["status"], "succeeded")
            self.assertEqual(job["pulled_images"], ["nginx:stable"])
            self.assertIsNotNone(job["duration_seconds"])
            self.assertEqual(
                self.client.get("/api/jobs/" + job["job_id"]).status_code, 200
            )
        self.assertNotIn(self.key, self.client.get("/api/jobs").text)
        self.assertNotIn("api_key", second.json())
        self.assertEqual(self.client.get("/api/jobs?source=api").status_code, 200)
        page = self.client.get("/api/jobs?limit=1").json()
        self.assertTrue(page["has_more"])
        next_page = self.client.get("/api/jobs?limit=1&offset=1").json()
        self.assertNotEqual(page["items"][0]["job_id"], next_page["items"][0]["job_id"])
        self.assertFalse(next_page["has_more"])
        self.assertEqual(
            len(
                self.client.get(
                    f"/api/jobs?project_id={project_id}&status=succeeded"
                ).json()["items"]
            ),
            2,
        )
        self.assertEqual(self.client.get("/api/jobs?limit=101").status_code, 422)
        self.assertEqual(self.client.get("/api/jobs?status=invalid").status_code, 422)
        self.assertEqual(self.client.get("/api/jobs/unknown").status_code, 404)

    def test_dashboard_queue_full_and_shutdown_do_not_create_jobs(self):
        self.login()
        project_id = self.project_id()
        with patch.object(updater.app.state.update_queue, "full", return_value=True):
            self.assertEqual(
                self.client.post(
                    f"/api/projects/{project_id}/updates", headers=self.headers()
                ).status_code,
                503,
            )
        updater.app.state.accepting_updates = False
        self.assertEqual(
            self.client.post(
                f"/api/projects/{project_id}/updates", headers=self.headers()
            ).status_code,
            503,
        )
        self.assertEqual(updater.app.state.history.list()["items"], [])

    def test_worker_failure_records_safe_summary_and_continues(self):
        self.login()
        with patch.object(
            updater,
            "perform_update",
            side_effect=[RuntimeError("Docker output with password=secret"), []],
        ):
            self.client.post("/update", headers={"X-API-Key": self.key})
            self.client.post("/update?api_key=alias_key")
            self.wait_for_jobs()
        jobs = self.client.get("/api/jobs").json()["items"]
        self.assertEqual({job["status"] for job in jobs}, {"succeeded", "failed"})
        self.assertNotIn("password=secret", json.dumps(jobs))
        self.assertEqual(
            self.client.get("/api/projects").json()["overview"]["failures_24h"], 1
        )

    def test_header_and_legacy_key_validation(self):
        self.assertEqual(self.client.post("/update").status_code, 422)
        self.assertEqual(
            self.client.post("/update", headers={"X-API-Key": "invalid"}).status_code,
            401,
        )
        self.assertEqual(
            self.client.post(
                "/update?api_key=alias_key", headers={"X-API-Key": "different"}
            ).status_code,
            400,
        )
        self.assertEqual(self.client.post("/update?api_key=alias_key").status_code, 202)
        self.wait_for_jobs()

    def test_missing_ui_credentials_preserve_ci(self):
        updater.app.state.auth.settings = updater.app.state.auth.settings.__class__(
            "", "", "", "", True
        )
        self.assertEqual(self.client.get("/api/projects").status_code, 503)
        self.assertEqual(
            self.client.post(
                "/api/login", json={"username": "admin", "password": "password"}
            ).status_code,
            503,
        )
        self.assertEqual(self.client.post("/update?api_key=alias_key").status_code, 202)
        self.wait_for_jobs()

    def test_history_failure_rejects_new_jobs_without_enqueuing(self):
        with (
            patch.object(
                updater.app.state.history,
                "add",
                side_effect=sqlite3.OperationalError("disk full"),
            ),
            self.assertLogs(updater.logger, level="ERROR"),
        ):
            response = self.client.post("/update?api_key=alias_key")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(updater.app.state.history.list()["items"], [])
        self.assertTrue(updater.app.state.update_queue.empty())

    def test_history_transition_failure_does_not_stop_accepted_updates(self):
        self.login()
        with (
            patch.object(
                updater.app.state.history,
                "transition",
                side_effect=sqlite3.OperationalError("disk full"),
            ),
            self.assertLogs(updater.logger, level="ERROR"),
        ):
            for _ in range(2):
                self.assertEqual(
                    self.client.post("/update?api_key=alias_key").status_code, 202
                )
            self.wait_for_jobs()
        self.assertEqual(updater.perform_update.call_count, 2)

    def test_built_client_and_security_headers(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn('<div id="root">', response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertIn(
            "frame-ancestors 'none'", response.headers["content-security-policy"]
        )
        self.assertEqual(response.headers["referrer-policy"], "no-referrer")


class HistoryTests(unittest.TestCase):
    def test_restart_recovers_unfinished_jobs_without_replaying_and_retains_completed(
        self,
    ):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.sqlite3"
            history = History(path)
            for job in ["queued", "running", "done"]:
                history.add(job, "project", "/project", "api")
            history.transition("running", "running")
            history.transition("done", "succeeded", ["image:latest"])
            history.close()
            reopened = History(path)
            try:
                self.assertEqual(reopened.get("queued")["status"], "interrupted")
                self.assertEqual(reopened.get("running")["status"], "interrupted")
                self.assertEqual(reopened.get("done")["status"], "succeeded")
                self.assertEqual(
                    reopened.get("done")["pulled_images"], ["image:latest"]
                )
                self.assertEqual(reopened.overview()["queued"], 0)
                self.assertEqual(reopened.overview()["running"], 0)
            finally:
                reopened.close()

    def test_retention_prunes_terminal_jobs_but_keeps_active(self):
        with tempfile.TemporaryDirectory() as directory:
            history = History(Path(directory) / "history.sqlite3")
            try:
                old = (datetime.now(UTC) - timedelta(days=31)).isoformat()
                history.add("old", "project", "/project", "api")
                history.transition("old", "succeeded")
                history.add("active", "project", "/project", "api")
                history.db.execute(
                    "UPDATE jobs SET finished_at=? WHERE job_id='old'", (old,)
                )
                history.db.commit()
                history.prune()
                self.assertIsNone(history.get("old"))
                self.assertIsNotNone(history.get("active"))
            finally:
                history.close()

    def test_service_failure_never_exposes_raw_output(self):
        result = subprocess.CompletedProcess(
            [], 1, stdout="secret-password", stderr="another-secret"
        )
        with patch("dashboard.subprocess.run", return_value=result):
            self.assertNotIn("secret", json.dumps(inspect_services("/project")))
        with patch(
            "dashboard.subprocess.run",
            side_effect=subprocess.TimeoutExpired("docker", 15),
        ):
            self.assertIn("unavailable", inspect_services("/project")["services_error"])


class HistoryShutdownTests(unittest.IsolatedAsyncioTestCase):
    async def test_discarded_job_and_active_result_are_persisted(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.sqlite3"
            started, release = threading.Event(), threading.Event()

            def perform(job):
                started.set()
                if not release.wait(5):
                    raise RuntimeError("Test worker did not release")
                return []

            with (
                patch.dict(os.environ, {"DM_CI_HISTORY_PATH": str(path)}),
                patch.object(updater, "perform_update", side_effect=perform),
            ):
                context = updater.lifespan(updater.app)
                await context.__aenter__()
                history = updater.app.state.history
                for job_id in ["active", "pending"]:
                    history.add(job_id, "project", "/project", "api")
                    updater.app.state.update_queue.put_nowait(
                        updater.UpdateJob(job_id, Path("/project"))
                    )
                shutdown = None
                try:
                    self.assertTrue(await asyncio.to_thread(started.wait, 2))
                    shutdown = asyncio.create_task(context.__aexit__(None, None, None))
                    await asyncio.sleep(0)
                    self.assertEqual(history.get("pending")["status"], "discarded")
                finally:
                    release.set()
                    if shutdown is None:
                        await context.__aexit__(None, None, None)
                    else:
                        await asyncio.wait_for(shutdown, 5)
            reopened = History(path)
            try:
                self.assertEqual(reopened.get("active")["status"], "succeeded")
                self.assertEqual(reopened.get("pending")["status"], "discarded")
            finally:
                reopened.close()
