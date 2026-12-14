"""An explicitly started, single-run private Telegram monitor."""

import argparse
import http.client
import json
import os
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from threading import Thread
from typing import Any

from filelock import FileLock, Timeout

from vlp.config import ConfigError, Project
from vlp.notifications.events import PROVIDERS, STAGES, STATUSES, safe, safe_code
from vlp.orchestrator.checkpoints import WorkflowStore


class Offline(Exception):
    def __init__(self, delay: int = 30):
        self.delay = delay
        super().__init__("Telegram unavailable")


@dataclass(frozen=True)
class Bot:
    token: str = field(repr=False)
    user: int
    chat: int

    @classmethod
    def configured(cls) -> "Bot":
        if os.getenv("VLP_TELEGRAM_ENABLED") != "1":
            raise ConfigError("Telegram disabled. See docs/autopilot/TELEGRAM.md")
        token = os.getenv("VLP_TELEGRAM_TOKEN", "")
        user = os.getenv("VLP_TELEGRAM_USER_ID", "")
        chat = os.getenv("VLP_TELEGRAM_CHAT_ID", "")
        if (
            not re.fullmatch(r"[1-9][0-9]{0,15}:[A-Za-z0-9_-]{20,128}", token)
            or not re.fullmatch(r"[1-9][0-9]{0,15}", user)
            or user != chat
        ):
            raise ConfigError("Set a bot token and matching numeric private user and chat IDs")
        return cls(token, int(user), int(chat))

    def call(self, method: str, **data: Any) -> Any:
        conn = http.client.HTTPSConnection("api.telegram.org", timeout=12)
        try:
            conn.request("POST", f"/bot{self.token}/{method}", json.dumps(data), {"Content-Type": "application/json"})
            response = conn.getresponse()
            if response.status in (400, 401, 403, 404):
                raise ConfigError("Telegram access denied. Check credentials and private chat.")
            if response.status == 409:
                raise ConfigError("Telegram polling conflict. Check for another poller or webhook.")
            body = json.loads(response.read(2_000_000))
            if not isinstance(body, dict):
                raise Offline()
            if body.get("ok") is not True:
                if body.get("error_code") in (401, 403, 404):
                    raise ConfigError("Telegram access denied. Check credentials and private chat.")
                delay = (body.get("parameters") or {}).get("retry_after")
                raise Offline(delay if type(delay) is int and delay > 0 else 30)
            return body["result"]
        except ConfigError:
            raise
        except (OSError, http.client.HTTPException, ValueError, KeyError, AttributeError):
            raise Offline() from None
        finally:
            conn.close()

    def send(self, text: str) -> None:
        self.call("sendMessage", chat_id=self.chat, text=text[:4000], protect_content=True)


def describe(store: WorkflowStore, run: str, command: str = "summary") -> str:
    jobs = store.jobs(run)
    counts = Counter(safe(j["status"], STATUSES) for j in jobs)
    lines = [
        f"Run {run[:8]}" + (" • paused" if store.run(run)["pause_requested"] else ""),
        ", ".join(f"{k} {v}" for k, v in sorted(counts.items())),
    ]
    filters = {
        "running": {"running"},
        "failed": {"failed", "needs_input"},
        "pending": {"queued", "paused", "retry_wait", "needs_input"},
        "status": STATUSES,
    }
    if command == "providers":
        providers = Counter(safe(j["provider"], PROVIDERS) for j in jobs if j["provider"])
        lines.append("Last recorded providers " + (", ".join(f"{k} {v}" for k, v in providers.items()) or "none"))
        lines.append("Render " + safe(store.run(run)["tts"] or "silent", PROVIDERS))
    for job in jobs:
        if job["status"] in filters.get(command, set()):
            code = " " + safe_code(job["error_code"]) if job["error_code"] else ""
            lines.append(f"ep{job['position'] + 1:03} {job['status']} {safe(job['stage'], STAGES)}{code}")
    return "\n".join(lines)[:4000]


def deliver(store: WorkflowStore, run: str, bot: Bot, interval: int) -> None:
    now = store.clock()
    with store._transaction(write=False) as db:
        rows = db.execute(
            """SELECT rowid,* FROM events WHERE run_id=? AND delivered_utc IS NULL
                           ORDER BY rowid""",
            (run,),
        ).fetchall()
        batch = db.execute("SELECT * FROM runs WHERE run_id=?", (run,)).fetchone()
    if any(row["next_utc"] > now for row in rows):
        return
    urgent = [r for r in rows if r["type"] in ("needs_input", "failed", "ready_for_review", "batch_summary", "batch_started")]
    if not urgent and now - (batch["summary_utc"] or batch["created_utc"]) < interval:
        return
    if not rows and not any(j["status"] in ("queued", "running", "retry_wait") for j in store.jobs(run)):
        return
    lines = [describe(store, run)]
    for row in urgent:
        event = json.loads(row["safe_payload"])
        if "episode" in event:
            line = " ".join(event.get(k, "") for k in ("episode", "type", "stage", "code")).strip()
            if len("\n".join([*lines, line])) > 4000:
                rows = [r for r in rows if r["rowid"] < row["rowid"]]
                break
            lines.append(line)
    try:
        bot.send("\n".join(lines))
    except Offline as exc:
        with store._transaction() as db:
            db.executemany("UPDATE events SET next_utc=? WHERE event_id=?", [(now + exc.delay, r["event_id"]) for r in rows])
        raise
    with store._transaction() as db:
        db.executemany("UPDATE events SET delivered_utc=? WHERE event_id=?", [(now, r["event_id"]) for r in rows])
        db.execute("UPDATE runs SET summary_utc=? WHERE run_id=?", (now, run))


