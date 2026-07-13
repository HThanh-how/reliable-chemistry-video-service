from __future__ import annotations

import sqlite3
import threading
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from .domain import Job, JobStatus, now_utc


class IdempotencyConflictError(ValueError):
    """Raised when an idempotency key is reused for a different request."""


class SqliteJobRepository:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
            if db.execute("SELECT COUNT(*) FROM schema_version").fetchone()[0] == 0:
                db.execute("INSERT INTO schema_version(version) VALUES(1)")
            db.execute("""CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY, idempotency_key TEXT UNIQUE, query TEXT NOT NULL,
                topic TEXT NOT NULL, status TEXT NOT NULL, progress INTEGER NOT NULL DEFAULT 0,
                attempts INTEGER NOT NULL DEFAULT 0, artifact_path TEXT, error_code TEXT,
                error_message TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                completed_at TEXT)""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_jobs_created ON jobs(created_at DESC)")
            db.execute("CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status, created_at)")
            columns = {row["name"] for row in db.execute("PRAGMA table_info(jobs)").fetchall()}
            additions = {
                "classifier_version": "TEXT NOT NULL DEFAULT 'legacy-v0'",
                "classification_confidence": "REAL NOT NULL DEFAULT 1.0",
                "classification_reason": "TEXT NOT NULL DEFAULT 'legacy record'",
                "traceparent": "TEXT",
                "artifact_sha256": "TEXT",
                "artifact_size_bytes": "INTEGER",
                "request_fingerprint": "TEXT",
            }
            for name, definition in additions.items():
                if name not in columns:
                    db.execute(f"ALTER TABLE jobs ADD COLUMN {name} {definition}")
            db.execute("UPDATE schema_version SET version=2")

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=10000")
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def create(
        self,
        job_id: str,
        query: str,
        topic: str,
        key: str | None,
        *,
        classifier_version: str = "chemistry-rules-v1",
        classification_confidence: float = 1.0,
        classification_reason: str = "reviewed intent match",
        traceparent: str | None = None,
    ) -> tuple[Job, bool]:
        timestamp = now_utc().isoformat()
        fingerprint = self._request_fingerprint(query, topic)
        with self._lock, self._connect() as db:
            values = (
                job_id,
                key,
                query,
                topic,
                JobStatus.QUEUED,
                timestamp,
                timestamp,
                classifier_version,
                classification_confidence,
                classification_reason,
                traceparent,
                fingerprint,
            )
            if key is None:
                db.execute(
                    """INSERT INTO jobs(
                        id,idempotency_key,query,topic,status,created_at,updated_at,
                        classifier_version,classification_confidence,classification_reason,
                        traceparent,request_fingerprint
                    ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                    values,
                )
                row = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
                return self._to_job(row), True

            cursor = db.execute(
                """INSERT INTO jobs(
                    id,idempotency_key,query,topic,status,created_at,updated_at,
                    classifier_version,classification_confidence,classification_reason,
                    traceparent,request_fingerprint
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(idempotency_key) DO NOTHING""",
                values,
            )
            row = db.execute("SELECT * FROM jobs WHERE idempotency_key=?", (key,)).fetchone()
            if cursor.rowcount == 1:
                return self._to_job(row), True

            existing_fingerprint = row["request_fingerprint"] or self._request_fingerprint(
                row["query"], row["topic"]
            )
            if existing_fingerprint != fingerprint:
                raise IdempotencyConflictError(
                    "Idempotency key is already associated with a different request"
                )
            return self._to_job(row), False

    def get(self, job_id: str) -> Job | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        return self._to_job(row) if row else None

    def list(self, limit: int, offset: int, status: JobStatus | None) -> tuple[list[Job], int]:
        where, args = (" WHERE status=?", [status.value]) if status else ("", [])
        with self._connect() as db:
            total = db.execute("SELECT COUNT(*) FROM jobs" + where, args).fetchone()[0]
            rows = db.execute(
                "SELECT * FROM jobs" + where + " ORDER BY created_at DESC LIMIT ? OFFSET ?",
                [*args, limit, offset],
            ).fetchall()
        return [self._to_job(row) for row in rows], total

    def update(
        self,
        job_id: str,
        status: JobStatus,
        progress: int,
        *,
        artifact_path: str | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
        increment_attempts: bool = False,
        artifact_sha256: str | None = None,
        artifact_size_bytes: int | None = None,
    ) -> None:
        now = now_utc().isoformat()
        completed = now if status in (JobStatus.COMPLETED, JobStatus.FAILED) else None
        with self._connect() as db:
            db.execute(
                """UPDATE jobs SET status=?, progress=?, artifact_path=COALESCE(?,artifact_path),
                error_code=?, error_message=?, updated_at=?, completed_at=?,
                artifact_sha256=COALESCE(?,artifact_sha256),
                artifact_size_bytes=COALESCE(?,artifact_size_bytes),
                attempts=attempts+? WHERE id=?""",
                (
                    status,
                    progress,
                    artifact_path,
                    error_code,
                    error_message,
                    now,
                    completed,
                    artifact_sha256,
                    artifact_size_bytes,
                    int(increment_attempts),
                    job_id,
                ),
            )

    def recover_interrupted(self) -> list[str]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT id FROM jobs WHERE status IN (?,?)",
                (JobStatus.QUEUED, JobStatus.PROCESSING),
            ).fetchall()
            db.execute(
                "UPDATE jobs SET status=?, progress=0, updated_at=? WHERE status=?",
                (JobStatus.QUEUED, now_utc().isoformat(), JobStatus.PROCESSING),
            )
        return [row["id"] for row in rows]

    def claim_next(self) -> Job | None:
        """Atomically claim one durable job; safe across worker processes."""
        now = now_utc().isoformat()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT id FROM jobs WHERE status=? ORDER BY created_at LIMIT 1",
                (JobStatus.QUEUED,),
            ).fetchone()
            if not row:
                db.commit()
                return None
            db.execute(
                """UPDATE jobs SET status=?, progress=5, updated_at=?
                   WHERE id=? AND status=?""",
                (JobStatus.PROCESSING, now, row["id"], JobStatus.QUEUED),
            )
            claimed = db.execute("SELECT * FROM jobs WHERE id=?", (row["id"],)).fetchone()
            db.commit()
        return self._to_job(claimed) if claimed else None

    def count_by_status(self) -> dict[JobStatus, int]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT status, COUNT(*) AS count FROM jobs GROUP BY status"
            ).fetchall()
        counts = {status: 0 for status in JobStatus}
        counts.update({JobStatus(row["status"]): row["count"] for row in rows})
        return counts

    def queue_depth(self) -> int:
        with self._connect() as db:
            return db.execute(
                "SELECT COUNT(*) FROM jobs WHERE status=?", (JobStatus.QUEUED,)
            ).fetchone()[0]

    def check_writable(self) -> None:
        """Prove that persistence can acquire a write transaction without mutating job data."""
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("SELECT 1")
            db.rollback()

    @staticmethod
    def _request_fingerprint(query: str, topic: str) -> str:
        canonical = f"{topic}\0{query.strip()}".encode()
        return sha256(canonical).hexdigest()

    @staticmethod
    def _to_job(row: sqlite3.Row) -> Job:
        return Job(
            id=row["id"],
            query=row["query"],
            topic=row["topic"],
            status=JobStatus(row["status"]),
            progress=row["progress"],
            attempts=row["attempts"],
            artifact_path=row["artifact_path"],
            error_code=row["error_code"],
            error_message=row["error_message"],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            completed_at=datetime.fromisoformat(row["completed_at"])
            if row["completed_at"]
            else None,
            classifier_version=row["classifier_version"],
            classification_confidence=row["classification_confidence"],
            classification_reason=row["classification_reason"],
            traceparent=row["traceparent"],
            artifact_sha256=row["artifact_sha256"],
            artifact_size_bytes=row["artifact_size_bytes"],
        )
