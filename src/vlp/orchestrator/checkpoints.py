"""Worker metadata only. LangGraph owns its separate checkpoint schema."""

import math
import sqlite3
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from vlp.util import sha256_json


class WorkflowError(RuntimeError):
    pass


class WorkflowBusy(WorkflowError):
    """Another batch or worker currently owns this episode."""


@dataclass(frozen=True)
class Lease:
    thread_id: str
    worker_id: str
    generation: int


# Append migrations, never edit an already deployed version.
_MIGRATIONS = (
    (
        """CREATE TABLE runs (
            run_id TEXT PRIMARY KEY, series TEXT NOT NULL, created_utc REAL NOT NULL,
            config_digest TEXT NOT NULL, pause_requested INTEGER NOT NULL DEFAULT 0
        )""",
        """CREATE TABLE jobs (
            run_id TEXT NOT NULL REFERENCES runs(run_id), episode TEXT NOT NULL,
            position INTEGER NOT NULL, thread_id TEXT NOT NULL UNIQUE,
            stage TEXT NOT NULL DEFAULT 'reconcile', status TEXT NOT NULL DEFAULT 'queued',
            digest TEXT, attempt INTEGER NOT NULL DEFAULT 0, next_utc REAL,
            provider TEXT, error_code TEXT, sequence INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(run_id, episode), UNIQUE(run_id, position)
        )""",
        "CREATE INDEX jobs_due ON jobs(status, next_utc)",
        "CREATE INDEX runs_series ON runs(series)",
    ),
    (
        """CREATE TABLE leases (
            series TEXT NOT NULL, episode TEXT NOT NULL, worker_id TEXT NOT NULL,
            thread_id TEXT NOT NULL REFERENCES jobs(thread_id),
            generation INTEGER NOT NULL, expires_utc REAL NOT NULL,
            PRIMARY KEY(series, episode)
        )""",
    ),
)


class WorkflowStore:
    def __init__(self, path: Path, *, clock: Callable[[], float] = time.time, timeout: float = 5):
        self.path = path
        self.clock = clock
        self.timeout = timeout
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._transaction() as db:
            db.execute("CREATE TABLE IF NOT EXISTS migrations (version INTEGER PRIMARY KEY, applied_utc REAL NOT NULL)")
            versions = [row[0] for row in db.execute("SELECT version FROM migrations ORDER BY version")]
            if len(versions) > len(_MIGRATIONS) or versions != list(range(1, len(versions) + 1)):
                raise WorkflowError("unsupported workflow schema, check the installed VLP version")
            for i in range(len(versions), len(_MIGRATIONS)):
                for sql in _MIGRATIONS[i]:
                    db.execute(sql)
                db.execute("INSERT INTO migrations VALUES (?, ?)", (i + 1, self.clock()))

    @contextmanager
    def _transaction(self, *, write: bool = True) -> Iterator[sqlite3.Connection]:
        try:
            with closing(sqlite3.connect(self.path, timeout=self.timeout)) as db, db:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA foreign_keys = ON")
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield db
        except sqlite3.OperationalError as exc:
            if exc.sqlite_errorcode in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise WorkflowBusy("workflow database busy, retry shortly") from exc
            raise

    def start(self, series: str, episodes: Sequence[str], *, config: dict[str, object]) -> str:
        """Reserve the whole ordered selection or none. Persist only a hash of settings."""
        if (not series.strip() or isinstance(episodes, str) or not episodes or len(set(episodes)) != len(episodes)
                or any(not ep.strip() for ep in episodes)):
            raise ValueError("provide a series and a nonempty selection of unique episode IDs")
        run_id = uuid4().hex
        digest = sha256_json(config)
        with self._transaction() as db:
            db.execute("INSERT INTO runs(run_id, series, created_utc, config_digest) VALUES (?, ?, ?, ?)",
                       (run_id, series, self.clock(), digest))
            for position, episode in enumerate(episodes):
                conflict = db.execute(
                    """SELECT run_id FROM jobs JOIN runs USING(run_id)
                       WHERE series=? AND episode=? AND status NOT IN ('failed','ready_for_review','skipped')""",
                    (series, episode)).fetchone()
                if conflict:
                    raise WorkflowBusy(f"{series}/{episode} already belongs to run {conflict['run_id']}")
                db.execute("INSERT INTO jobs(run_id, episode, position, thread_id) VALUES (?, ?, ?, ?)",
                           (run_id, episode, position, uuid4().hex))
        return run_id

    def jobs(self, run_id: str) -> list[sqlite3.Row]:
        with self._transaction(write=False) as db:
            rows = db.execute("SELECT * FROM jobs WHERE run_id=? ORDER BY position", (run_id,)).fetchall()
            if not rows:
                raise WorkflowError("unknown workflow run")
            return rows

    def claim(self, thread_id: str, worker_id: str, *, ttl: float) -> Lease:
        """A new generation fences out prior workers, including after expiry or release."""
        if not worker_id.strip() or not math.isfinite(ttl) or ttl <= 0:
            raise ValueError("expected worker ID and positive finite lease lifetime")
        with self._transaction() as db:
            job = db.execute(
                """SELECT series, episode FROM jobs JOIN runs USING(run_id)
                   WHERE thread_id=? AND status IN ('queued','running') AND pause_requested=0""",
                (thread_id,)).fetchone()
            if not job:
                raise WorkflowError("unknown or ineligible workflow thread")
            now = self.clock()
            key = (job["series"], job["episode"])
            row = db.execute("SELECT * FROM leases WHERE series=? AND episode=?", key).fetchone()
            if row and row["expires_utc"] > now:
                raise WorkflowBusy("episode already leased")
            generation = row["generation"] + 1 if row else 1
            db.execute("INSERT OR REPLACE INTO leases VALUES (?, ?, ?, ?, ?, ?)",
                       (*key, worker_id, thread_id, generation, now + ttl))
            return Lease(thread_id, worker_id, generation)

    def release(self, lease: Lease) -> None:
        with self._transaction() as db:
            now = self.clock()
            changed = db.execute(
                """UPDATE leases SET expires_utc=? WHERE thread_id=? AND worker_id=?
                   AND generation=? AND expires_utc>?""",
                (now, lease.thread_id, lease.worker_id, lease.generation, now))
            if not changed.rowcount:
                raise WorkflowError("stale workflow lease")
