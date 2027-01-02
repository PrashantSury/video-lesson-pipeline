"""Loopback-only account portal. Only the trusted founder may use legacy controls."""

from __future__ import annotations

import json
import math
import secrets
import sqlite3
import subprocess
from html import escape
from http.cookies import SimpleCookie
from typing import Any
from urllib.parse import parse_qs, urlsplit

from filelock import FileLock

from vlp.access import ROLES, Access, allowed, event, require, validate_scope
from vlp.config import Project
from vlp.dashboard.media import IDENT, registered_episode
from vlp.dashboard.planner import Plan
from vlp.dashboard.publish import PublishError, eligibility
from vlp.delivery.chunks import ChunkError, media_duration
from vlp.orchestrator.checkpoints import WorkflowStore


def settle(db: sqlite3.Connection, project: Project) -> None:
    runs = db.execute("SELECT DISTINCT run FROM jobs WHERE status='reserved' AND run IS NOT NULL").fetchall()
    for row in runs:
        for job in WorkflowStore(project.output_dir / "autopilot.db").jobs(row[0]):
            state = job["status"]
            if state not in ("ready_for_review", "failed", "needs_input"):
                continue
            status = "completed" if state == "ready_for_review" else "released"
            credits = 1
            if status == "completed":
                selected = db.execute(
                    "SELECT series FROM jobs WHERE run=? AND episode=? AND status='reserved'", (row[0], job["episode"])
                ).fetchone()
                if not selected:
                    continue
                try:
                    entry = registered_episode(project, selected[0], job["episode"], "final.mp4")
                    if entry is None:
                        continue
                    credits = max(1, math.ceil(media_duration(entry[0]) / 600))
                except (ChunkError, OSError, ValueError, subprocess.TimeoutExpired):
                    continue
            db.execute(
                "UPDATE jobs SET status=?,credits=? WHERE run=? AND episode=? AND status='reserved'",
                (status, credits, row[0], job["episode"]),
            )


def generate(db: sqlite3.Connection, access: Access, project: Project, user: sqlite3.Row, fields: dict[str, str]) -> str:
    from vlp.dashboard.app import command

    key = fields["series"]
    selected = fields["episodes"].split(",")
    require(IDENT.fullmatch(key) and all(IDENT.fullmatch(ep) for ep in selected))
    access.reserve(db, user, key, selected, fields["request"])
    project.output_dir.mkdir(parents=True, exist_ok=True)
    with FileLock(str(project.output_dir / "autopilot.db") + ".lock", timeout=0):
        plan = Plan(project, key)
        run = plan.change({"action": "run_selected", "episodes": json.dumps(selected), "rev": plan.rev, "voice": "edge"})
        require(run, "No ready lessons")
        skipped = {item["episode"] for item in plan.skipped}
        for ep in selected:
            db.execute(
                "UPDATE jobs SET run=?,status=? WHERE series=? AND episode=? AND status='reserved'",
                (run, "released" if ep in skipped else "reserved", key, ep),
            )
    try:
        subprocess.Popen(command(project.root, "resume", str(run), plan.redo), cwd=project.root, stdin=subprocess.DEVNULL)
    except OSError:
        WorkflowStore(plan.db).control(run, pause=True)
        db.execute("UPDATE jobs SET status='released' WHERE run=?", (run,))
        event(db, user["email"], "worker start failed", run)
        return "The worker could not start. Credits released. Ask the operator to inspect run " + run
    return "Production queued. Refresh to check results."


