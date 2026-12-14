import pytest

from vlp.orchestrator.checkpoints import WorkflowError, WorkflowStore


@pytest.fixture
def queue(tmp_path):
    clock = [100.0]
    db = WorkflowStore(tmp_path / "worker.db", clock=lambda: clock[0])
    run = db.start("demo", ["a"], config={})
    return db, run, db.jobs(run)[0]["thread_id"], clock


def test_retry_restart_pause_and_budget(queue):
    db, run, thread, clock = queue
    for delay in (30, 60, None):
        lease = db.claim(thread, "worker", ttl=10)
        assert db.record(lease, "qa", "v1", "running", None)
        db.record(lease, "qa", "v1", "needs_input", "TIMEOUT")
        db.release(lease)
        db = WorkflowStore(db.path, clock=lambda: clock[0])
        if delay:
            assert db.jobs(run)[0]["next_utc"] == clock[0] + delay
            db.control(run, pause=True)
            db.control(run, pause=False)
            db.wake(run)
            with pytest.raises(WorkflowError):
                db.claim(thread, "early", ttl=10)
            clock[0] += delay
            db.wake(run)
    assert db.jobs(run)[0]["status"] == "needs_input"
    db.control(run, pause=False)
    lease = db.claim(thread, "worker", ttl=10)
    assert not db.record(lease, "qa", "v1", "running", None)
    assert db.record(lease, "qa", "v2", "running", None)


@pytest.mark.parametrize(
    ("code", "delay", "provider", "expected"),
    [
        ("QUOTA", None, "silent", None),
        ("QUOTA", 180, "silent", 280),
        ("TRANSIENT", 50, "silent", 150),
        ("TIMEOUT", None, "edge", None),
        ("CANCELLED", None, "silent", None),
    ],
)
def test_delays(queue, code, delay, provider, expected):
    db, run, thread, _ = queue
    lease = db.claim(thread, "worker", ttl=10)
    db.record(lease, "render", "v1", "running", None, provider)
    db.record(lease, "render", "v1", "paused" if code == "CANCELLED" else "needs_input", code, provider, delay)
    assert db.jobs(run)[0]["next_utc"] == expected
