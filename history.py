"""Persistent job metadata. Docker output and API keys never enter this database."""

import json
import sqlite3
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import RLock


def now() -> str:
    return datetime.now(UTC).isoformat()


class History:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = RLock()
        self.next_prune = 0.0
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS jobs (
                job_id TEXT PRIMARY KEY, project_id TEXT NOT NULL,
                project_dir TEXT NOT NULL, source TEXT NOT NULL,
                status TEXT NOT NULL, queued_at TEXT NOT NULL,
                started_at TEXT, finished_at TEXT,
                pulled_images TEXT NOT NULL DEFAULT '[]', error TEXT
            );
            CREATE INDEX IF NOT EXISTS jobs_project_time ON jobs(project_id, queued_at DESC);
            CREATE INDEX IF NOT EXISTS jobs_time ON jobs(queued_at DESC);
        """)
        self.db.execute(
            """UPDATE jobs SET status='interrupted', finished_at=?,
            error='Updater restarted before completion; this job was not replayed.'
            WHERE status IN ('queued', 'running')""",
            (now(),),
        )
        self.db.commit()
        self.prune()

    def maybe_prune(self):
        if time.monotonic() >= self.next_prune:
            self.prune()

    def prune(self):
        self.next_prune = time.monotonic() + 3600
        cutoff = (datetime.now(UTC) - timedelta(days=30)).isoformat()
        with self.lock, self.db:
            self.db.execute("DELETE FROM jobs WHERE finished_at < ?", (cutoff,))

    def add(self, job_id: str, project_id: str, project_dir: str, source: str):
        self.maybe_prune()
        with self.lock, self.db:
            self.db.execute(
                """INSERT INTO jobs
                (job_id, project_id, project_dir, source, status, queued_at)
                VALUES (?, ?, ?, ?, 'queued', ?)""",
                (job_id, project_id, project_dir, source, now()),
            )

    def transition(self, job_id: str, status: str, images=None, error=None):
        timestamp_column = "started_at" if status == "running" else "finished_at"
        with self.lock, self.db:
            self.db.execute(
                f"""UPDATE jobs SET status=?, {timestamp_column}=?,
                pulled_images=?, error=? WHERE job_id=?""",
                (status, now(), json.dumps(images or []), error, job_id),
            )

    @staticmethod
    def decode(row):
        if row is None:
            return None
        item = dict(row)
        item["pulled_images"] = json.loads(item["pulled_images"])
        if item["started_at"] and item["finished_at"]:
            item["duration_seconds"] = round(
                (
                    datetime.fromisoformat(item["finished_at"])
                    - datetime.fromisoformat(item["started_at"])
                ).total_seconds(),
                2,
            )
        else:
            item["duration_seconds"] = None
        return item

    def get(self, job_id: str):
        with self.lock:
            return self.decode(
                self.db.execute(
                    "SELECT * FROM jobs WHERE job_id=?", (job_id,)
                ).fetchone()
            )

    def list(self, project_id=None, status=None, limit=50, offset=0):
        self.maybe_prune()
        clauses, params = [], []
        for column, value in [("project_id", project_id), ("status", status)]:
            if value is not None:
                clauses.append(f"{column}=?")
                params.append(value)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self.lock:
            rows = self.db.execute(
                "SELECT * FROM jobs"
                + where
                + " ORDER BY queued_at DESC, job_id DESC LIMIT ? OFFSET ?",
                (*params, limit + 1, offset),
            ).fetchall()
        return {
            "items": [self.decode(row) for row in rows[:limit]],
            "has_more": len(rows) > limit,
            "offset": offset,
        }

    def project_summary(self, project_id: str):
        self.maybe_prune()
        with self.lock:
            latest = self.db.execute(
                "SELECT * FROM jobs WHERE project_id=? ORDER BY queued_at DESC LIMIT 1",
                (project_id,),
            ).fetchone()
            running = self.db.execute(
                "SELECT COUNT(*) FROM jobs WHERE project_id=? AND status='running'",
                (project_id,),
            ).fetchone()[0]
            queued = self.db.execute(
                "SELECT COUNT(*) FROM jobs WHERE project_id=? AND status='queued'",
                (project_id,),
            ).fetchone()[0]
        return {
            "latest_update": self.decode(latest),
            "running": running,
            "queued": queued,
        }

    def overview(self):
        self.maybe_prune()
        cutoff = (datetime.now(UTC) - timedelta(hours=24)).isoformat()
        with self.lock:
            counts = dict(
                self.db.execute(
                    "SELECT status, COUNT(*) FROM jobs WHERE status IN ('queued','running') GROUP BY status"
                )
            )
            failures = self.db.execute(
                "SELECT COUNT(*) FROM jobs WHERE status='failed' AND finished_at>=?",
                (cutoff,),
            ).fetchone()[0]
        return {
            "queued": counts.get("queued", 0),
            "running": counts.get("running", 0),
            "failures_24h": failures,
        }

    def close(self):
        with self.lock:
            self.db.close()
