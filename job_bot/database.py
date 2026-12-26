"""SQLite storage and deduplication for scraped job postings."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Iterable

from .models import JobPosting


class JobDatabase:
    """Persists scraped jobs and alert runs in SQLite."""

    def __init__(self, db_path: str | Path = "jobs.db") -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path)
        self._conn.row_factory = sqlite3.Row
        self.init_schema()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "JobDatabase":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def init_schema(self) -> None:
        with self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    external_id TEXT NOT NULL UNIQUE,
                    title TEXT NOT NULL,
                    company TEXT NOT NULL,
                    location TEXT NOT NULL,
                    url TEXT NOT NULL,
                    source TEXT NOT NULL,
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    posted_at TEXT NOT NULL DEFAULT '',
                    notified INTEGER NOT NULL DEFAULT 0,
                    discovered_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS alert_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_at TEXT NOT NULL,
                    source TEXT NOT NULL,
                    found_count INTEGER NOT NULL,
                    new_count INTEGER NOT NULL,
                    emailed_count INTEGER NOT NULL,
                    mode TEXT NOT NULL
                );
                """
            )

    def upsert_jobs(self, jobs: Iterable[JobPosting]) -> list[JobPosting]:
        """Insert unseen jobs and return only the newly discovered ones."""
        now = datetime.now(timezone.utc).isoformat()
        new_jobs: list[JobPosting] = []
        with self._conn:
            for job in jobs:
                cursor = self._conn.execute(
                    """
                    INSERT OR IGNORE INTO jobs
                    (external_id, title, company, location, url, source, tags_json, posted_at, notified, discovered_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                    """,
                    (
                        job.external_id,
                        job.title,
                        job.company,
                        job.location,
                        job.url,
                        job.source,
                        json.dumps(job.tags),
                        job.posted_at,
                        now,
                    ),
                )
                if cursor.rowcount == 1:
                    new_jobs.append(job)
        return new_jobs

    def list_jobs(self, unnotified_only: bool = False, limit: int = 100) -> list[JobPosting]:
        query = "SELECT * FROM jobs"
        params: list[object] = []
        if unnotified_only:
            query += " WHERE notified = 0"
        query += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        rows = self._conn.execute(query, params).fetchall()
        return [
            JobPosting(
                external_id=row["external_id"],
                title=row["title"],
                company=row["company"],
                location=row["location"],
                url=row["url"],
                source=row["source"],
                tags=json.loads(row["tags_json"]),
                posted_at=row["posted_at"],
                notified=bool(row["notified"]),
            )
            for row in rows
        ]

    def mark_notified(self, external_ids: Iterable[str]) -> int:
        ids = list(external_ids)
        if not ids:
            return 0
        placeholders = ",".join("?" for _ in ids)
        with self._conn:
            cursor = self._conn.execute(
                f"UPDATE jobs SET notified = 1 WHERE external_id IN ({placeholders})",
                ids,
            )
        return cursor.rowcount

    def record_run(self, source: str, found_count: int, new_count: int, emailed_count: int, mode: str) -> None:
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO alert_runs (run_at, source, found_count, new_count, emailed_count, mode)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (datetime.now(timezone.utc).isoformat(), source, found_count, new_count, emailed_count, mode),
            )

    def get_stats(self) -> dict[str, int]:
        total = self._conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        unnotified = self._conn.execute("SELECT COUNT(*) FROM jobs WHERE notified = 0").fetchone()[0]
        runs = self._conn.execute("SELECT COUNT(*) FROM alert_runs").fetchone()[0]
        return {"total_jobs": int(total), "unnotified_jobs": int(unnotified), "alert_runs": int(runs)}
