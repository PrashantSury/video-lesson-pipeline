"""A loopback-only dashboard for planning and batch monitoring. No upload or approval controls."""

import contextlib
import hmac
import json
import secrets
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from pathlib import Path
from typing import cast
from urllib.parse import parse_qs, quote, unquote, urlsplit
from zoneinfo import ZoneInfo

from filelock import FileLock, Timeout

from vlp.config import ConfigError, Project
from vlp.dashboard.artifacts import chunk_details, episode_details, human_review_summary, qa_details
from vlp.dashboard.media import serve_media
from vlp.dashboard.planner import Plan
from vlp.dashboard.snapshot import (
    IDENT,
    board_snapshot,
    event_snapshot,
    health_snapshot,
    preview,
    production,
    quota_snapshot,
    snapshot,
)
from vlp.orchestrator.checkpoints import WorkflowError, WorkflowStore

UI_FILES = {
    "/ui/index.html": "text/html",
    "/ui/css/base.css": "text/css",
    "/ui/css/themes.css": "text/css",
    "/ui/js/board.js": "text/javascript",
    "/ui/js/navigation.js": "text/javascript",
    "/ui/js/review.js": "text/javascript",
    "/ui/js/views.js": "text/javascript",
    "/ui/js/planner.js": "text/javascript",
    "/ui/js/app.js": "text/javascript",
    "/ui/js/theme.js": "text/javascript",
}


