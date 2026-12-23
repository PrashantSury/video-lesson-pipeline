"""Regression tests for the worker lease heartbeat (stale workflow lease mid-render)."""

import sqlite3
import threading
import time
from contextlib import closing

import pytest

from vlp.orchestrator import worker
from vlp.orchestrator.checkpoints import Lease, WorkflowBusy, WorkflowError, WorkflowStore


class RecordingThread(threading.Thread):
    """Captures heartbeat threads so tests can observe whether they are still alive."""

    created: list[threading.Thread] = []

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        RecordingThread.created.append(self)


@pytest.fixture
def leased(tmp_path, monkeypatch):
    RecordingThread.created = []
    monkeypatch.setattr(worker, "Thread", RecordingThread)
    now = [1000.0]
    db = WorkflowStore(tmp_path / "autopilot.db", clock=lambda: now[0])
    run = db.start("series", ["ep01"], config={})
    thread_id = db.jobs(run)[0]["thread_id"]
    lease = db.claim(thread_id, "foreground", ttl=worker.LEASE_TTL)
    return db, lease, now, tmp_path / "autopilot.db"


def _expiry(path, lease: Lease) -> float:
    with closing(sqlite3.connect(path)) as conn:
        return conn.execute("SELECT expires_utc FROM leases WHERE thread_id=?", (lease.thread_id,)).fetchone()[0]


def _wait_for(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.005)
    return predicate()


@pytest.mark.parametrize(
    "error",
    [sqlite3.OperationalError("database is locked"), WorkflowBusy("workflow database busy, retry shortly")],
    ids=["operational-error", "workflow-busy"],
)
def test_transient_renew_failure_keeps_heartbeat_alive(leased, monkeypatch, error):
    db, lease, now, path = leased
    real_renew = db.renew
    calls = []

    def flaky_renew(lease, ttl):
        calls.append(ttl)
        if len(calls) == 1:
            raise error
        return real_renew(lease, ttl)

    monkeypatch.setattr(db, "renew", flaky_renew)
    before = _expiry(path, lease)
    with worker.heartbeat(db, lease, interval=0.01):
        assert _wait_for(lambda: len(calls) >= 3)
        (hb,) = RecordingThread.created
        assert hb.is_alive()
        now[0] += 40  # longer than the old 30 s lease
        assert _wait_for(lambda: _expiry(path, lease) >= before + 40)
    # Exiting the block released the lease without "stale workflow lease".
    assert len(calls) >= 3
    assert all(ttl >= 120 for ttl in calls)


def test_stale_lease_stops_heartbeat_cleanly(leased, monkeypatch):
    db, lease, _now, _path = leased
    calls = []
    unhandled = []
    monkeypatch.setattr(threading, "excepthook", lambda args: unhandled.append(args))

    def stale_renew(lease, ttl):
        calls.append(ttl)
        raise WorkflowError("stale workflow lease")

    monkeypatch.setattr(db, "renew", stale_renew)
    with worker.heartbeat(db, lease, interval=0.01):
        assert _wait_for(lambda: len(calls) >= 1)
        (hb,) = RecordingThread.created
        assert _wait_for(lambda: not hb.is_alive())
        time.sleep(0.05)
        assert len(calls) == 1  # stopped, did not keep retrying a lost lease
    assert unhandled == []


def test_worker_renews_lease_with_long_ttl(leased):
    db, lease, _now, _path = leased
    assert worker.LEASE_TTL >= 120
    assert worker.HEARTBEAT_INTERVAL < worker.LEASE_TTL / 2
    seen = []
    real_renew = db.renew

    def spy(lease, ttl):
        seen.append(ttl)
        return real_renew(lease, ttl)

    db.renew = spy
    with worker.heartbeat(db, lease, interval=0.01):
        assert _wait_for(lambda: len(seen) >= 1)
    assert seen and all(ttl == worker.LEASE_TTL for ttl in seen)


def test_work_claims_with_long_ttl(tmp_path, monkeypatch):
    db = WorkflowStore(tmp_path / "autopilot.db")
    run = db.start("series", ["ep01"], config={})
    ttls = []
    real_claim = db.claim

    def spy_claim(thread_id, owner, *, ttl):
        ttls.append(ttl)
        return real_claim(thread_id, owner, ttl=ttl)

    monkeypatch.setattr(db, "claim", spy_claim)
    monkeypatch.setattr(worker, "step", lambda *args, **kwargs: None)
    # The stubbed step leaves the job queued, so work() stops after its bounded rounds.
    with pytest.raises(WorkflowError, match="inputs keep changing"):
        worker.work(db, run, object(), object())
    assert ttls and all(ttl == worker.LEASE_TTL and ttl >= 120 for ttl in ttls)