def manage(db: sqlite3.Connection, access: Access, project: Project, user: sqlite3.Row, f: dict[str, str]) -> str:
    action = f["action"]
    actor = user["email"]
    if action == "logout":
        db.execute("DELETE FROM sessions WHERE email=?", (actor,))
        event(db, actor, "logout")
        return "Signed out on all devices."
    if action == "password":
        access.change_password(db, user, f["current"], f["new"])
        return "Password changed. Sign in again."
    if action == "generate":
        return generate(db, access, project, user, f)
    if action == "resume":
        from vlp.dashboard.app import command

        run = f["run"]
        require(IDENT.fullmatch(run) and user["role"] in ("owner", "admin", "creator"))
        jobs = db.execute("SELECT actor,series FROM jobs WHERE run=? AND status='reserved'", (run,)).fetchall()
        require(jobs and all(job["actor"] == actor and allowed(user, job["series"], project) for job in jobs))
        workflow = WorkflowStore(project.output_dir / "autopilot.db")
        with FileLock(str(workflow.path) + ".lock", timeout=0):
            require(any(job["status"] in ("paused", "queued", "retry_wait") for job in workflow.jobs(run)))
        subprocess.Popen(command(project.root, "resume", run, []), cwd=project.root, stdin=subprocess.DEVNULL)
        event(db, actor, "resume", run)
        return "The worker will resume outstanding lessons using the existing reservation."
    if action in ("add", "edit_topic"):
        key, ep = f["series"], f["episode"]
        require(user["role"] in ("owner", "admin", "creator") and allowed(user, key, project))
        require(IDENT.fullmatch(key) and IDENT.fullmatch(ep))
        project.output_dir.mkdir(parents=True, exist_ok=True)
        with FileLock(str(project.output_dir / "autopilot.db") + ".lock", timeout=0):
            plan = Plan(project, key)
            require(plan.rev == f["rev"], "The series changed. Refresh the page first.")
            plan.change({"rev": plan.rev, "action": action, "episode": ep, "topic": f["topic"]})
        event(db, actor, action, key + "/" + ep)
        return "Lesson topic saved."
    if action == "comment":
        require(user["role"] in ("owner", "reviewer", "admin") and allowed(user, f["series"], project))
        require(IDENT.fullmatch(f["episode"]) and IDENT.fullmatch(f["series"]))
        project.series(f["series"]).episode(f["episode"])
        event(db, actor, "review", f["series"] + "/" + f["episode"] + " " + f["note"][:1000])
        return "Review recorded."
    require(user["role"] in ("admin", "owner"))
    email = f["email"].lower().strip()
    if action == "invite":
        code, secret = access.invite(db, user, email, f["role"], f["scope"], int(f["month"]), int(f["day"]))
        return f"Deliver privately within 24 hours. Invitation {code} • Authenticator setup key {secret}"
    require(user["role"] == "owner" and email != actor)
    require(db.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone())
    if action == "update":
        require(f["role"] in ROLES and 0 <= int(f["month"]) <= 1000000 and 0 <= int(f["day"]) <= 1000000)
        validate_scope(f["scope"])
        old = db.execute("SELECT role FROM users WHERE email=?", (email,)).fetchone()[0]
        require((old == "viewer") == (f["role"] == "viewer"), "Seat class cannot change")
        db.execute(
            "UPDATE users SET role=?,scope=?,monthly=?,daily=? WHERE email=?",
            (f["role"], f["scope"], int(f["month"]), int(f["day"]), email),
        )
    else:
        require(action in ("suspend", "restore"))
        previous = db.execute("SELECT active,role FROM users WHERE email=?", (email,)).fetchone()
        if action == "restore" and not previous["active"]:
            access.check_seat(db, previous["role"])
        db.execute("UPDATE users SET active=? WHERE email=?", (action == "restore", email))
    db.execute("DELETE FROM sessions WHERE email=?", (email,))
    event(db, actor, action, email)
    return "Account updated."