def page(data: dict, metrics: dict, token: str) -> bytes:
    def tag(value: object) -> str:
        return escape(str(value if value is not None else "—"))

    rows = []
    for row in data["jobs"]:
        episode = str(row["episode"])
        links = ""
        if IDENT.fullmatch(episode):
            base = "/preview/" + quote(episode)
            links = " · ".join(
                f'<a href="{base}/{name}?run={tag(data.get("run_id"))}">{label}</a>'
                for name, label in (("thumbnail.png", "PNG"), ("thumbnail.jpg", "JPG"),
                                    ("contact-sheet.png", "Slides"), ("review", "Review"))
            )
        status = "stale worker" if row["worker_stale"] else row["status"]
        values = (episode, row["stage"], status, row["attempt"], row["provider"], row["error_code"])
        rows.append("<tr>" + "".join(f"<td>{tag(value)}</td>" for value in values) + f"<td>{links}</td></tr>")
    buttons = ""
    if data.get("run_id"):
        buttons = "".join(
            f'<form method="post" action="/{action}?run={tag(data.get("run_id"))}">'
            f'<input type="hidden" name="token" value="{token}">'
            f'<button>{action.capitalize()} batch</button></form>' for action in ("pause", "resume")
        )
    stamp = datetime.fromtimestamp(data["last_update"], UTC).isoformat() if data.get("last_update") else None
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Video lesson queue</title>
<style>body{{font:1rem system-ui;max-width:65rem;margin:2rem auto;padding:0 1rem}} td,th{{padding:.5rem;text-align:left}}
section{{overflow:auto}} form{{display:inline-block;margin-right:.5rem}} button{{padding:.45rem}}</style>
<a href="/ui/#planner">Lesson planner</a><h1>Video lesson queue</h1><p>{tag(data.get("run_id"))} · {tag(data["state"])}</p>
<p>Last update: {tag(stamp)}. Template and silent audio are local.
External providers not checked.</p>
<p>Today: {metrics["ready_for_review"]} ready, {metrics["needs_input"]} need input, {metrics["failed"]} failed,
{metrics["retry_scheduled"]} retried. Batch event span: {tag(metrics["elapsed_seconds"])} seconds. Provider usage unavailable.</p>
{buttons} <a href="/?run={tag(data.get("run_id"))}">Refresh</a>
<section><table><thead><tr><th>Episode</th><th>Stage</th><th>Status</th>
<th>Attempt</th><th>Provider</th><th>Reason</th><th>Previews</th></tr></thead><tbody>{"".join(rows)}</tbody></table></section>
<p>Human sign-off, approval and publishing are not available here.</p></html>""".encode()


def command(root: Path, action: str, run_id: str) -> list[str]:
    if action not in {"resume", "scheduled-resume"} or not IDENT.fullmatch(run_id):
        raise ValueError("invalid workflow command")
    return [sys.executable, "-m", "vlp", "--root", str(root.resolve()), "autopilot", action, "--run", run_id]


def create_server(project: Project, run_id: str, port: int, zone: ZoneInfo) -> HTTPServer:
    default_run = run_id
    if (run_id and not IDENT.fullmatch(run_id)) or not 0 <= port <= 65535:
        raise ConfigError("expected a valid run ID and port")
    token = secrets.token_urlsafe(32)
    child: subprocess.Popen | None = None
    controls = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def setup(self) -> None:
            self.request.settimeout(3)
            super().setup()

        def log_message(self, *_args: object) -> None:
            pass

        def send(self, status: int, kind: str, data: bytes, redirect: str = "", *, ui: bool = False) -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                "media-src 'self'; img-src 'self'; base-uri 'none'; frame-ancestors 'none'"
                if ui else
                "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'",
            )
            if redirect:
                self.send_header("Location", redirect)
            self.end_headers()
            self.wfile.write(data)

        def valid_host(self) -> bool:
            return self.headers.get_all("Host") == [f"127.0.0.1:{cast(HTTPServer, self.server).server_port}"]

        def do_HEAD(self) -> None:
            if not self.valid_host():
                self.send_error(403)
            else:
                self.media(urlsplit(self.path).path)

        def media(self, path: str) -> None:
            # Browsers cancel transfers on seeks and navigation.
            with contextlib.suppress(ConnectionError, TimeoutError):
                serve_media(self, project, path)

        def do_GET(self) -> None:
            if not self.valid_host():
                self.send(403, "text/plain", b"Local host required")
                return
            path = urlsplit(self.path).path
            if path.startswith("/api/preview/"):
                self.media(path)
                return
            query = parse_qs(urlsplit(self.path).query)
            run_id = query.get("run", [default_run])[0]
            if run_id and not IDENT.fullmatch(run_id):
                self.send(400, "text/plain", b"Invalid batch")
                return
            now = time.time()
            try:
                if path == "/api/planner":
                    self.send(
                        200, "application/json",
                        json.dumps(Plan(project, query.get("series", [""])[0]).snapshot()).encode(),
                    )
                    return
                if path == "/api/quota":
                    self.send(200, "application/json", json.dumps(quota_snapshot(project)).encode())
                    return
                readers = {"qa": qa_details, "chunks": chunk_details, "details": episode_details}
                if path.startswith(("/api/qa/", "/api/chunks/", "/api/details/", "/api/review/")):
                    parts = path.split("/")
                    try:
                        if parts[2] == "review" and len(parts) == 5:
                            result = human_review_summary(project, parts[3], parts[4])
                        elif len(parts) == 5:
                            result = readers[parts[2]](project, parts[3], parts[4])
                        else:
                            result = None
                    except (TypeError, KeyError, AttributeError, RuntimeError, IndexError):
                        self.send(503, "text/plain", b"Episode data unavailable")
                        return
                    if result is None:
                        self.send(404, "text/plain", b"Episode unavailable")
                    else:
                        self.send(200, "application/json", json.dumps(result).encode())
                    return
                if path == "/api/health":
                    self.send(200, "application/json", json.dumps(health_snapshot(project, now)).encode())
                    return
                if path.startswith("/api/events/"):
                    run_id = path.removeprefix("/api/events/")
                    try:
                        limit = int(parse_qs(urlsplit(self.path).query).get("limit", ["50"])[0])
                    except (TypeError, ValueError):
                        self.send(400, "text/plain", b"Invalid limit")
                        return
                    if not 1 <= limit <= 200:
                        self.send(400, "text/plain", b"Invalid limit")
                        return
                    self.send(200, "application/json", json.dumps(event_snapshot(project, run_id, limit)).encode())
                    return
                if path == "/api/snapshot":
                    self.send(200, "application/json", json.dumps(board_snapshot(project)).encode())
                    return
                if path == "/ui":
                    self.send(303, "text/plain", b"", redirect="/ui/")
                    return
                if path == "/ui/":
                    path = "/ui/index.html"
                if path in UI_FILES:
                    asset = Path(__file__).with_name("static") / path.removeprefix("/ui/")
                    content = asset.read_bytes()
                    if path == "/ui/index.html":
                        content = content.replace(b"__VLP_CSRF_TOKEN__", token.encode())
                    self.send(200, UI_FILES[path] + "; charset=utf-8", content, ui=True)
                elif path == "/plan":
                    series = query.get("series", [""])[0]
                    target = "/ui/" + ("?series=" + quote(series) if series else "") + "#planner"
                    self.send(303, "text/plain", b"", redirect=target)
                elif path == "/" and not run_id:
                    self.send(303, "text/plain", b"", redirect="/ui/")
                elif path in {"/", "/status.json"}:
                    data = snapshot(project, run_id, now)
                    metrics = production(project, run_id, datetime.now(zone).date(), zone)
                    if path == "/status.json":
                        self.send(200, "application/json", json.dumps({**data, "production": metrics}).encode())
                    else:
                        self.send(200, "text/html; charset=utf-8", page(data, metrics, token))
                elif path.startswith("/preview/") and len(parts := path.split("/")) == 4:
                    kind, data_bytes = preview(project, run_id, unquote(parts[2]), unquote(parts[3]), now)
                    self.send(200, kind, data_bytes)
                else:
                    self.send(404, "text/plain", b"Not found")
            except ValueError as exc:
                if path == "/api/planner":
                    self.send(404, "application/json", json.dumps({"error": str(exc)}).encode())
                else:
                    self.send(404, "text/plain", b"Preview unavailable")
            except (FileNotFoundError, ConfigError):
                self.send(404, "text/plain", b"Preview unavailable")
            except (OSError, sqlite3.Error):
                self.send(503, "text/plain", b"Workflow data unavailable")

        def do_POST(self) -> None:
            # Drain bounded bodies before early denials so Windows can deliver the HTTP status.
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 <= length <= 4096:
                    raise ValueError
                body = self.rfile.read(length)
            except (ValueError, TimeoutError):
                self.send(403, "text/plain", b"Invalid control request")
                return
            with controls:
                self.control(body)

        def control(self, body: bytes) -> None:
            nonlocal child
            origin = f"http://127.0.0.1:{cast(HTTPServer, self.server).server_port}"
            if not self.valid_host() or self.headers.get_all("Origin") != [origin]:
                self.send(403, "text/plain", b"Local origin required")
                return
            path = urlsplit(self.path).path
            planner_api = path == "/api/planner"

            def control_error(status: int, message: str) -> None:
                if planner_api:
                    self.send(status, "application/json", json.dumps({"error": message}).encode())
                else:
                    self.send(status, "text/plain", message.encode())

            run_id = parse_qs(urlsplit(self.path).query).get("run", [default_run])[0]
            planner_paths = {"/plan", "/api/planner"}
            if path not in {"/pause", "/resume", *planner_paths} or (
                path not in planner_paths and not IDENT.fullmatch(run_id)
            ):
                control_error(404, "Unknown control")
                return
            try:
                if not body or self.headers.get_content_type() != "application/x-www-form-urlencoded":
                    raise ValueError
                fields = parse_qs(body.decode(), max_num_fields=8)
                if not hmac.compare_digest(fields.get("token", [""])[0].encode(), token.encode()):
                    raise ValueError
            except ValueError:
                control_error(403, "Invalid control request")
                return
            try:
                if path in planner_paths:
                    if child is not None and child.poll() is None:
                        control_error(409, "Worker active. Wait for it to finish.")
                        return
                    project.output_dir.mkdir(parents=True, exist_ok=True)
                    with FileLock(str(project.output_dir / "autopilot.db") + ".lock", timeout=0):
                        plan = Plan(project, fields.get("series", [""])[0])
                        run_id = plan.change({k: v[0] for k, v in fields.items()})
                    if not run_id:
                        if planner_api:
                            fresh = Plan(project, plan.key).snapshot()
                            self.send(200, "application/json", json.dumps({"plan": fresh}).encode())
                        else:
                            self.send(
                                303, "text/plain", b"",
                                redirect="/ui/?series=" + quote(plan.key) + "#planner",
                            )
                        return
                if not snapshot(project, run_id, time.time()).get("run_id"):
                    control_error(404, "Unknown batch")
                    return
                if path == "/pause":
                    WorkflowStore(project.output_dir / "autopilot.db").control(run_id, pause=True)
                else:
                    if child is not None and child.poll() is None:
                        control_error(409, "Worker already starting or running")
                        return
                    try:
                        with FileLock(str(project.output_dir / "autopilot.db") + ".lock", timeout=0):
                            pass
                    except Timeout:
                        control_error(409, "Another batch worker holds the project lock")
                        return
                    # The child rechecks and holds this lock for the entire run.
                    child = subprocess.Popen(command(project.root, "resume", run_id), cwd=project.root,
                                             stdin=subprocess.DEVNULL)
            except Timeout:
                control_error(409, "Another batch is running.")
                return
            except (ValueError, KeyError):
                control_error(409, "Refresh the planner. Check for duplicate IDs, missing inputs or invalid fields.")
                return
            except (OSError, sqlite3.Error, WorkflowError):
                control_error(503, "Workflow unavailable")
                return
            if planner_api:
                self.send(200, "application/json", json.dumps({"run_id": run_id}).encode())
                return
            self.send(303, "text/plain", b"", redirect="/?run=" + run_id)

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def serve(project: Project, run_id: str, port: int, timezone: str) -> int:
    with create_server(project, run_id, port, ZoneInfo(timezone)) as server:
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        with contextlib.suppress(KeyboardInterrupt):
            server.serve_forever()
    return 0
