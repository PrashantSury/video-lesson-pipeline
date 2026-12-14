import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier

import pytest

from vlp.orchestrator.checkpoints import WorkflowBusy, WorkflowError, WorkflowStore


@pytest.fixture
def path(tmp_path):
    return tmp_path / "output" / "autopilot.db"


def test_order_and_identity_survive_reopening(path):
    store = WorkflowStore(path)
    run = store.start("math", ["b", "a"], config={"token": "private-token"})
    other = store.start("english", ["a"], config={})
    assert run != other
    rows = WorkflowStore(path).jobs(run)
    assert [r["episode"] for r in rows] == ["b", "a"]
    assert len({r["thread_id"] for r in rows + store.jobs(other)}) == 3
    assert all(r["status"] == "queued" and r["stage"] == "reconcile" for r in rows)
    assert b"private-token" not in path.read_bytes()
    with pytest.raises(WorkflowError, match="unknown"):
        store.jobs("missing")


@pytest.mark.parametrize("episodes", [[], ["a", "a"], [" "], "abc"])
def test_invalid_selection(path, episodes):
    with pytest.raises(ValueError):
        WorkflowStore(path).start("math", episodes, config={})


def test_overlapping_start_is_atomic(path):
    store = WorkflowStore(path)
    run = store.start("math", ["a"], config={})
    with pytest.raises(WorkflowBusy, match=run):
        store.start("math", ["b", "a"], config={"different": True})
    store.start("math", ["b"], config={})
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT count(*) FROM runs").fetchone()[0] == 2


def test_concurrent_start_only_one_wins(path):
    store = WorkflowStore(path)
    barrier = Barrier(2)

    def start():
        barrier.wait(timeout=5)
        try:
            return store.start("math", ["a"], config={})
        except WorkflowBusy:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        tasks = [pool.submit(start) for _ in range(2)]
    assert sum(bool(task.result()) for task in tasks) == 1


def test_lease_expiry_and_stale_release(path):
    now = 10.0
    first = WorkflowStore(path, clock=lambda: now)
    second = WorkflowStore(path, clock=lambda: now)
    thread = first.jobs(first.start("math", ["a"], config={}))[0]["thread_id"]
    old = first.claim(thread, "one", ttl=10)
    with pytest.raises(WorkflowBusy):
        second.claim(thread, "two", ttl=10)
    now = 20
    replacement = second.claim(thread, "two", ttl=10)
    assert replacement.generation > old.generation
    with pytest.raises(WorkflowError, match="stale"):
        first.release(old)
    with pytest.raises(WorkflowBusy):
        first.claim(thread, "one", ttl=5)
    second.release(replacement)
    newer = second.claim(thread, "two", ttl=10)
    with pytest.raises(WorkflowError, match="stale"):
        second.release(replacement)
    second.release(newer)


def test_locked_db_allows_reads_and_recovers(path):
    store = WorkflowStore(path, timeout=0)
    run = store.start("math", ["a"], config={})
    with closing(sqlite3.connect(path)) as db:
        db.execute("BEGIN IMMEDIATE")
        assert store.jobs(run)[0]["episode"] == "a"
        with pytest.raises(WorkflowBusy, match="database busy"):
            store.start("math", ["b"], config={})
    store.start("math", ["b"], config={})


def test_upgrade_preserves_queued_jobs(path):
    store = WorkflowStore(path)
    run = store.start("math", ["a"], config={})
    thread = store.jobs(run)[0]["thread_id"]
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DROP TABLE leases")
        db.execute("DROP TABLE notices")
        db.execute("DROP TABLE attempts")
        db.execute("DROP TABLE events")
        db.execute("DROP TABLE controls")
        db.execute("ALTER TABLE runs DROP COLUMN resume_requested")
        db.execute("ALTER TABLE runs DROP COLUMN summary_utc")
        db.execute("ALTER TABLE jobs DROP COLUMN updated_utc")
        db.execute("ALTER TABLE runs DROP COLUMN tts")
        db.execute("DELETE FROM migrations WHERE version>=2")
    upgraded = WorkflowStore(path)
    assert upgraded.jobs(run)[0]["thread_id"] == thread
    upgraded.release(upgraded.claim(thread, "worker", ttl=30))


def test_refuse_newer_schema(path):
    WorkflowStore(path)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("INSERT INTO migrations VALUES (6, 1)")
    with pytest.raises(WorkflowError, match="unsupported"):
        WorkflowStore(path)