def handle(store: WorkflowStore, run: str, bot: Bot, update: dict[str, Any]) -> str | None:
    msg = update.get("message")
    if not isinstance(msg, dict) or set(update) != {"update_id", "message"}:
        return None
    sender, chat = msg.get("from"), msg.get("chat")
    if not isinstance(sender, dict) or not isinstance(chat, dict):
        return None
    uid, date, text = update["update_id"], msg.get("date"), msg.get("text")
    now = store.clock()
    if (
        type(uid) is not int
        or not 0 <= uid < 2**63
        or type(date) is not int
        or not 0 <= now - date <= 120
        or type(sender.get("id")) is not int
        or sender["id"] != bot.user
        or sender.get("is_bot") is not False
        or type(chat.get("id")) is not int
        or chat["id"] != bot.chat
        or chat.get("type") != "private"
        or any(k.startswith("forward_") or k in ("sender_chat", "via_bot", "edit_date", "business_connection_id") for k in msg)
        or not isinstance(text, str)
    ):
        return None
    if text in ("/status", "/running", "/pending", "/failed", "/providers", "/summary"):
        command = text[1:]
    elif text in (f"/pause {run[:8]}", f"/resume {run[:8]}"):
        command = text.split()[0][1:]
    else:
        return None
    with store._transaction() as db:
        if not db.execute(
            "INSERT OR IGNORE INTO controls VALUES(?,?,?,?)", (int(bot.token.split(":")[0]), uid, run, now)
        ).rowcount:
            return None
        if command == "pause":
            db.execute("UPDATE runs SET pause_requested=1,resume_requested=0 WHERE run_id=?", (run,))
            db.execute("UPDATE jobs SET status='paused' WHERE run_id=? AND status IN ('queued','retry_wait')", (run,))
            return "Pause requested at the next stage boundary."
        if command == "resume":
            changed = db.execute("UPDATE runs SET resume_requested=? WHERE run_id=? AND pause_requested=1", (date + 120, run))
            return "Resume requested. Review requirements remain." if changed.rowcount else "Run is not paused."
    return describe(store, run, command)


def resume(project: Project, run: str) -> None:
    from vlp.orchestrator.worker import dispatch

    try:
        dispatch(project, argparse.Namespace(action="resume", run=run, dry_run=False, remote=True))
    except Exception:
        print("Remote resume unavailable. Check the local worker and run status.")


def monitor(project: Project, store: WorkflowStore, run: str, minutes: int, test: bool) -> None:
    bot = Bot.configured()
    store.run(run)
    if not 1 <= minutes <= 1440:
        raise ConfigError("Choose an interval between 1 and 1440 minutes")
    try:
        chat = bot.call("getChat", chat_id=bot.chat)
        if not isinstance(chat, dict) or chat.get("id") != bot.chat or chat.get("type") != "private":
            raise ConfigError("Private chat check failed")
        if test:
            bot.send("VLP private monitor test. No production data included.")
            return
    except Offline:
        raise ConfigError("Telegram unavailable. Retry setup later.") from None
    try:
        with FileLock(str(store.path) + ".telegram.lock", timeout=0):
            poll(project, store, run, bot, minutes * 60)
    except Timeout:
        raise ConfigError("Telegram monitor already running") from None


def poll(project: Project, store: WorkflowStore, run: str, bot: Bot, interval: int) -> None:
    offset = 0
    thread = None
    while True:
        if store.run(run)["resume_requested"] > store.clock() and (not thread or not thread.is_alive()):
            thread = Thread(target=resume, args=(project, run))
            thread.start()
        try:
            deliver(store, run, bot, interval)
            updates = bot.call("getUpdates", offset=offset, timeout=4, allowed_updates=["message"])
            if not isinstance(updates, list):
                raise Offline()
            for update in updates:
                if not isinstance(update, dict) or type(update.get("update_id")) is not int:
                    continue
                reply = handle(store, run, bot, update)
                offset = max(offset, update["update_id"] + 1)
                if reply:
                    bot.send(reply)
        except Offline as exc:
            time.sleep(exc.delay)