def page(db: sqlite3.Connection, user: sqlite3.Row | None, project: Project) -> str:
    if user is None:
        return """<h2>Sign in</h2><form method=post action=/account>
        <label>Email <input type=email name=email required></label>
        <label>Password <input type=password name=password required></label>
        <label>Authenticator code <input name=otp inputmode=numeric required></label>
        <label>Invitation code (first login only) <input name=code></label>
        <p>On your first visit, choose a password of at least 15 characters.</p>
        <button name=action value=login>Sign in</button></form>"""
    role = user["role"]
    email = user["email"]
    settings = db.execute("SELECT * FROM settings").fetchone()
    plan = settings["plan"]
    body = f"<h2>{escape(email)} · {role} · {plan}</h2>"
    body += "<form method=post action=/account><button name=action value=logout>Sign out everywhere</button></form>"
    body += """<details><summary>Change password</summary><form method=post action=/account>
    <input name=current type=password autocomplete=current-password placeholder="Current password" required>
    <input name=new type=password minlength=15 maxlength=256 autocomplete=new-password placeholder="New password" required>
    <button name=action value=password>Change and sign out</button></form></details>"""
    for label, actor, limit in [("Workspace", None, settings["monthly"]), ("Personal", email, user["monthly"])]:
        totals = db.execute(
            """SELECT coalesce(sum(credits) FILTER (WHERE status='completed'),0),count(*) FILTER (WHERE status='reserved')
              FROM jobs WHERE (actor=? OR ? IS NULL) AND created>=unixepoch('now','start of month')""",
            (actor, actor),
        ).fetchone()
        remaining = str(max(0, limit - sum(totals))) if limit else ("shared" if actor else "unlimited")
        body += f"<p>{label} this month (UTC) | {totals[0]} completed | {totals[1]} reserved | {remaining} remaining</p>"
    if role == "owner" and plan == "founder":
        body += '<p><a href="/ui/">Open production Dashboard</a></p>'
    if role in ("owner", "admin", "creator"):
        body += f"""<h2>Generate lessons</h2><p>One credit per started 10 minutes of finished video.</p>
        <form method=post action=/account>
        <input type=hidden name=request value="{secrets.token_hex(20)}">
        <label>Series <input name=series required></label>
        <label>Episode IDs separated by commas <input name=episodes required></label>
        <button name=action value=generate>Generate with configured voice</button></form>"""
    if role in ("owner", "publisher"):
        body += """<h2>Publish approved videos</h2><form method=post action=/account>
        <input name=series placeholder=Series required><input name=episodes placeholder="Episode IDs" required>
        <select name=privacy><option>private</option><option>unlisted</option></select>
        <button name=action value=preview>Preview upload</button></form>"""
    if role in ("owner", "admin", "reviewer"):
        body += """<form method=post action=/account><input name=series placeholder=Series required>
        <input name=episode placeholder=Episode required><input name=note placeholder="Review comment" required>
        <button name=action value=comment>Record review</button></form>"""
    if role in ("owner", "admin"):
        body += f"<p>Team seats {settings['team'] or 'unlimited'} | Viewer seats "
        body += f"{'unlimited' if plan == 'founder' else settings['viewers']} | Batch size {settings['batch']}</p>"
        choices = (
            ("creator", "viewer", "reviewer", "publisher", "admin") if role == "owner" else ("creator", "viewer", "reviewer")
        )
        options = "".join(f"<option>{r}</option>" for r in choices)
        body += f"""<h2>Team</h2><form method=post action=/account>
        <input name=email type=email placeholder=Email required><select name=role>{options}</select>
        <label>Series IDs, exam/class/paper/subject/language or * <input name=scope></label>
        <label>Monthly <input type=number min=0 name=month value=0></label>
        <label>Daily <input type=number min=0 name=day value=0></label>
        <p>Zero uses the workspace limit.</p><button name=action value=invite>Invite</button>"""
        if role == "owner":
            body += "".join(f"<button name=action value={a}>{a.title()}</button>" for a in ("update", "suspend", "restore"))
        body += "</form>"
        body += """<div style="overflow:auto"><table><thead><tr><th>Member</th><th>Role</th><th>Access</th>
        <th>Monthly</th><th>Daily</th><th>Used</th><th>Reserved</th><th>Status</th></tr></thead><tbody>"""
        for row in db.execute("""
            SELECT email,role,scope,monthly,daily,
            coalesce(sum(credits) FILTER (WHERE status='completed'),0) AS used,
            count(*) FILTER (WHERE status='reserved') AS pending,
            CASE WHEN active=0 THEN 'Suspended' WHEN password IS NOT NULL THEN 'Active'
              WHEN expires<=unixepoch() THEN 'Expired invite' ELSE 'Invited' END AS membership
            FROM users LEFT JOIN jobs ON actor=email AND created>=unixepoch('now','start of month')
            GROUP BY email ORDER BY email"""):
            if user["scope"] != "*" and not set(row["scope"].split(",")) <= set(user["scope"].split(",")):
                continue
            body += "<tr>" + "".join("<td>" + escape(str(value)) + "</td>" for value in row) + "</tr>"
        body += "</tbody></table></div>"
    body += "<h2>Series and video library</h2>"
    for path in sorted((project.root / "content" / "series").glob("*.yaml")):
        key = path.stem
        if path.is_symlink() or not IDENT.fullmatch(key) or not allowed(user, key, project):
            continue
        body += f"<details><summary>{key}</summary>"
        try:
            series = project.series(key)
        except (ValueError, OSError):
            body += "Series unavailable</details>"
            continue
        if role in ("owner", "admin", "creator"):
            body += f"""<form method=post action=/account>
            <input type=hidden name=series value="{key}">
            <button name=action value=topics>Manage topics</button></form>"""
        for ep in series.data.get("episodes", []):
            name = str(ep["id"])
            if not IDENT.fullmatch(name):
                continue
            title = escape(str(ep.get("topic") or ""))
            video = series.episode_dir(name) / "final.mp4"
            if role in ("viewer", "publisher"):
                if not video.is_file():
                    continue
                entry = registered_episode(project, key, name, "final.mp4")
                if not entry or entry[1].state not in ("approved", "uploaded"):
                    continue
            body += (
                f'<p><a href="/api/preview/{key}/{name}/final.mp4">{name}</a> {title}</p>'
                if video.is_file()
                else f"<p>{name} {title}</p>"
            )
            if role in ("owner", "admin", "creator", "reviewer") and video.is_file():
                body += f'<a href="/account/review/{key}/{name}">Review and QA</a>'
        body += "</details>"
    body += "<h2>Recent jobs</h2>"
    for pending in db.execute("SELECT DISTINCT run FROM jobs WHERE status='reserved' AND actor=?", (email,)):
        if pending[0] and IDENT.fullmatch(pending[0]):
            body += f"""<form method=post action=/account><input type=hidden name=run value="{pending[0]}">
            <button name=action value=resume>Resume interrupted batch {pending[0]}</button></form>"""
    for job in db.execute("SELECT series,episode,status FROM jobs WHERE actor=? ORDER BY rowid DESC LIMIT 50", (email,)):
        body += "<p>" + escape(" · ".join(job)) + "</p>"
    if role == "owner":
        body += "<h2>Activity</h2>"
        for entry in db.execute("SELECT datetime(at,'unixepoch'),actor,event,detail FROM audit ORDER BY rowid DESC LIMIT 100"):
            body += "<p>" + escape(" · ".join(entry)) + "</p>"
    return body


