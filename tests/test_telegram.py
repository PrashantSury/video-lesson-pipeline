import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from vlp.cli import main
from vlp.config import ConfigError
from vlp.notifications import telegram as tg
from vlp.orchestrator.checkpoints import WorkflowStore


@pytest.fixture
def env(tmp_path, monkeypatch):
    now = [1000.0]
    store = WorkflowStore(tmp_path / "worker.db", clock=lambda: now[0])
    run = store.start("private/path", ["private-episode", "private-two"], config={"tts": "silent"})
    monkeypatch.setenv("VLP_TELEGRAM_ENABLED", "1")
    monkeypatch.setenv("VLP_TELEGRAM_TOKEN", "12345:" + "x" * 30)
    for key in ("USER", "CHAT"):
        monkeypatch.setenv(f"VLP_TELEGRAM_{key}_ID", "42")
    monkeypatch.setattr(tg.http.client, "HTTPSConnection", lambda *a, **kw: pytest.fail("live network"))
    return store, run, tg.Bot.configured(), now


def message(text, uid=1):
    return {
        "update_id": uid,
        "message": {"date": 1000, "from": {"id": 42, "is_bot": False}, "chat": {"type": "private", "id": 42}, "text": text},
    }


@pytest.mark.parametrize(
    "change",
    [
        {"from": {"id": 43, "is_bot": False}},
        {"from": {"id": 42, "is_bot": True}},
        {"chat": {"id": 43, "type": "private"}},
        {"chat": {"id": 42, "type": "group"}},
        {"date": 879},
        {"date": 1001},
        {"from": {"id": 42.0, "is_bot": False}},
        {"forward_origin": {}},
        {"via_bot": {}},
        {"edit_date": 1000},
        {"text": "/approve"},
        {"text": "/signoff"},
        {"text": "/upload"},
        {"text": "/pause other"},
        {"text": "/pause; echo hi"},
    ],
)
def test_reject(env, change):
    db, run, bot, _ = env
    update = message("/pause " + run[:8])
    update["message"].update(change)
    assert tg.handle(db, run, bot, update) is None
    assert not db.run(run)["pause_requested"]


def test_control_restart(env):
    db, run, bot, _ = env
    lease = db.claim(db.jobs(run)[0]["thread_id"], "test", ttl=10)
    db.record(lease, "review", "digest", "needs_input", "KEY_MISSING")
    db.release(lease)
    pause = message("/pause " + run[:8])
    assert tg.handle(db, run, bot, pause)
    db = WorkflowStore(db.path, clock=lambda: 1000.0)
    assert tg.handle(db, run, bot, pause) is None
    assert [j["status"] for j in db.jobs(run)] == ["needs_input", "paused"]
    assert tg.handle(db, run, bot, message("/resume " + run[:8], 2))
    assert db.control(run, pause=False, remote=True)
    assert not db.control(run, pause=False, remote=True)
    assert [j["status"] for j in db.jobs(run)] == ["needs_input", "queued"]
    assert db.jobs(run)[0]["error_code"] == "KEY_MISSING"
    assert tg.handle(db, run, bot, pause) is None
    assert not db.run(run)["pause_requested"]


def test_expiry_before_worker_lock(env):
    db, run, bot, clock = env
    db.control(run, pause=True)
    tg.handle(db, run, bot, message("/resume " + run[:8]))
    clock[0] += 121
    assert not db.control(run, pause=False, remote=True)
    assert db.run(run)["pause_requested"]


def test_remote_worker_preserves_reviews(env, project, monkeypatch):
    pytest.importorskip("langgraph.checkpoint.sqlite")
    from vlp.orchestrator import worker

    _, _, bot, _ = env
    db = WorkflowStore(project.output_dir / "autopilot.db")
    run = db.start("example", ["ex01", "ex02"], config={"tts": "silent"})
    lease = db.claim(db.jobs(run)[0]["thread_id"], "fake", ttl=60)
    db.record(lease, "preview", "hash", "ready_for_review", None)
    db.release(lease)
    db.control(run, pause=True)
    update = message("/resume " + run[:8])
    update["message"]["date"] = int(db.clock())
    assert tg.handle(db, run, bot, update)
    work = Mock()
    monkeypatch.setattr(worker, "work", work)
    tg.resume(project, run)
    work.assert_called_once()
    assert [j["status"] for j in db.jobs(run)] == ["ready_for_review", "queued"]


def test_poll_dispatch(env, project, monkeypatch):
    db, run, bot, _ = env
    call = Mock(side_effect=[[message("/pause " + run[:8])], KeyboardInterrupt])
    monkeypatch.setattr(tg.Bot, "call", call)
    send = Mock()
    monkeypatch.setattr(tg.Bot, "send", send)
    with pytest.raises(KeyboardInterrupt):
        tg.poll(project, db, run, bot, 60)
    assert db.run(run)["pause_requested"] and call.call_args.kwargs["offset"] == 2
    assert send.call_count == 2


