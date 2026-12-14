import json

import pytest

from vlp.notifications import events
from vlp.orchestrator.checkpoints import WorkflowStore


def test_atomic_redacted_replay(tmp_path, monkeypatch):
    db = WorkflowStore(tmp_path / "jobs.db")
    run = db.start("secret/path", ["private-name"], config={})
    lease = db.claim(db.jobs(run)[0]["thread_id"], "owner", ttl=60)
    with monkeypatch.context() as m:
        m.setattr(events, "transition", lambda *args: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            db.record(lease, "qa", "hash", "running", None)
    assert db.jobs(run)[0]["sequence"] == 0
    db.record(lease, "render", "hash", "running", None, "silent")
    db.record(lease, "render", "hash", "queued", None, "silent")
    db.record(lease, "private-stage", "hash", "needs_input", "private-error", "private-provider")
    db.record(lease, "private-stage", "hash", "needs_input", "private-error", "private-provider")
    with WorkflowStore(db.path)._transaction() as conn:
        events.append(conn, run, "batch_started", 100)
        rows = conn.execute("SELECT safe_payload FROM events WHERE delivered_utc IS NULL ORDER BY rowid").fetchall()
    payloads = [json.loads(r[0]) for r in rows]
    assert [p["type"] for p in payloads] == [
        "batch_started",
        "provider_changed",
        "progress",
        "stage_completed",
        "needs_input",
        "batch_summary",
    ]
    assert "private" not in str(payloads) and "secret" not in str(payloads)
    assert "episode" not in payloads[0]
    assert len({p["event_id"] for p in payloads}) == len(rows)
