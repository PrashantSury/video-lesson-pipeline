"""Worker metadata only. LangGraph owns its separate checkpoint schema."""

import math
import sqlite3
import time
from collections.abc import Callable, Collection, Iterator, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from vlp.notifications import events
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
    (
        "ALTER TABLE jobs ADD COLUMN updated_utc REAL",
        "ALTER TABLE runs ADD COLUMN tts TEXT",
    ),
    (
        """CREATE TABLE notices (
            thread_id TEXT NOT NULL REFERENCES jobs(thread_id), stage TEXT NOT NULL,
            digest TEXT NOT NULL, code TEXT NOT NULL, created_utc REAL NOT NULL,
            PRIMARY KEY(thread_id, stage, digest, code)
        )""",
        """CREATE TABLE attempts (
            thread_id TEXT NOT NULL REFERENCES jobs(thread_id), stage TEXT NOT NULL,
            digest TEXT NOT NULL, count INTEGER NOT NULL, exhausted INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(thread_id, stage, digest)
        )""",
        """INSERT INTO attempts(thread_id,stage,digest,count)
           SELECT thread_id,stage,digest,attempt FROM jobs WHERE digest IS NOT NULL AND attempt>0""",
    ),
    (
        """CREATE TABLE events(event_id TEXT PRIMARY KEY,run_id TEXT NOT NULL REFERENCES runs(run_id),
           type TEXT NOT NULL,safe_payload TEXT NOT NULL,created_utc REAL NOT NULL,
           delivered_utc REAL,next_utc REAL NOT NULL DEFAULT 0)""",
        "CREATE INDEX event_due ON events(run_id,delivered_utc,next_utc)",
        """CREATE TABLE controls(bot_id INTEGER NOT NULL,update_id INTEGER NOT NULL,run_id TEXT NOT NULL REFERENCES runs(run_id),
           processed_utc REAL NOT NULL, PRIMARY KEY(bot_id,update_id))""",
        "ALTER TABLE runs ADD COLUMN resume_requested INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE runs ADD COLUMN summary_utc REAL",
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
        if (
            not series.strip()
            or isinstance(episodes, str)
            or not episodes
            or len(set(episodes)) != len(episodes)
            or any(not ep.strip() for ep in episodes)
        ):
            raise ValueError("provide a series and a nonempty selection of unique episode IDs")
        run_id = uuid4().hex
        digest = sha256_json(config)
        with self._transaction() as db:
            db.execute(
                "INSERT INTO runs(run_id, series, created_utc, config_digest, tts) VALUES (?, ?, ?, ?, ?)",
                (run_id, series, self.clock(), digest, config.get("tts")),
            )
            for position, episode in enumerate(episodes):
                # A voice mismatch cannot recover by resuming the pinned provider.
                # Retire only this stopped episode atomically with its replacement.
                if config.get("tts") in ("edge", "gemini", "google", "grok"):
                    db.execute(
                        """UPDATE jobs SET status='skipped'
                           WHERE episode=? AND status='needs_input' AND stage='render'
                           AND error_code='TTS_REQUIRED' AND run_id IN
                           (SELECT run_id FROM runs WHERE series=? AND pause_requested=0 AND tts<>?)""",
                        (episode, series, config["tts"]),
                    )
                # A stopped job with no active lease (QA_FAILED / INVALID_OUTPUT / RENDER_FAILED)
                # should not permanently wedge Planner or Studio when starting a fresh run.
                now_utc = self.clock()
                db.execute(
                    """UPDATE jobs SET status='skipped'
                       WHERE episode=? AND status='needs_input'
                       AND error_code IN ('QA_FAILED', 'INVALID_OUTPUT', 'RENDER_FAILED')
                       AND run_id IN (SELECT run_id FROM runs WHERE series=? AND pause_requested=0)
                       AND NOT EXISTS (
                           SELECT 1 FROM leases
                           WHERE series=? AND episode=? AND expires_utc>?
                       )""",
                    (episode, series, series, episode, now_utc),
                )
                conflict = db.execute(
                    """SELECT run_id FROM jobs JOIN runs USING(run_id)
                       WHERE series=? AND episode=? AND status NOT IN ('failed','ready_for_review','skipped')""",
                    (series, episode),
                ).fetchone()
                if conflict:
                    raise WorkflowBusy(f"{series}/{episode} already belongs to run {conflict['run_id']}")
                db.execute(
                    "INSERT INTO jobs(run_id, episode, position, thread_id) VALUES (?, ?, ?, ?)",
                    (run_id, episode, position, uuid4().hex),
                )
            events.append(db, run_id, "batch_started", self.clock())
        return run_id

    def jobs(self, run_id: str) -> list[sqlite3.Row]:
        with self._transaction(write=False) as db:
            rows = db.execute("SELECT * FROM jobs WHERE run_id=? ORDER BY position", (run_id,)).fetchall()
            if not rows:
                raise WorkflowError("unknown workflow run")
            return rows

    def wake(self, run_id: str) -> None:
        with self._transaction() as db:
            db.execute(
                """UPDATE jobs SET status='queued' WHERE run_id=? AND status='retry_wait'
                       AND next_utc<=? AND NOT (SELECT pause_requested FROM runs WHERE run_id=?)""",
                (run_id, self.clock(), run_id),
            )

    def claim(self, thread_id: str, worker_id: str, *, ttl: float) -> Lease:
        """A new generation fences out prior workers, including after expiry or release."""
        if not worker_id.strip() or not math.isfinite(ttl) or ttl <= 0:
            raise ValueError("expected worker ID and positive finite lease lifetime")
        with self._transaction() as db:
            job = db.execute(
                """SELECT series, episode FROM jobs JOIN runs USING(run_id)
                   WHERE thread_id=? AND status IN ('queued','running') AND pause_requested=0""",
                (thread_id,),
            ).fetchone()
            if not job:
                raise WorkflowError("unknown or ineligible workflow thread")
            now = self.clock()
            key = (job["series"], job["episode"])
            row = db.execute("SELECT * FROM leases WHERE series=? AND episode=?", key).fetchone()
            if row and row["expires_utc"] > now:
                raise WorkflowBusy("episode already leased")
            generation = row["generation"] + 1 if row else 1
            db.execute(
                "INSERT OR REPLACE INTO leases VALUES (?, ?, ?, ?, ?, ?)", (*key, worker_id, thread_id, generation, now + ttl)
            )
            return Lease(thread_id, worker_id, generation)

    def release(self, lease: Lease) -> None:
        with self._transaction() as db:
            now = self.clock()
            changed = db.execute(
                """UPDATE leases SET expires_utc=? WHERE thread_id=? AND worker_id=?
                   AND generation=? AND expires_utc>?""",
                (now, lease.thread_id, lease.worker_id, lease.generation, now),
            )
            if not changed.rowcount:
                raise WorkflowError("stale workflow lease")

    def run(self, run_id: str) -> sqlite3.Row:
        with self._transaction(write=False) as db:
            row = db.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
            if not row:
                raise WorkflowError("unknown workflow run")
            return row

    def control(
        self, run_id: str, *, pause: bool, remote: bool = False, redo: Collection[str] | None = None,
    ) -> bool:
        """Pause, or resume a run. With redo, only those lessons that need a person are tried again.

        Paused lessons always continue. redo=None keeps the old behaviour (every lesson that needs a person).
        """
        with self._transaction() as db:
            if (
                remote
                and not db.execute("SELECT 1 FROM runs WHERE run_id=? AND resume_requested>?", (run_id, self.clock())).fetchone()
            ):
                return False
            if not db.execute("UPDATE runs SET pause_requested=?,resume_requested=0 WHERE run_id=?", (pause, run_id)).rowcount:
                raise WorkflowError("unknown workflow run")
            if pause:
                db.execute("UPDATE jobs SET status='paused' WHERE run_id=? AND status IN ('queued','retry_wait')", (run_id,))
            elif redo is None:
                db.execute(
                    """UPDATE jobs SET status=CASE WHEN next_utc>? THEN 'retry_wait' ELSE 'queued' END
                           WHERE run_id=? AND (status='paused' OR (status='needs_input' AND ?=0))""",
                    (self.clock(), run_id, remote),
                )
            else:
                now = self.clock()
                db.execute(
                    """UPDATE jobs SET status=CASE WHEN next_utc>? THEN 'retry_wait' ELSE 'queued' END
                           WHERE run_id=? AND status='paused'""",
                    (now, run_id),
                )
                if not remote:
                    for episode in sorted(set(redo)):
                        db.execute(
                            """UPDATE jobs SET status=CASE WHEN next_utc>? THEN 'retry_wait' ELSE 'queued' END
                                   WHERE run_id=? AND episode=? AND status='needs_input'""",
                            (now, run_id, episode),
                        )
            return True

    def renew(self, lease: Lease, ttl: float) -> None:
        with self._transaction() as db:
            now = self.clock()
            if not db.execute(
                """UPDATE leases SET expires_utc=? WHERE thread_id=? AND worker_id=?
                              AND generation=? AND expires_utc>?""",
                (now + ttl, lease.thread_id, lease.worker_id, lease.generation, now),
            ).rowcount:
                raise WorkflowError("stale workflow lease")

    def record(
        self,
        lease: Lease,
        stage: str,
        digest: str,
        status: str,
        reason: str | None,
        provider: str | None = None,
        retry_after: float | None = None,
    ) -> bool | str:
        """Return admission on start, otherwise the new notice code or False."""
        with self._transaction() as db:
            now = self.clock()
            if not db.execute(
                """SELECT 1 FROM leases WHERE thread_id=? AND worker_id=?
                              AND generation=? AND expires_utc>?""",
                (lease.thread_id, lease.worker_id, lease.generation, now),
            ).fetchone():
                raise WorkflowError("stale workflow lease")
            key = (lease.thread_id, stage, digest)
            row = db.execute("SELECT count,exhausted FROM attempts WHERE thread_id=? AND stage=? AND digest=?", key).fetchone()
            count = row["count"] if row else 0
            if status == "running":
                if row and row["exhausted"]:
                    return False
                count += 1
                db.execute("INSERT OR REPLACE INTO attempts(thread_id,stage,digest,count) VALUES (?,?,?,?)", (*key, count))
            due = None
            if reason == "STALE_INPUT" and count >= 2:
                status = "needs_input"
            safe = (
                (stage == "script" and provider == "template")
                or stage in ("validate", "review", "qa", "preview")
                or (stage == "render" and provider == "silent")
            )
            if status == "needs_input" and safe and reason in ("TIMEOUT", "TRANSIENT", "QUOTA") and count:
                known = retry_after is not None and math.isfinite(retry_after) and retry_after > 0
                if count >= 3:
                    db.execute("UPDATE attempts SET exhausted=1 WHERE thread_id=? AND stage=? AND digest=?", key)
                    reason = "RETRY_LIMIT"
                elif reason != "QUOTA" or known:
                    due = now + max(30 * count, retry_after if known and retry_after is not None else 0)
                    status = "retry_wait"
            fresh = False
            if status in ("needs_input", "failed") and reason:
                fresh = bool(db.execute("INSERT OR IGNORE INTO notices VALUES (?,?,?,?,?)", (*key, reason, now)).rowcount)
            previous = db.execute("SELECT provider FROM jobs WHERE thread_id=?", (lease.thread_id,)).fetchone()[0]
            db.execute(
                """UPDATE jobs SET
                       attempt=?, next_utc=?,
                       stage=?, digest=?, status=CASE WHEN ? IN ('queued','retry_wait') AND
                       (SELECT pause_requested FROM runs WHERE runs.run_id=jobs.run_id) THEN 'paused' ELSE ? END,
                       error_code=?,provider=?,sequence=sequence+1, updated_utc=? WHERE thread_id=?""",
                (count, due, stage, digest, status, status, reason, provider, now, lease.thread_id),
            )
            events.transition(db, lease.thread_id, now, previous, fresh)
            return reason if fresh and reason else status == "running"