@pytest.mark.parametrize("cmd", ["status", "running", "pending", "failed", "providers", "summary"])
def test_queries(env, cmd):
    db, run, bot, _ = env
    result = tg.handle(db, run, bot, message("/" + cmd))
    assert "queued 2" in result and "private" not in result and bot.token not in result


def test_delivery_offline_restart_immediate_and_periodic(env, monkeypatch):
    db, run, bot, now = env
    send = Mock(side_effect=tg.Offline(90))
    monkeypatch.setattr(tg.Bot, "send", send)
    with pytest.raises(tg.Offline):
        tg.deliver(db, run, bot, 60)
    db = WorkflowStore(db.path, clock=lambda: now[0])
    send.side_effect = None
    now[0] += 89
    tg.deliver(db, run, bot, 60)
    assert send.call_count == 1
    now[0] += 1
    tg.deliver(db, run, bot, 60)
    assert "queued 2" in send.call_args.args[0]
    lease = db.claim(db.jobs(run)[0]["thread_id"], "test", ttl=300)
    db.record(lease, "qa", "digest", "running", None)
    tg.deliver(db, run, bot, 60)
    assert send.call_count == 2
    now[0] += 60
    tg.deliver(db, run, bot, 60)
    assert "running 1" in send.call_args.args[0]
    db.record(lease, "qa", "digest", "needs_input", "QA_FAILED")
    tg.deliver(db, run, bot, 60)
    assert "QA_FAILED" in send.call_args.args[0] and "private" not in str(send.call_args_list)
    tg.deliver(db, run, bot, 60)
    assert send.call_count == 4


@pytest.mark.parametrize("status", [401, 403, 429, 500])
def test_transport_errors(env, monkeypatch, status):
    _, _, bot, _ = env
    response = Mock(status=status)
    response.read.return_value = json.dumps({"ok": False, "description": bot.token, "parameters": {"retry_after": 75}}).encode()
    conn = Mock()
    conn.getresponse.return_value = response
    monkeypatch.setattr(tg.http.client, "HTTPSConnection", Mock(return_value=conn))
    with pytest.raises(tg.Offline if status >= 429 else ConfigError) as error:
        bot.send("test")
    assert bot.token not in str(error.value) + repr(bot)
    if status == 429:
        assert error.value.delay == 75


def test_onboarding_disabled_and_private(env, project, monkeypatch):
    store = WorkflowStore(project.output_dir / "autopilot.db")
    run = store.start("example", ["ex01"], config={})
    args = ["--root", str(project.root), "autopilot", "telegram", "--run", run, "--test"]
    call = Mock(return_value={"id": 42, "type": "group"})
    monkeypatch.setattr(tg.Bot, "call", call)
    monkeypatch.setenv("VLP_TELEGRAM_ENABLED", "0")
    assert main(args) == 2
    call.assert_not_called()
    monkeypatch.setenv("VLP_TELEGRAM_ENABLED", "1")
    assert main(args) == 2
    assert call.call_count == 1
    call.return_value = {"id": 42, "type": "private"}
    assert main(args) == 0
    assert call.call_args.args == ("sendMessage",)
    assert run not in call.call_args.kwargs["text"]


def test_example_and_setup():
    root = Path(__file__).resolve().parents[1]
    config = (root / ".env.example").read_text("utf-8").splitlines()
    assert "VLP_TELEGRAM_ENABLED=0" in config
    assert "VLP_TELEGRAM_TOKEN=" in config
    guide = (root / "docs/autopilot/TELEGRAM.md").read_text("utf-8")
    for step in ("--test", "/pause", "/resume", "rotate", "disable", "VLP_TELEGRAM_CHAT_ID"):
        assert step in guide


def test_failed_query_redacts_unknown_codes(env):
    db, run, bot, _ = env
    lease = db.claim(db.jobs(run)[0]["thread_id"], "owner", ttl=30)
    db.record(lease, "qa", "digest", "failed", "private detail")
    answer = tg.handle(db, run, bot, message("/failed"))
    assert "UNKNOWN" in answer and "private" not in answer


def test_large_alert_backlog(env, monkeypatch):
    db, _, bot, _ = env
    run = db.start("test", [str(n) for n in range(150)], config={})
    for job in db.jobs(run):
        lease = db.claim(job["thread_id"], "test", ttl=30)
        db.record(lease, "review", "digest", "needs_input", "KEY_CONFLICT")
        db.release(lease)
    send = Mock()
    monkeypatch.setattr(tg.Bot, "send", send)
    for _ in range(3):
        tg.deliver(db, run, bot, 60)
    texts = [call.args[0] for call in send.call_args_list]
    assert all(len(t) <= 4000 for t in texts)
    assert sum(t.count("KEY_CONFLICT") for t in texts) == 150