def review_page(project: Project, user: sqlite3.Row, key: str, episode: str) -> bytes:
    require(user["role"] in ("owner", "admin", "creator", "reviewer") and allowed(user, key, project))
    require(IDENT.fullmatch(key) and IDENT.fullmatch(episode))
    entry = registered_episode(project, key, episode, "final.mp4")
    require(entry)
    assert entry is not None
    directory = entry[0].parent
    body = f'<h1>{key} / {episode}</h1><a href="/api/preview/{key}/{episode}/contact-sheet.png">Contact sheet</a>'
    for name in ("review.md", "qa.json"):
        path = directory / name
        if path.is_file() and path.resolve() == directory.resolve() / name:
            body += f"<h2>{name}</h2><pre>" + escape(path.read_text(encoding="utf8")) + "</pre>"
    return body.encode()


def intercept(h: Any, project: Project, protected: bool, publish: bool) -> bool:
    access = Access(project.root)
    if not protected and not access.enabled():
        return False
    try:
        require(h.valid_host())
        path = urlsplit(h.path).path
        cookie = SimpleCookie()
        cookie.load(h.headers.get("Cookie", ""))
        name = f"vlp_session_{h.server.server_port}"
        token = cookie[name].value if name in cookie else ""
        post = h.command == "POST"
        fields: dict[str, str] = {}
        if post and path == "/account":
            require(h.headers.get_all("Origin") == [f"http://127.0.0.1:{h.server.server_port}"])
            require(h.headers.get_content_type() == "application/x-www-form-urlencoded")
            length = int(h.headers.get("Content-Length", "0"))
            require(0 < length <= 8192)
            fields = {k: v[0] for k, v in parse_qs(h.rfile.read(length).decode(), keep_blank_values=True).items()}
            if fields["action"] == "login":
                token = access.login(fields["email"], fields["password"], fields["otp"], fields.get("code", ""))
                h.send_response(303)
                h.send_header("Set-Cookie", f"{name}={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=28800")
                h.send_header("Location", "/account")
                h.end_headers()
                return True
        with access.transaction() as db:
            user = access.identity(db, token)
            if path not in ("/account", "/"):
                require(user)
                assert user is not None
                if path.startswith("/account/review/") and not post:
                    _, _, _, key, episode = path.split("/")
                    review_html = review_page(project, user, key, episode)
                    h.send(200, "text/html; charset=utf-8", review_html)
                    return True
                if user["role"] == "owner" and db.execute("SELECT plan FROM settings").fetchone()[0] == "founder":
                    return False
                parts = path.split("/")
                require(not post and len(parts) == 6 and parts[1:3] == ["api", "preview"])
                key, ep, asset = parts[3:]
                require(allowed(user, key, project) and asset in ("final.mp4", "contact-sheet.png"))
                entry = registered_episode(project, key, ep, asset)
                require(entry and (user["role"] not in ("viewer", "publisher") or entry[1].state in ("approved", "uploaded")))
                return False
            message = ""
            if user and (not post or fields.get("action") in ("generate", "resume")):
                settle(db, project)
            if post:
                require(user and fields)
                assert user is not None
                if fields["action"] == "topics":
                    key = fields["series"]
                    require(
                        user["role"] in ("owner", "admin", "creator") and IDENT.fullmatch(key) and allowed(user, key, project)
                    )
                    plan = Plan(project, key)
                    form = f"""<h2>{key}</h2><form method=post action=/account>
                    <input type=hidden name=series value="{key}"><input type=hidden name=rev value="{plan.rev}">
                    <label>Episode ID <input name=episode required></label>
                    <label>Topic <input name=topic maxlength=200 required></label>
                    <button name=action value=add>Add lesson</button>
                    <button name=action value=edit_topic>Change topic</button></form>"""
                    h.send(200, "text/html; charset=utf-8", form.encode())
                    return True
                if fields["action"] in ("preview", "publish"):
                    require(publish and user["role"] in ("owner", "publisher"))
                    if fields["action"] == "preview":
                        key = fields["series"]
                        require(IDENT.fullmatch(key) and allowed(user, key, project))
                        report = eligibility(project, key, fields["episodes"].split(","), fields["privacy"])
                        require(report["eligible"] and not report["ineligible"])
                        result = h.publish_preview(report, None)
                        event(db, user["email"], "preview upload", key)
                        summary = escape(f"{key} / {fields['episodes']} / {fields['privacy']} / {report['channel']['handle']}")
                        form = f"""<h2>Confirm upload</h2><p>{summary}</p>
                        <form method=post action=/account><input type=hidden name=nonce value="{result["nonce"]}">
                        Type {escape(result["confirmation_phrase"])} <input name=confirmation required autocomplete=off>
                        <button name=action value=publish>Upload</button></form>"""
                        h.send(200, "text/html; charset=utf-8", form.encode())
                    else:
                        event(db, user["email"], "upload requested")
                        h.publish_control(
                            "/api/publish/start",
                            {"token": [""], "nonce": [fields["nonce"]], "confirmation": [fields["confirmation"]]},
                            user,
                        )
                    return True
                message = manage(db, access, project, user, fields)
            body = page(db, user, project) if not post else '<a href="/account">Return to account</a>'
        html = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
        <title>VLP · Workspace</title>
        <style>body{max-width:940px;margin:5vh auto;padding:20px;font:16px system-ui;color:#183452;background:#f4f8fc}
        form,details{background:white;padding:18px;border-radius:12px;margin:12px 0}
        table{width:100%;border-collapse:collapse;background:white}
        td,th{text-align:left;padding:10px;border-bottom:1px solid #ddd}
        input,button,select{padding:10px;margin:6px;border:1px solid #acc1d6;border-radius:6px}
        button{background:#075d63;color:white;cursor:pointer}label{display:inline-block}summary{cursor:pointer}
        a{color:#00696c}p{overflow-wrap:anywhere}</style><h1>VLP · Workspace</h1>"""
        h.send(200, "text/html; charset=utf-8", (html + escape(message) + body).encode())
    except (ValueError, KeyError, sqlite3.Error, OSError, RuntimeError, PublishError) as exc:
        if isinstance(exc, ValueError) and str(exc) in {
            "Daily or monthly video limit reached",
            "Seat limit reached",
            "Invalid batch size or duplicate lesson",
            "The series changed. Refresh the page first.",
            "Invalid series or curriculum scope",
            "Invalid quota",
            "Enter a valid email",
            "Seat class cannot change",
            "Invalid credentials or locked account",
        }:
            h.send(
                403 if str(exc).startswith("Invalid credentials") else 409,
                "text/html",
                (escape(str(exc)) + ' <a href="/account">Return</a>').encode(),
            )
            return True
        h.send(
            403,
            "text/html",
            b'Access denied or request unavailable. Check credentials, scope and limits. <a href="/account">Return</a>',
        )
    return True
