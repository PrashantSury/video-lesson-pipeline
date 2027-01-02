"""A loopback-only dashboard for planning and batch monitoring.

No approval, signoff or figure-verification controls. Publishing of terminal-approved videos is off unless the
server starts with --enable-publish, and then it is private or unlisted only (see dashboard/publish.py).
"""

import contextlib
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast
from urllib.parse import parse_qs, quote, unquote, urlsplit
from zoneinfo import ZoneInfo

from filelock import FileLock, Timeout

from vlp.config import ConfigError, Project, Series
from vlp.dashboard.artifacts import chunk_details, episode_details, human_review_summary, qa_details
from vlp.dashboard.batches import (
    batch_history,
    bulk_draft_missing_explanations,
    load_bulk_prep_status,
    prepare_series_batch,
)
from vlp.dashboard.editor_workflow import (
    WorkflowPathError,
    apply_quick_action_workflow,
    get_coverage_workspace_payload,
    load_lesson_editor_payload,
    rerender_dirty_chunks_workflow,
    resolve_workspace_lesson_path,
    save_slide_edit_workflow,
)
from vlp.dashboard.generation_jobs import GenerationStore, public_job
from vlp.dashboard.inputs import resume_selection
from vlp.dashboard.lesson_form import is_untouched_draft
from vlp.dashboard.media import serve_media
from vlp.dashboard.planner import PageError, Plan, PlanError, PlannerPage
from vlp.dashboard.prep_workspace import (
    PrepWorkspaceError,
    build_objective_lesson_preview,
    check_video_production_eligibility,
    human_gate_flags,
    inspect_objective,
    list_prep_catalog,
    prepare_objective_workspace,
    save_objective_field_edits,
)
from vlp.dashboard.publish import (
    DISABLED_MESSAGE,
    Confirmations,
    PublishError,
    PublishStore,
    append_audit,
    binding,
    confirmation_phrase,
    eligibility,
    retry_episodes,
    settings,
    valid_episode_list,
)
from vlp.dashboard.publish import (
    public_job as public_publish_job,
)
from vlp.dashboard.reasons import annotate_generation_job, explain_code
from vlp.dashboard.series_setup import (
    UPLOAD_KINDS,
    SetupError,
    catalog,
    discover_series_from_sources,
    ensure_series_from_sources,
    series_files,
    sync_series_syllabus_episodes,
    textbook_chapters,
    textbook_destination,
)
from vlp.dashboard.slide_editor import (
    SlideEditConflictError,
    SlideEditorError,
    SlideFieldValidationError,
    SlideNotFoundError,
    SlideReadOnlyError,
    SlideStructuralChangeError,
)
from vlp.dashboard.snapshot import (
    IDENT,
    batch_view,
    board_snapshot,
    episode_index,
    event_snapshot,
    health_snapshot,
    preview,
    production,
    quota_snapshot,
    run_series_key,
    snapshot,
    workflow_jobs,
)
from vlp.dashboard.source_jobs import (
    _ID,
    SourceError,
    SourceStore,
    build_upload_preview,
    list_sources,
    public_source,
    safe_filename,
    source_mapping,
    source_record,
    upload_limit,
    validate_pdf,
)
from vlp.dashboard.studio import (
    StudioError,
    create_studio_series,
    get_studio_publish_preview,
    get_studio_topic_status,
    list_studio_series,
    run_studio_topic_pipeline,
    start_studio_topic_pipeline,
)
from vlp.dashboard.themes import (
    ThemeError,
    list_themes,
    render_theme_preview,
    series_themes_snapshot,
    set_lesson_theme,
    set_series_theme,
    warm_theme_previews,
)
from vlp.figures import image_mapping
from vlp.lessons import exam_lesson, textbook_lesson
from vlp.manifest import StateStore
from vlp.orchestrator.checkpoints import WorkflowError, WorkflowStore
from vlp.sources.source_catalog import CatalogConflict, ProvenanceInput, ScopeSpec, SourceCatalog

UI_FILES = {
    "/ui/index.html": "text/html",
    "/ui/css/base.css": "text/css",
    "/ui/css/themes.css": "text/css",
    "/ui/css/studio.css": "text/css",
    "/ui/js/batch-history.js": "text/javascript",
    "/ui/js/board.js": "text/javascript",
    "/ui/js/navigation.js": "text/javascript",
    "/ui/js/review.js": "text/javascript",
    "/ui/js/playback-speed.js": "text/javascript",
    "/ui/js/views.js": "text/javascript",
    "/ui/js/planner.js": "text/javascript",
    "/ui/js/prep.js": "text/javascript",
    "/ui/js/studio.js": "text/javascript",
    "/ui/js/slide-editor.js": "text/javascript",
    "/ui/js/library.js": "text/javascript",
    "/ui/js/list-controls.js": "text/javascript",
    "/ui/js/setup.js": "text/javascript",
    "/ui/js/publish.js": "text/javascript",
    "/ui/js/app.js": "text/javascript",
    "/ui/js/theme.js": "text/javascript",
    "/ui/js/theme-init.js": "text/javascript",
}


def command(root: Path, action: str, run_id: str, redo: list[str] | None = None) -> list[str]:
    """The worker command. With redo, only those lessons that need a person are tried again."""
    if action not in {"resume", "scheduled-resume"} or not IDENT.fullmatch(run_id) or (
        redo is not None and (action != "resume" or any(not IDENT.fullmatch(item) for item in redo))
    ):
        raise ValueError("invalid workflow command")
    extra = ["--redo", ",".join(redo)] if redo is not None else []
    return [sys.executable, "-m", "vlp", "--root", str(root.resolve()), "autopilot", action, *extra, "--run", run_id]


def series_or_none(project: Project, key: str | None) -> Series | None:
    try:
        return project.series(key) if key else None
    except (ConfigError, OSError, ValueError):
        return None


def batch_location(project: Project, run_id: str) -> str:
    """Where a batch is tracked now: the Planner, in the dashboard theme. Old /?run= links land here."""
    key = run_series_key(project, run_id)
    query = ("series=" + quote(key) + "&" if key else "") + "run=" + quote(run_id)
    return "/ui/?" + query + "#planner"


def create_server(project: Project, run_id: str, port: int, zone: ZoneInfo, *,
                  enable_publish: bool = False) -> HTTPServer:
    from vlp.access import Access
    from vlp.dashboard.accounts import intercept

    protected = Access(project.root).enabled()
    default_run = run_id
    if (run_id and not IDENT.fullmatch(run_id)) or not 0 <= port <= 65535:
        raise ConfigError("expected a valid run ID and port")
    token = secrets.token_urlsafe(32)
    child: subprocess.Popen | None = None
    controls = threading.Lock()
    source_store_path = project.output_dir / "dashboard-sources.sqlite"
    generation_store_path = project.output_dir / "dashboard-generation.sqlite"
    publish_store_path = project.output_dir / "dashboard-publish.sqlite"
    confirmations = Confirmations()
    publish_paths = {"/api/publish/preview", "/api/publish/start", "/api/publish/retry"}

    class Handler(BaseHTTPRequestHandler):
        def setup(self) -> None:
            self.request.settimeout(3)
            super().setup()

        def log_message(self, *_args: object) -> None:
            pass

        def send(
            self,
            status: int,
            kind: str,
            data: bytes,
            redirect: str = "",
            *,
            ui: bool = False,
            cache_control: str = "no-store",
        ) -> None:
            if self.command == "POST" and 200 <= status < 400 and urlsplit(self.path).path != "/api/v2/prep/review":
                from vlp.dashboard.cache import invalidate_cache

                invalidate_cache()
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", cache_control)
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
            try:
                self.end_headers()
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                import logging

                logging.getLogger("vlp.dashboard").debug(
                    "Client disconnected before response completed: %s", self.path
                )

        def valid_host(self) -> bool:
            return self.headers.get_all("Host") == [f"127.0.0.1:{cast(HTTPServer, self.server).server_port}"]

        def do_HEAD(self) -> None:
            if intercept(self, project, protected, enable_publish):
                return
            if not self.valid_host():
                self.send_error(403)
            else:
                self.media(urlsplit(self.path).path)

        def media(self, path: str) -> None:
            # Browsers cancel transfers on seeks and navigation.
            with contextlib.suppress(ConnectionError, TimeoutError):
                serve_media(self, project, path)

        def do_GET(self) -> None:
            if intercept(self, project, protected, enable_publish):
                return
            if not self.valid_host():
                self.send(403, "text/plain", b"Local host required")
                return
            path = urlsplit(self.path).path
            if path == "/favicon.ico":
                self.send(204, "image/x-icon", b"")
                return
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
                if path == "/api/episode-index":
                    self.json_reply(200, episode_index(project, recorded=query.get("view") == ["board"]))
                    return
                if path == "/api/planner":
                    from vlp.dashboard.cache import get_cached

                    page = PlannerPage.parse(query)
                    s_key = query.get("series", [""])[0]
                    force_refresh = query.get("refresh", [""])[0] == "1"

                    def _load_planner() -> dict[str, Any]:
                        discover_series_from_sources(project)
                        return Plan(project, s_key).snapshot(page)

                    payload_obj = get_cached(
                        f"planner:{project.root}:{s_key}:{page}",
                        _load_planner,
                        root=project.root,
                        ttl=60.0,
                        force=force_refresh,
                    )
                    self.send(200, "application/json", json.dumps(payload_obj).encode())
                    return
                if path == "/api/batches":
                    filters = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                    self.send(200, "application/json", json.dumps(batch_history(project, filters)).encode())
                    return
                if path == "/api/batch":
                    view = batch_view(project, run_id, now) if run_id else None
                    if view is None:
                        self.send(404, "application/json",
                                  b'{"error":"That batch was not found. It may be from another project."}')
                    else:
                        self.send(200, "application/json", json.dumps(view).encode())
                    return
                if path in ("/api/library", "/api/library/preview"):
                    from vlp.dashboard import library

                    try:
                        if path.endswith("/preview"):
                            self.send(200, "image/png", library.preview(project, query))
                        else:
                            self.send(200, "application/json", json.dumps(library.library(project, query)).encode())
                    except (ValueError, KeyError, IndexError, RuntimeError, OSError):
                        self.send(404 if path.endswith("/preview") else 400, "application/json",
                                  b'{"error":"Resource unavailable or invalid library request."}')
                    return
                if path == "/api/sources":
                    series = query.get("series", [""])[0]
                    try:
                        source_rows = list_sources(project, series, SourceStore(source_store_path, create=False))
                        selected, _ = source_mapping(project, series)
                    except SourceError as exc:
                        self.send(400, "application/json", json.dumps({"error": str(exc)}).encode())
                        return
                    except (OSError, sqlite3.Error):
                        self.send(503, "application/json", b'{"error":"Source list unavailable."}')
                        return
                    rights = selected.data.get("rights", {})
                    licence = rights.get("licence_no") if isinstance(rights, dict) else None
                    if not isinstance(licence, str):
                        licence = None
                    self.send(200, "application/json", json.dumps({
                        "series": series, "sources": source_rows,
                        "rights_licence_no": licence[:120] if licence else None,
                    }).encode())
                    return
                if path == "/api/setup/catalog":
                    from vlp.dashboard.cache import get_cached

                    self.send(
                        200,
                        "application/json",
                        json.dumps(get_cached(f"setup:catalog:{project.root}", lambda: catalog(project), ttl=30.0)).encode(),
                    )
                    return
                if path in ("/api/setup/chapters", "/api/setup/files"):
                    key = query.get("series", [""])[0]
                    chosen = series_or_none(project, key) if IDENT.fullmatch(key) else None
                    if chosen is None:
                        self.send(400, "application/json", b'{"error":"Select an existing series."}')
                        return
                    listing = textbook_chapters(chosen) if path == "/api/setup/chapters" else series_files(chosen)
                    self.send(200, "application/json", json.dumps({"series": key, **listing}).encode())
                    return
                if path in ("/api/textbook-text", "/api/lesson-image"):
                    key, episode = query.get("series", [""])[0], query.get("episode", [""])[0]
                    chosen = series_or_none(project, key) if IDENT.fullmatch(key) else None
                    known = {str(item.get("id")) for item in chosen.data.get("episodes", [])} if chosen else set()
                    if chosen is None or not IDENT.fullmatch(episode) or episode not in known:
                        self.send(400, "text/plain; charset=utf-8", b"Choose a lesson from this planner.")
                        return
                    if path == "/api/lesson-image":
                        try:
                            crop = query.get("crop", [""])[0]
                            if query.get("placement") == ["1"]:
                                png = image_mapping.placement(chosen, episode, crop, query.get("theme", [""])[0])
                            else:
                                png = image_mapping.preview(chosen, episode, crop)
                        except (OSError, ValueError, KeyError, TypeError):
                            self.send(404, "text/plain", b"Image preview unavailable. Check the crop and slide layout.")
                        else:
                            self.send(200, "image/png", png)
                        return
                    try:
                        text = textbook_lesson.source_text_path(chosen, episode).read_bytes()
                    except (OSError, ValueError):  # LessonError (unsafe path) is a ValueError
                        self.send(404, "text/plain; charset=utf-8",
                                  b"The textbook text for this lesson has not been read yet.")
                        return
                    self.send(200, "text/plain; charset=utf-8", text)
                    return
                if path.startswith("/api/jobs/"):
                    source_id = path.removeprefix("/api/jobs/")
                    store = SourceStore(source_store_path, create=False)
                    row = store.get(source_id)
                    if row is not None:
                        self.send(200, "application/json", json.dumps({"job": {
                            "id": row["id"], "type": "source-index", "status": row["status"],
                            "stage": row["status"], "progress": 100 if row["status"] in {"ready", "duplicate"} else 0,
                            "last_error": row["error_code"], "source": row["filename"],
                            "batch_id": row.get("batch_id") or "",
                        }}).encode())
                    else:
                        batch_summary = store.batch_summary(source_id)
                        if batch_summary is not None:
                            self.send(200, "application/json", json.dumps({"job": batch_summary}).encode())
                            return
                        generation = GenerationStore(generation_store_path, create=False).get(source_id)
                        if generation is None:
                            workflow = workflow_jobs(project, run_id=source_id, limit=200)
                            if workflow:
                                self.send(200, "application/json", json.dumps({
                                    "job": workflow[0],
                                }).encode())
                            else:
                                self.send(404, "application/json", b'{"error":"Job unavailable."}')
                        else:
                            self.send(200, "application/json", json.dumps({
                                "job": public_job(generation),
                            }).encode())
                    return
                if path == "/api/jobs":
                    series = query.get("series", [""])[0]
                    try:
                        selected = project.series(series)
                    except (ConfigError, OSError, ValueError):
                        self.send(400, "application/json", b'{"error":"Select an existing series."}')
                        return
                    jobs = [
                        annotate_generation_job(selected, public_job(job))
                        for job in GenerationStore(generation_store_path, create=False).list(selected.name)
                    ]
                    jobs.extend(workflow_jobs(
                        project, series_path=selected.path.relative_to(project.root).as_posix(), limit=200,
                    ))
                    jobs.sort(key=lambda job: job["updated_utc"], reverse=True)
                    self.send(200, "application/json", json.dumps({
                        "jobs": jobs[:50],
                    }).encode())
                    return
                if path == "/api/publish/status":
                    self.publish_status(query)
                    return
                if path == "/api/quota":
                    self.send(200, "application/json", json.dumps(quota_snapshot(project)).encode())
                    return
                if path == "/api/voices":
                    from vlp.audio.voice_presets import list_voice_presets

                    lang = query.get("lang", ["mr"])[0].strip() or "mr"
                    series_key = query.get("series", [""])[0].strip()
                    selected_id = ""
                    if series_key and IDENT.fullmatch(series_key):
                        try:
                            s = project.series(series_key)
                            lang = s.language or lang
                            selected_id = s.voice_preset
                        except (ConfigError, OSError, ValueError):
                            pass
                    presets = list_voice_presets(lang)
                    if not selected_id and presets:
                        selected_id = presets[0]["id"]
                    self.send(
                        200,
                        "application/json",
                        json.dumps({"lang": lang, "selected": selected_id, "presets": presets}).encode(),
                    )
                    return
                if path.startswith("/api/voices/preview/"):
                    from vlp.audio.voice_presets import render_voice_preview_mp3

                    pid = unquote(path.removeprefix("/api/voices/preview/")).strip()
                    try:
                        mp3 = render_voice_preview_mp3(
                            pid, cache_dir=project.output_dir / ".cache" / "voice-previews"
                        )
                        self.send(200, "audio/mpeg", mp3, cache_control="public, max-age=86400")
                    except ValueError as exc:
                        self.send(404, "application/json", json.dumps({"error": str(exc)}).encode())
                    except Exception as exc:
                        self.send(503, "application/json", json.dumps({"error": f"Voice preview unavailable: {exc}"}).encode())
                    return
                if path == "/api/themes":
                    series_key = query.get("series", [""])[0].strip()
                    try:
                        payload = (
                            series_themes_snapshot(project, series_key)
                            if series_key
                            else {"themes": list_themes()}
                        )
                        self.send(200, "application/json", json.dumps(payload).encode())
                    except ThemeError as exc:
                        self.send(exc.status, "application/json", json.dumps({"error": exc.message}).encode())
                    return
                if path.startswith("/api/themes/preview/"):
                    name = unquote(path.removeprefix("/api/themes/preview/")).strip()
                    scene = query.get("scene", ["hook"])[0].strip() or "hook"
                    try:
                        png = render_theme_preview(
                            name, scene, cache_dir=project.output_dir / ".cache" / "theme-previews"
                        )
                        self.send(200, "image/png", png, cache_control="public, max-age=86400")
                    except ThemeError as exc:
                        self.send(exc.status, "application/json", json.dumps({"error": exc.message}).encode())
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
                if path == "/api/v2/editor/lesson":
                    self.get_v2_editor_lesson(query)
                    return
                if path == "/api/v2/coverage":
                    self.get_v2_coverage(query)
                    return
                if path == "/api/v2/prep/catalog":
                    self.get_v2_prep_catalog(query)
                    return
                if path == "/api/v2/prep/objective":
                    self.get_v2_prep_objective(query)
                    return
                if path == "/api/v2/prep/bulk":
                    self.get_v2_prep_bulk(query)
                    return
                if path == "/api/ollama/status":
                    self.get_ollama_status()
                    return
                if path == "/api/ai/status":
                    self.get_ai_status()
                    return
                if path == "/api/v2/capabilities":
                    self.get_v2_capabilities()
                    return
                if path == "/api/studio/series":
                    self.get_studio_series(query)
                    return
                if path == "/api/studio/topics/status":
                    self.get_studio_topic_status(query)
                    return
                if path == "/api/studio/topics/publish-preview":
                    self.get_studio_publish_preview(query)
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
                    if query.get("view") == ["board"]:
                        from vlp.dashboard.cache import get_cached

                        data = get_cached(f"board:{project.root}", lambda: board_snapshot(project),
                                          root=project.root, force=query.get("refresh") == ["1"])
                    else:
                        data = board_snapshot(project)
                    self.send(200, "application/json", json.dumps(data).encode())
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
                        if protected or Access(project.root).enabled():
                            content = content.replace(
                                b"<!-- workspace-account -->",
                                b'<a class="btn" id="workspace-account" href="/account">My account</a>',
                            )
                    self.send(200, UI_FILES[path] + "; charset=utf-8", content, ui=True)
                elif path == "/plan":
                    series = query.get("series", [""])[0]
                    target = "/ui/" + ("?series=" + quote(series) if series else "") + "#planner"
                    self.send(303, "text/plain", b"", redirect=target)
                elif path == "/" and not run_id:
                    self.send(303, "text/plain", b"", redirect="/ui/")
                elif path == "/":
                    # The old server-rendered batch page moved to the Planner. Keep old links working.
                    self.send(303, "text/plain", b"", redirect=batch_location(project, run_id))
                elif path == "/status.json":
                    data = snapshot(project, run_id, now)
                    metrics = production(project, run_id, datetime.now(zone).date(), zone)
                    self.send(200, "application/json", json.dumps({**data, "production": metrics}).encode())
                elif path.startswith("/preview/") and len(parts := path.split("/")) == 4:
                    kind, data_bytes = preview(project, run_id, unquote(parts[2]), unquote(parts[3]), now)
                    self.send(200, kind, data_bytes)
                else:
                    self.send(404, "text/plain", b"Not found")
            except PageError as exc:
                self.send(400, "application/json", json.dumps({"error": str(exc)}).encode())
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
            if intercept(self, project, protected, enable_publish):
                return
            post_path = urlsplit(self.path).path
            if post_path == "/api/sources/upload":
                self.upload_source()
                return
            if post_path == "/api/sources/preview":
                self.preview_source()
                return
            if post_path == "/api/sources/batch/confirm":
                self.confirm_source_batch()
                return
            if post_path == "/api/sources/batch/cancel":
                self.cancel_source_batch()
                return
            if post_path == "/api/sources/batch/retry":
                self.retry_source_batch()
                return
            if post_path == "/api/v2/editor/slide/edit":
                self.post_v2_slide_edit()
                return
            if post_path == "/api/v2/editor/slide/quick-action":
                self.post_v2_slide_quick_action()
                return
            if post_path == "/api/v2/editor/slide/recheck":
                self.post_v2_slide_recheck()
                return
            if post_path == "/api/v2/editor/rerender":
                self.post_v2_editor_rerender()
                return
            if post_path == "/api/v2/prep/prepare":
                self.post_v2_prep_prepare()
                return
            if post_path == "/api/v2/prep/edits":
                self.post_v2_prep_edits()
                return
            if post_path == "/api/v2/prep/ollama-fill":
                self.post_v2_prep_ollama_fill()
                return
            if post_path == "/api/ollama/pull":
                self.post_ollama_pull()
                return
            if post_path == "/api/voices/series":
                self.post_voices_series()
                return
            if post_path == "/api/v2/prep/cloud-fill":
                self.post_v2_prep_cloud_fill()
                return
            if post_path == "/api/v2/prep/draft-mcq":
                self.post_v2_prep_draft_mcq()
                return
            if post_path == "/api/v2/prep/web-research":
                self.post_v2_prep_web_research()
                return
            if post_path == "/api/v2/prep/evidence-draft":
                self.post_v2_prep_evidence_draft()
                return
            if post_path == "/api/v2/prep/review":
                from vlp.dashboard.prep_workspace import review_built_objective

                payload = self._read_source_json()
                if payload is None:
                    return
                try:
                    report = review_built_objective(project, str(payload.get("series", "")),
                                                    str(payload.get("episode", "")))
                    self.json_reply(200, report)
                except PrepWorkspaceError as exc:
                    self.json_reply(exc.status, {"error": exc.message})
                return
            if post_path == "/api/v2/prep/build":
                self.post_v2_prep_build()
                return
            if post_path == "/api/v2/prep/upgrade-plan":
                self.post_v2_prep_upgrade_plan()
                return
            if post_path == "/api/v2/prep/backup-revision":
                self.post_v2_prep_backup_revision()
                return
            if post_path == "/api/v2/prep/produce":
                self.post_v2_prep_produce()
                return
            if post_path == "/api/v2/prep/bulk":
                self.post_v2_prep_bulk()
                return
            if post_path == "/api/v2/prep/bulk-draft":
                self.post_v2_prep_bulk_draft()
                return
            if post_path == "/api/studio/series/create":
                self.post_studio_series_create()
                return
            if post_path == "/api/studio/topics/run":
                self.post_studio_topic_run()
                return
            if post_path == "/api/studio/topics/confirm-mcqs":
                self.post_studio_topic_confirm_mcqs()
                return
            if post_path == "/api/syllabus/parse":
                self.post_syllabus_parse()
                return
            if post_path == "/api/syllabus/save":
                self.post_syllabus_save()
                return
            # Drain bounded bodies before early denials so Windows can deliver the HTTP status.
            try:
                body_limit = 96 * 1024 if post_path == "/api/planner" else (
                    32 * 1024 if post_path == "/api/generation" else 4096
                )
                if post_path == "/api/workspace":
                    body_limit = 12 * 1024 * 1024
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 <= length <= body_limit:
                    raise ValueError
                body = self.rfile.read(length)
            except (ValueError, TimeoutError):
                self.reject_upload(403, b"Invalid control request", content_type="text/plain")
                return
            with controls:
                self.control(body)

        def reject_upload(self, status: int, body: bytes, *, content_type: str = "application/json") -> None:
            lengths = self.headers.get_all("Content-Length")
            if lengths is not None and len(lengths) == 1 and not self.headers.get("Transfer-Encoding"):
                try:
                    remaining = int(lengths[0])
                    if 0 <= remaining <= 1024 * 1024:
                        while remaining:
                            chunk = self.rfile.read(min(8192, remaining))
                            if not chunk:
                                break
                            remaining -= len(chunk)
                    elif remaining > 1024 * 1024 or remaining < 0:
                        self.close_connection = True
                except (ValueError, TimeoutError):
                    self.close_connection = True
            else:
                self.close_connection = True
            self.send(status, content_type, body)
            with contextlib.suppress(OSError):
                self.wfile.flush()

        def upload_source(self) -> None:
            origin = f"http://127.0.0.1:{cast(HTTPServer, self.server).server_port}"
            if not self.valid_host() or self.headers.get_all("Origin") != [origin]:
                self.reject_upload(403, b'{"error":"Local origin required."}')
                return
            supplied = self.headers.get_all("X-VLP-Token")
            if supplied is None or len(supplied) != 1 or not hmac.compare_digest(supplied[0].encode(), token.encode()):
                self.reject_upload(403, b'{"error":"Invalid upload request."}')
                return
            content_types = self.headers.get_all("Content-Type")
            if (
                content_types is None
                or len(content_types) != 1
                or self.headers.get_content_type() != "application/pdf"
                or self.headers.get("Transfer-Encoding")
            ):
                self.reject_upload(415, b'{"error":"Upload one PDF as application/pdf."}')
                return
            book_dir: Path | None = None
            try:
                max_bytes = upload_limit()
                lengths = self.headers.get_all("Content-Length")
                if lengths is None or len(lengths) != 1:
                    raise ValueError
                length = int(lengths[0])
                if length > max_bytes:
                    self.reject_upload(413, b'{"error":"PDF exceeds the configured upload limit."}')
                    return
                if length < 1:
                    raise ValueError
                query = parse_qs(urlsplit(self.path).query, strict_parsing=True)
                if set(query) - {"series", "kind", "filename", "batch"} or any(
                    len(values) != 1 for values in query.values()
                ):
                    raise ValueError
                series_key = query.get("series", [""])[0]
                kind = query.get("kind", ["auto"])[0]
                batch_id = query.get("batch", [""])[0]
                if batch_id and not _ID.fullmatch(batch_id):
                    raise SourceError("INVALID_BATCH", "Invalid source batch identifier.")
                filename = safe_filename(query.get("filename", [""])[0])
                series, mapping = source_mapping(project, series_key)
                if kind not in {*UPLOAD_KINDS, "books", "auto"}:
                    raise SourceError("INVALID_KIND", "Choose what the file is.")
                if kind == "textbook":
                    try:
                        book_dir = textbook_destination(series)
                    except SetupError:
                        book_dir = None
                    if book_dir is None:
                        kind = "books"  # the exam links no shared textbook: keep it with the exam's files
            except SourceError as exc:
                status = 503 if exc.code == "INVALID_UPLOAD_LIMIT" else 400
                self.reject_upload(status, json.dumps({"error": str(exc), "code": exc.code}).encode())
                return
            except (ValueError, KeyError):
                self.reject_upload(400, b'{"error":"Invalid upload fields."}')
                return

            if kind == "textbook" and book_dir is not None:
                self.upload_textbook(series, book_dir, filename, length)
                return
            project_sources = project.root / "sources"
            inbox = project_sources / "inbox"
            stage_root = inbox / "dashboard"
            if any(path.is_symlink() for path in (project_sources, inbox, stage_root)):
                self.reject_upload(400, b'{"error":"Unsafe source staging path."}')
                return
            destination: Path | None = None
            try:
                stage_root.mkdir(parents=True, exist_ok=True)
                resolved_root = project.root.resolve()
                if not stage_root.resolve().is_relative_to(resolved_root):
                    raise OSError("staging path escapes project")
                temp_path = stage_root / (".upload-" + uuid.uuid4().hex + ".part")
                hasher = hashlib.sha256()
                remaining = length
                with temp_path.open("xb") as stream:
                    while remaining:
                        try:
                            chunk = self.rfile.read(min(1024 * 1024, remaining))
                        except TimeoutError:
                            raise SourceError(
                                "TRUNCATED_BODY", "The PDF upload ended before its declared length."
                            ) from None
                        if not chunk:
                            raise SourceError("TRUNCATED_BODY", "The PDF upload ended before its declared length.")
                        stream.write(chunk)
                        hasher.update(chunk)
                        remaining -= len(chunk)
                pages, digest = validate_pdf(temp_path)
                if digest != hasher.hexdigest():
                    raise SourceError("UPLOAD_CHANGED", "The uploaded file changed while being checked.")
                upload_lock = FileLock(str(project.output_dir / "dashboard-sources") + ".lock", timeout=5)
                with upload_lock:
                    catalog_path = project.output_dir / "source-catalog.sqlite"
                    cat = SourceCatalog(catalog_path, series.sources_root, create=False)
                    preview = build_upload_preview(
                        project, series_key, temp_path, filename, requested_kind=kind, catalog=cat,
                    )
                    cls = preview["classification"]
                    resolved_kind = cls.get("kind") or (kind if kind != "auto" else "notes")
                    proposed = preview.get("proposed_path") or ""
                    # Legacy single-subject fallback safety check for unconfigured trees.
                    source_root = series.sources_root.resolve()
                    source_parts = (*(mapping[key] for key in ("exam", "class", "paper", "subject")), resolved_kind)
                    legacy_dir = series.sources_root.joinpath(*source_parts)
                    current = series.sources_root
                    unsafe_component = series.sources_root.is_symlink()
                    for part in source_parts:
                        current = current / part
                        unsafe_component = unsafe_component or current.is_symlink()
                    if not legacy_dir.resolve().is_relative_to(source_root) or unsafe_component:
                        raise SourceError("UNSAFE_DESTINATION", "The configured source folder is not safe for dashboard intake.")

                    dup_rel = preview.get("duplicate_of")
                    target_rel = dup_rel or proposed or f"{series.sources_ref}/{resolved_kind}/{filename}"
                    target_logical = f"sources/{target_rel}" if not str(target_rel).startswith("sources/") else str(target_rel)
                    dest_check = series.sources_root / (proposed or f"{series.sources_ref}/{resolved_kind}/{filename}")
                    if dest_check.is_symlink():
                        raise SourceError("UNSAFE_DESTINATION", "A source file alias cannot be replaced.")

                    if dup_rel is not None:
                        dup_id = preview.get("duplicate_source_id") or ""
                        if catalog_path.is_file() and dup_id:
                            write_cat = SourceCatalog(catalog_path, series.sources_root, create=True)
                            subj_list = cls.get("subjects") or ([cls["subject"]] if cls.get("subject") else [None])
                            prim = ScopeSpec(
                                scope=cls.get("scope") or "subject",
                                resource_type=resolved_kind,
                                exam=cls.get("exam"),
                                level=cls.get("class"),
                                paper=cls.get("paper") if cls.get("scope") != "board" else None,
                                subject=subj_list[0] if len(subj_list) == 1 else None,
                                medium=cls.get("medium"),
                                exam_year=cls.get("year"),
                                set_id=cls.get("set_id"),
                                version=cls.get("version"),
                            )
                            write_cat.register_existing(
                                dup_rel,
                                original_filename=filename,
                                primary_scope=prim,
                                provenance=ProvenanceInput(
                                    ingestion_method="dashboard_upload",
                                    source_authority="user_upload",
                                    channel_ref=batch_id or series_key,
                                    decision="duplicate",
                                    reason=f"identical to existing {Path(dup_rel).name}",
                                ),
                            )
                        store = SourceStore(source_store_path)
                        if batch_id:
                            store.ensure_batch(batch_id, series_key)
                        record = source_record(
                            series_key, series.sources_ref, resolved_kind, filename, target_logical, length, pages, digest,
                            batch_id=batch_id, classification_json=json.dumps(cls),
                            proposed_path=proposed, source_id_ref=dup_id,
                        )
                        record["status"] = "duplicate"
                        outcome, previous = store.add(record)
                        if outcome == "duplicate" and previous is not None:
                            record = previous
                        temp_path.unlink(missing_ok=True)
                        self.send(200, "application/json", json.dumps({
                            "id": record["id"], "status": "duplicate", "name": filename,
                            "path": record["relative_path"], "sha256": digest,
                            "source_id": record.get("source_id") or dup_id,
                            "batch_id": batch_id,
                            "preview": preview,
                        }).encode())
                        return

                    if preview.get("conflict"):
                        raise SourceError("NAME_CONFLICT", "A different PDF with this name already exists.")

                    source_id = uuid.uuid4().hex
                    rel = (Path("sources") / "inbox" / "dashboard" / source_id / filename).as_posix()
                    store = SourceStore(source_store_path)
                    if batch_id:
                        store.ensure_batch(batch_id, series_key)
                    record = source_record(
                        series_key, series.sources_ref, resolved_kind, filename, rel, length, pages, digest,
                        batch_id=batch_id, classification_json=json.dumps(cls), proposed_path=proposed,
                    )
                    record["id"] = source_id
                    destination = stage_root / source_id
                    destination.mkdir()
                    os.replace(temp_path, destination / filename)
                    try:
                        outcome, previous = store.add(record)
                    except SourceError:
                        (destination / filename).unlink(missing_ok=True)
                        destination.rmdir()
                        raise
                    if outcome == "duplicate" and previous is not None:
                        (destination / filename).unlink(missing_ok=True)
                        destination.rmdir()
                        self.send(200, "application/json", json.dumps({
                            "id": previous["id"], "status": "duplicate", "name": previous["filename"],
                            "path": previous["relative_path"], "sha256": previous["sha256"],
                            "batch_id": previous.get("batch_id") or batch_id,
                        }).encode())
                        return
                    self.send(201, "application/json", json.dumps({
                        "id": source_id, "status": "uploaded", "name": filename,
                        "path": rel, "sha256": digest, "pages": pages,
                        "batch_id": batch_id, "preview": preview,
                    }).encode())
                    return
            except SourceError as exc:
                if "temp_path" in locals():
                    temp_path.unlink(missing_ok=True)
                if destination is not None and destination.is_dir():
                    (destination / filename).unlink(missing_ok=True)
                    destination.rmdir()
                status = 503 if exc.code == "PDF_ENGINE_UNAVAILABLE" else (
                    413 if exc.code in {"TOO_MANY_PAGES", "TOO_LARGE"} else
                    409 if exc.code == "NAME_CONFLICT" else 400
                )
                self.send(status, "application/json", json.dumps({"error": str(exc), "code": exc.code}).encode())
            except Timeout:
                if "temp_path" in locals():
                    temp_path.unlink(missing_ok=True)
                self.send(409, "application/json", b'{"error":"Another source upload is active."}')
            except (OSError, sqlite3.Error, TimeoutError):
                if "temp_path" in locals():
                    temp_path.unlink(missing_ok=True)
                if destination is not None and destination.is_dir():
                    (destination / filename).unlink(missing_ok=True)
                    destination.rmdir()
                self.send(503, "application/json", b'{"error":"PDF intake unavailable."}')

        def upload_textbook(self, series: Series, book_dir: Path, filename: str, length: int) -> None:
            """A textbook goes once into the shared sources/boards/... folder that the exam links to."""
            from vlp.sources.boards import boards_root
            from vlp.sources.source_destinations import board_book
            from vlp.util import sha256_file

            boards = boards_root(series.sources_root)
            temp_path: Path | None = None
            try:
                current = series.sources_root
                unsafe = current.is_symlink()
                for part in book_dir.relative_to(series.sources_root).parts:
                    current = current / part
                    unsafe = unsafe or current.is_symlink()
                if unsafe or not book_dir.resolve().is_relative_to(boards.resolve()):
                    raise SourceError("UNSAFE_DESTINATION", "The textbook folder is not safe to write to.")
                book_dir.mkdir(parents=True, exist_ok=True)
                temp_path = book_dir / (".upload-" + uuid.uuid4().hex + ".part")
                hasher = hashlib.sha256()
                remaining = length
                with temp_path.open("xb") as stream:
                    while remaining:
                        try:
                            chunk = self.rfile.read(min(1024 * 1024, remaining))
                        except TimeoutError:
                            chunk = b""
                        if not chunk:
                            raise SourceError("TRUNCATED_BODY", "The PDF upload ended before its declared length.")
                        stream.write(chunk)
                        hasher.update(chunk)
                        remaining -= len(chunk)
                pages, digest = validate_pdf(temp_path)
                if digest != hasher.hexdigest():
                    raise SourceError("UPLOAD_CHANGED", "The uploaded file changed while being checked.")
                target = book_dir / filename
                rel = target.relative_to(series.sources_root).as_posix()
                bparts = book_dir.relative_to(boards).parts
                project.output_dir.mkdir(parents=True, exist_ok=True)
                catalog_path = project.output_dir / "source-catalog.sqlite"
                with FileLock(str(project.output_dir / "dashboard-sources") + ".lock", timeout=5):
                    cat = SourceCatalog(catalog_path, series.sources_root, create=True)
                    cat.reconcile()
                    scope_spec = (
                        ScopeSpec(
                            scope="board",
                            resource_type="books",
                            level=bparts[1],
                            medium=bparts[2],
                            subject=bparts[3],
                        )
                        if len(bparts) == 4
                        else ScopeSpec(scope="board", resource_type="books")
                    )
                    existing_cat = cat.get_by_sha256(digest)
                    if existing_cat is not None and (series.sources_root / existing_cat["relative_path"]).is_file():
                        cat.register_existing(
                            existing_cat["relative_path"],
                            original_filename=filename,
                            primary_scope=scope_spec,
                            provenance=ProvenanceInput(
                                ingestion_method="dashboard_upload",
                                source_authority="user_upload",
                                channel_ref=series.name,
                                decision="duplicate",
                                reason=f"identical to existing {Path(existing_cat['relative_path']).name}",
                            ),
                        )
                        temp_path.unlink(missing_ok=True)
                        self.send(200, "application/json", json.dumps({
                            "status": "already there", "name": filename,
                            "path": existing_cat["relative_path"], "pages": pages,
                            "source_id": existing_cat["source_id"],
                        }).encode())
                        return
                    if target.is_symlink():
                        raise SourceError("UNSAFE_DESTINATION", "A file alias cannot be replaced.")
                    if target.is_file():
                        if sha256_file(target) != digest:
                            raise SourceError("NAME_CONFLICT", "A different textbook with this name is already there.")
                        cat.register_existing(
                            rel,
                            original_filename=filename,
                            primary_scope=scope_spec,
                            provenance=ProvenanceInput(
                                ingestion_method="dashboard_upload",
                                source_authority="user_upload",
                                channel_ref=series.name,
                                decision="duplicate",
                                reason=f"identical to existing {filename}",
                            ),
                        )
                        temp_path.unlink(missing_ok=True)
                        self.send(200, "application/json", json.dumps({
                            "status": "already there", "name": filename, "path": rel, "pages": pages,
                        }).encode())
                        return
                    dest_plan = (
                        board_book(series.sources_root, bparts[0], bparts[1], bparts[2], bparts[3], filename, digest=digest)
                        if len(bparts) == 4
                        else Path(rel)
                    )
                    res = cat.promote_and_register(
                        temp_path,
                        dest_plan,
                        original_filename=filename,
                        primary_scope=scope_spec,
                        provenance=ProvenanceInput(
                            ingestion_method="dashboard_upload",
                            source_authority="user_upload",
                            channel_ref=series.name,
                            decision="filed",
                        ),
                        verification_status="unverified",
                    )
                self.send(201, "application/json", json.dumps({
                    "status": "saved", "name": filename, "path": res.relative_path,
                    "pages": pages, "source_id": res.source_id,
                }).encode())
            except CatalogConflict:
                if temp_path is not None:
                    temp_path.unlink(missing_ok=True)
                self.send(409, "application/json", json.dumps({
                    "error": "A different textbook with this name is already there.", "code": "NAME_CONFLICT",
                }).encode())
            except SourceError as exc:
                if temp_path is not None:
                    temp_path.unlink(missing_ok=True)
                status = 503 if exc.code == "PDF_ENGINE_UNAVAILABLE" else (
                    413 if exc.code in {"TOO_MANY_PAGES", "TOO_LARGE"} else
                    409 if exc.code == "NAME_CONFLICT" else 400
                )
                self.send(status, "application/json", json.dumps({"error": str(exc), "code": exc.code}).encode())
            except (OSError, ValueError, Timeout):
                if temp_path is not None:
                    temp_path.unlink(missing_ok=True)
                self.send(503, "application/json", b'{"error":"The textbook could not be saved. Try again."}')

        def _read_source_json(self, *, max_bytes: int = 64 * 1024) -> dict[str, Any] | None:
            origin = f"http://127.0.0.1:{cast(HTTPServer, self.server).server_port}"
            if not self.valid_host() or self.headers.get_all("Origin") != [origin]:
                self.reject_upload(403, b'{"error":"Local origin required."}')
                return None
            supplied = self.headers.get_all("X-VLP-Token")
            if supplied is None or len(supplied) != 1 or not hmac.compare_digest(supplied[0].encode(), token.encode()):
                self.reject_upload(403, b'{"error":"Invalid upload request."}')
                return None
            if self.headers.get_content_type() != "application/json":
                self.reject_upload(415, b'{"error":"Send application/json."}')
                return None
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= max_bytes:
                    raise ValueError
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError
                return payload
            except (ValueError, UnicodeDecodeError, TimeoutError):
                self.reject_upload(400, b'{"error":"Invalid JSON payload."}')
                return None

        def preview_source(self) -> None:
            payload = self._read_source_json()
            if payload is None:
                return
            source_id = str(payload.get("id") or "")
            overrides = payload.get("overrides") or {}
            if not _ID.fullmatch(source_id) or not isinstance(overrides, dict):
                self.send(400, "application/json", b'{"error":"Provide a staged upload id and overrides object."}')
                return
            store = SourceStore(source_store_path)
            row = store.get(source_id)
            if row is None:
                self.send(404, "application/json", b'{"error":"Unknown staged source upload."}')
                return
            if row["status"] not in {"uploaded", "failed", "queued"}:
                self.send(409, "application/json", b'{"error":"Only staged or failed uploads can be edited."}')
                return
            staged_path = project.root / row["relative_path"]
            inbox_root = (project.root / "sources" / "inbox" / "dashboard").resolve()
            if not staged_path.is_file() or staged_path.is_symlink() or not staged_path.resolve().is_relative_to(inbox_root):
                self.send(409, "application/json", b'{"error":"Staged PDF is no longer available for preview."}')
                return
            try:
                series, _ = source_mapping(project, row["series"])
                cat_path = project.output_dir / "source-catalog.sqlite"
                cat = SourceCatalog(cat_path, series.sources_root, create=False)
                prev = build_upload_preview(
                    project, row["series"], staged_path, row["filename"],
                    requested_kind=str(overrides.get("kind") or row["kind"]),
                    overrides=overrides, catalog=cat,
                )
                cls = prev["classification"]
                resolved_kind = cls.get("kind") or row["kind"]
                proposed = prev.get("proposed_path") or ""
                updates: dict[str, Any] = {
                    "kind": resolved_kind,
                    "classification_json": json.dumps(cls),
                    "proposed_path": proposed,
                }
                if row["status"] == "failed":
                    updates["status"] = "uploaded"
                    updates["error_code"] = None
                store.update(source_id, **updates)
                updated = store.get(source_id)
                self.send(200, "application/json", json.dumps({
                    "id": source_id,
                    "preview": prev,
                    "item": public_source(updated) if updated else None,
                }).encode())
            except (SourceError, ValueError) as exc:
                self.send(400, "application/json", json.dumps({"error": str(exc)}).encode())
            except (OSError, sqlite3.Error):
                self.send(503, "application/json", b'{"error":"Preview unavailable."}')

        def _spawn_source_batch(self, batch_id: str, *, ocr: bool = False, ocr_lang: str = "eng") -> tuple[int, dict[str, Any]]:
            nonlocal child
            if ocr and (not re.fullmatch(r"[A-Za-z+_-]{1,32}", ocr_lang) or not shutil.which("tesseract")):
                return 400, {"error": "OCR language or Tesseract is unavailable"}
            with controls:
                if child is not None and child.poll() is None:
                    return 409, {"error": "Another dashboard job is active"}
                project.output_dir.mkdir(parents=True, exist_ok=True)
                try:
                    with FileLock(str(project.output_dir / "autopilot.db") + ".lock", timeout=0):
                        pass
                except Timeout:
                    return 409, {"error": "Another job holds the project lock"}
                argv = [
                    sys.executable, "-m", "vlp.dashboard.sources_worker",
                    "--root", str(project.root.resolve()), "--batch", batch_id,
                ]
                if ocr:
                    argv.extend(["--ocr", "--ocr-lang", ocr_lang])
                try:
                    child = subprocess.Popen(
                        argv, cwd=project.root, stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    )
                except OSError:
                    return 503, {"error": "Could not start source worker"}
            return 202, {"batch_id": batch_id, "status": "processing"}

        def confirm_source_batch(self) -> None:
            payload = self._read_source_json()
            if payload is None:
                return
            batch_id = str(payload.get("batch_id") or "")
            series_key = str(payload.get("series") or "")
            if not _ID.fullmatch(batch_id) or not IDENT.fullmatch(series_key):
                self.send(400, "application/json", b'{"error":"Provide valid batch_id and series."}')
                return
            store = SourceStore(source_store_path)
            batch = store.get_batch(batch_id)
            if batch is None or batch["series"] != series_key:
                self.send(404, "application/json", b'{"error":"Unknown source batch."}')
                return
            raw_ids = payload.get("ids")
            wanted = set(raw_ids) if isinstance(raw_ids, list) else None
            rows = store.list_batch(batch_id)
            queued = 0
            for row in rows:
                if wanted is not None and row["id"] not in wanted:
                    continue
                if row["status"] in {"uploaded", "failed"}:
                    store.update(row["id"], status="queued", error_code=None)
                    queued += 1
            if queued == 0:
                self.send(409, "application/json", b'{"error":"No staged items ready to confirm."}')
                return
            store.update_batch(batch_id, "confirmed")
            code, resp = self._spawn_source_batch(
                batch_id,
                ocr=bool(payload.get("ocr")),
                ocr_lang=str(payload.get("ocr_lang") or "eng"),
            )
            if code != 202:
                store.update_batch(batch_id, "staging")
            resp["queued"] = queued
            self.send(code, "application/json", json.dumps(resp).encode())

        def cancel_source_batch(self) -> None:
            payload = self._read_source_json()
            if payload is None:
                return
            batch_id = str(payload.get("batch_id") or "")
            if not _ID.fullmatch(batch_id):
                self.send(400, "application/json", b'{"error":"Invalid batch_id."}')
                return
            store = SourceStore(source_store_path)
            try:
                summary = store.cancel_batch(batch_id, project.root)
            except SourceError as exc:
                self.send(404, "application/json", json.dumps({"error": str(exc)}).encode())
                return
            self.send(200, "application/json", json.dumps(summary).encode())

        def retry_source_batch(self) -> None:
            payload = self._read_source_json()
            if payload is None:
                return
            batch_id = str(payload.get("batch_id") or "")
            if not _ID.fullmatch(batch_id):
                self.send(400, "application/json", b'{"error":"Invalid batch_id."}')
                return
            store = SourceStore(source_store_path)
            try:
                store.retry_failed_batch(batch_id)
            except SourceError as exc:
                status = 404 if exc.code == "UNKNOWN_BATCH" else 409
                self.send(status, "application/json", json.dumps({"error": str(exc), "code": exc.code}).encode())
                return
            code, resp = self._spawn_source_batch(
                batch_id,
                ocr=bool(payload.get("ocr")),
                ocr_lang=str(payload.get("ocr_lang") or "eng"),
            )
            self.send(code, "application/json", json.dumps(resp).encode())

        def _resolve_v2_lesson_path(
            self,
            *,
            raw_path: str | None = None,
            raw_id: str | None = None,
            series_key: str | None = None,
            episode_id: str | None = None,
        ) -> Path:
            if not raw_path and series_key and episode_id:
                try:
                    series_obj = project.series(series_key)
                    candidate = series_obj.lesson_path(episode_id)
                    if candidate.is_file():
                        return candidate
                except (ConfigError, ValueError):
                    pass
            return resolve_workspace_lesson_path(
                project.root,
                path=raw_path or None,
                lesson_id=raw_id or episode_id or None,
            )

        def get_v2_editor_lesson(self, query: dict[str, list[str]]) -> None:
            raw_path = query.get("path", [""])[0]
            raw_id = query.get("lesson_id", [""])[0]
            series_key = query.get("series", [""])[0]
            episode_id = query.get("episode", [""])[0]
            planner_ctx: dict[str, Any] = {}
            for key in (
                "exam", "class_level", "subject", "series_id", "lesson_id",
                "status_filter", "source_mode_filter", "search_query", "return_view",
            ):
                val = query.get(key, [""])[0]
                if val:
                    planner_ctx[key] = val
            if "series_id" not in planner_ctx and query.get("series", [""])[0]:
                planner_ctx["series_id"] = query["series"][0]
            try:
                lesson_path = self._resolve_v2_lesson_path(
                    raw_path=raw_path or None,
                    raw_id=raw_id or None,
                    series_key=series_key or None,
                    episode_id=episode_id or None,
                )
                result = load_lesson_editor_payload(
                    lesson_path,
                    planner_context=planner_ctx or None,
                )
            except WorkflowPathError as exc:
                self.json_reply(exc.status, {"error": exc.message})
                return
            except FileNotFoundError as exc:
                self.json_reply(404, {"error": str(exc)})
                return
            except (SlideEditorError, ValueError) as exc:
                self.json_reply(400, {"error": str(exc)})
                return
            self.json_reply(200, result)

        def get_v2_coverage(self, query: dict[str, list[str]]) -> None:
            search = query.get("query", query.get("search", [""]))[0]
            status = query.get("status", [""])[0] or None
            subject = query.get("subject", [""])[0] or None
            exam = query.get("exam", [""])[0] or None
            source_mode = query.get("source_mode", [""])[0] or None
            sort_by = query.get("sort_by", ["item_id"])[0] or "item_id"
            sort_desc = query.get("sort_desc", ["false"])[0].strip().lower() in {"1", "true", "yes"}
            try:
                page = int(query.get("page", ["1"])[0])
                page_size = int(query.get("page_size", ["25"])[0])
                if page < 1 or not 1 <= page_size <= 200:
                    raise ValueError("Page must be at least 1 and page_size must be between 1 and 200.")
                result = get_coverage_workspace_payload(
                    project.root,
                    query=search,
                    status=status,
                    subject=subject,
                    exam=exam,
                    source_mode=source_mode,
                    page=page,
                    page_size=page_size,
                    sort_by=sort_by,
                    sort_desc=sort_desc,
                )
            except ValueError as exc:
                self.json_reply(400, {"error": str(exc)})
                return
            self.json_reply(200, result)

        def post_v2_slide_edit(self) -> None:
            payload = self._read_source_json()
            if payload is None:
                return
            raw_path = str(payload.get("path") or "").strip() or None
            raw_id = str(payload.get("lesson_id") or "").strip() or None
            series_key = str(payload.get("series") or "").strip() or None
            episode_id = str(payload.get("episode") or "").strip() or None
            slide_id = str(payload.get("slide_id") or "").strip()
            expected_revision = str(payload.get("expected_revision") or "")
            patch = payload.get("patch")
            if not slide_id or not isinstance(patch, dict):
                self.json_reply(400, {"error": "Provide slide_id and a patch object of field changes."})
                return
            try:
                lesson_path = self._resolve_v2_lesson_path(
                    raw_path=raw_path,
                    raw_id=raw_id,
                    series_key=series_key,
                    episode_id=episode_id,
                )
                result = save_slide_edit_workflow(
                    lesson_path,
                    slide_id,
                    patch,
                    expected_revision,
                    lock_owner=str(payload["lock_owner"]) if payload.get("lock_owner") is not None else None,
                    current_lock_owner=(
                        str(payload["current_lock_owner"])
                        if payload.get("current_lock_owner") is not None
                        else None
                    ),
                    renderer_id=str(payload.get("renderer_id") or "pillow_ffmpeg"),
                    voice_id=str(payload.get("voice_id") or ""),
                    theme_id=str(payload.get("theme_id") or "chai_hybrid"),
                    editor_actor=str(payload.get("editor_actor") or "owner"),
                    reason=str(payload.get("reason") or ""),
                )
                if payload.get("rerender"):
                    result["rerender"] = rerender_dirty_chunks_workflow(
                        project,
                        lesson_path,
                        result.get("dirty_chunk_ids") or [slide_id],
                        series_key=series_key,
                        episode_id=episode_id,
                    )
            except WorkflowPathError as exc:
                self.json_reply(exc.status, {"error": exc.message})
                return
            except (FileNotFoundError, SlideNotFoundError) as exc:
                self.json_reply(404, {"error": str(exc)})
                return
            except SlideEditConflictError as exc:
                self.json_reply(409, {"error": str(exc)})
                return
            except (
                SlideReadOnlyError,
                SlideStructuralChangeError,
                SlideFieldValidationError,
                SlideEditorError,
                ValueError,
            ) as exc:
                self.json_reply(400, {"error": str(exc)})
                return
            self.json_reply(200, result)

        def post_v2_slide_quick_action(self) -> None:
            payload = self._read_source_json()
            if payload is None:
                return
            raw_path = str(payload.get("path") or "").strip() or None
            raw_id = str(payload.get("lesson_id") or "").strip() or None
            series_key = str(payload.get("series") or "").strip() or None
            episode_id = str(payload.get("episode") or "").strip() or None
            slide_id = str(payload.get("slide_id") or "").strip()
            action_id = str(payload.get("action_id") or "").strip()
            expected_revision = str(payload.get("expected_revision") or "")
            action_payload = payload.get("payload")
            if not slide_id or not action_id:
                self.json_reply(400, {"error": "Provide slide_id and action_id for the quick action."})
                return
            if action_payload is not None and not isinstance(action_payload, dict):
                self.json_reply(400, {"error": "Quick action payload must be a JSON object."})
                return
            try:
                lesson_path = self._resolve_v2_lesson_path(
                    raw_path=raw_path,
                    raw_id=raw_id,
                    series_key=series_key,
                    episode_id=episode_id,
                )
                result = apply_quick_action_workflow(
                    lesson_path,
                    slide_id,
                    action_id,
                    expected_revision,
                    payload=action_payload,
                    lock_owner=str(payload["lock_owner"]) if payload.get("lock_owner") is not None else None,
                    current_lock_owner=(
                        str(payload["current_lock_owner"])
                        if payload.get("current_lock_owner") is not None
                        else None
                    ),
                    renderer_id=str(payload.get("renderer_id") or "pillow_ffmpeg"),
                    voice_id=str(payload.get("voice_id") or ""),
                    theme_id=str(payload.get("theme_id") or "chai_hybrid"),
                    editor_actor=str(payload.get("editor_actor") or "owner"),
                )
                if payload.get("rerender"):
                    result["rerender"] = rerender_dirty_chunks_workflow(
                        project,
                        lesson_path,
                        result.get("dirty_chunk_ids") or [slide_id],
                        series_key=series_key,
                        episode_id=episode_id,
                    )
            except WorkflowPathError as exc:
                self.json_reply(exc.status, {"error": exc.message})
                return
            except (FileNotFoundError, SlideNotFoundError) as exc:
                self.json_reply(404, {"error": str(exc)})
                return
            except SlideEditConflictError as exc:
                self.json_reply(409, {"error": str(exc)})
                return
            except (
                SlideReadOnlyError,
                SlideStructuralChangeError,
                SlideFieldValidationError,
                SlideEditorError,
                ValueError,
            ) as exc:
                self.json_reply(400, {"error": str(exc)})
                return
            self.json_reply(200, result)

        def post_v2_slide_recheck(self) -> None:
            payload = self._read_source_json()
            if payload is None:
                return
            raw_id = str(payload.get("id") or payload.get("path") or "").strip() or None
            series_key = str(payload.get("series") or "").strip() or None
            episode_id = str(payload.get("episode") or "").strip() or None
            slide_id = str(payload.get("slide_id") or "").strip()
            if not slide_id:
                self.json_reply(400, {"error": "slide_id is required."})
                return
            try:
                lesson_path = self._resolve_v2_lesson_path(
                    raw_id=raw_id,
                    series_key=series_key,
                    episode_id=episode_id,
                )
                from vlp.dashboard.editor_workflow import recheck_slide_truth

                result = recheck_slide_truth(
                    lesson_path,
                    slide_id,
                    authoring_mode=str(payload.get("authoring_mode") or "deterministic"),
                    provider=str(payload.get("provider") or ""),
                    external_consent=bool(payload.get("external_consent", False)),
                )
            except WorkflowPathError as exc:
                self.json_reply(exc.status, {"error": str(exc)})
                return
            except (SlideEditorError, ValueError) as exc:
                self.json_reply(400, {"error": str(exc)})
                return
            self.json_reply(200, result)

        def post_v2_editor_rerender(self) -> None:
            payload = self._read_source_json()
            if payload is None:
                return
            raw_path = str(payload.get("path") or "").strip() or None
            raw_id = str(payload.get("lesson_id") or "").strip() or None
            series_key = str(payload.get("series") or "").strip() or None
            episode_id = str(payload.get("episode") or "").strip() or None
            dirty = payload.get("dirty_chunk_ids")
            dirty_ids = [str(x) for x in dirty] if isinstance(dirty, list) else None
            try:
                lesson_path = self._resolve_v2_lesson_path(
                    raw_path=raw_path,
                    raw_id=raw_id,
                    series_key=series_key,
                    episode_id=episode_id,
                )
                result = rerender_dirty_chunks_workflow(
                    project,
                    lesson_path,
                    dirty_ids,
                    series_key=series_key,
                    episode_id=episode_id,
                    no_stitch=bool(payload.get("no_stitch")),
                )
            except WorkflowPathError as exc:
                self.json_reply(exc.status, {"error": exc.message})
                return
            except FileNotFoundError as exc:
                self.json_reply(404, {"error": str(exc)})
                return
            except ValueError as exc:
                self.json_reply(400, {"error": str(exc)})
                return
            self.json_reply(200, result)

        def get_v2_prep_catalog(self, query: dict[str, list[str]]) -> None:
            exam = query.get("exam", [""])[0]
            subject = query.get("subject", [""])[0]
            result = list_prep_catalog(project, exam=exam, subject=subject, force_refresh=query.get("refresh") == ["1"])
            self.json_reply(200, result)

        def get_v2_prep_objective(self, query: dict[str, list[str]]) -> None:
            series_key = query.get("series", [""])[0]
            episode_id = query.get("episode", [""])[0]
            try:
                result = inspect_objective(project, series_key, episode_id)
            except PrepWorkspaceError as exc:
                self.json_reply(exc.status, {"error": exc.message})
                return
            self.json_reply(200, result)

        def get_v2_prep_bulk(self, query: dict[str, list[str]]) -> None:
            series_key = query.get("series", [""])[0]
            try:
                result = load_bulk_prep_status(project, series_key)
            except PrepWorkspaceError as exc:
                self.json_reply(exc.status, {"error": exc.message})
                return
            self.json_reply(200, result)

        def post_v2_prep_prepare(self) -> None:
            payload = self._read_source_json()
            if payload is None:
                return
            series_key = str(payload.get("series") or "").strip()
            episode_id = str(payload.get("episode") or "").strip()
            force = bool(payload.get("force", False))
            try:
                result = prepare_objective_workspace(project, series_key, episode_id, force=force)
            except PrepWorkspaceError as exc:
                self.json_reply(exc.status, {"error": exc.message})
                return
            self.json_reply(200, result)

        def get_ollama_status(self) -> None:
            from vlp.ai.ollama_explainer import check_ollama_status

            self.json_reply(200, check_ollama_status())

        def get_ai_status(self) -> None:
            from vlp.ai.ai_enhancer import enhancement_status
            from vlp.ai.cloud_explainer import cloud_ai_status
            from vlp.ai.ollama_explainer import check_ollama_status

            self.json_reply(
                200,
                {
                    "ollama": check_ollama_status(),
                    "cloud": cloud_ai_status(),
                    "enhancer": enhancement_status(),
                },
            )

        def get_v2_capabilities(self) -> None:
            from vlp.ai.ai_enhancer import enhancement_status
            from vlp.dashboard.prep_workspace import UPGRADE_MODES
            from vlp.lessons.teaching_styles import DEFERRED_CAPABILITIES, list_teaching_styles
            from vlp.visuals.visual_asset_router import REUSABLE_ASSET_LIBRARY_STATUS
            from vlp.visuals.visual_engine import visual_engine_status

            self.json_reply(
                200,
                {
                    "authoring": enhancement_status(),
                    "teaching_styles": list_teaching_styles(),
                    "visual_engines": visual_engine_status(),
                    "visual_library": dict(REUSABLE_ASSET_LIBRARY_STATUS),
                    "upgrade_modes": [{"id": k, **v} for k, v in UPGRADE_MODES.items()],
                    "deferred_capabilities": dict(DEFERRED_CAPABILITIES),
                },
            )

        def post_voices_series(self) -> None:
            import yaml  # type: ignore[import-untyped]

            from vlp.audio.voice_presets import apply_voice_preset, get_voice_preset, missing_voice_key

            payload = self._read_source_json()
            if payload is None:
                return
            series_key = str(payload.get("series") or "").strip()
            preset_id = str(payload.get("preset") or "").strip()
            if not IDENT.fullmatch(series_key):
                self.json_reply(400, {"error": "Invalid series identifier."})
                return
            preset = get_voice_preset(preset_id)
            if preset is None:
                self.json_reply(404, {"error": f"Unknown voice preset '{preset_id}'."})
                return
            series_path = project.root / "content" / "series" / f"{series_key}.yaml"
            if series_path.is_symlink() or not series_path.is_file():
                self.json_reply(404, {"error": "Series not found."})
                return
            try:
                expected = payload.get("revision")
                if expected and Plan(project, series_key).rev != expected:
                    self.json_reply(409, {"error": "Planner changed. Refresh before saving a voice."})
                    return
                raw = yaml.safe_load(series_path.read_text(encoding="utf-8")) or {}
                if not isinstance(raw, dict):
                    raw = {}
                lang = str(raw.get("language") or preset.get("lang") or "mr")
                if lang.lower()[:2] != preset["lang"]:
                    self.json_reply(400, {"error": "Voice language does not match series."})
                    return
                missing = missing_voice_key(preset["provider"])
                if missing:
                    self.json_reply(400, {"error": f"Set {missing} in .env and restart VLP."})
                    return
                raw["voice_preset"] = preset["id"]
                raw_style = raw.get("style")
                style_dict: dict[str, Any] = dict(raw_style) if isinstance(raw_style, dict) else {}
                raw["style"] = apply_voice_preset(style_dict, lang, preset["id"])
                series_path.write_text(
                    yaml.safe_dump(raw, sort_keys=False, allow_unicode=True),
                    encoding="utf-8",
                    newline="\n",
                )
            except (OSError, ValueError, yaml.YAMLError) as exc:
                self.json_reply(500, {"error": f"Could not save voice preset: {exc}"})
                return
            self.json_reply(200, {"ok": True, "series": series_key, "preset": preset["id"],
                                  "label": preset["label"], "revision": Plan(project, series_key).rev})

        def post_v2_prep_cloud_fill(self) -> None:
            from vlp.dashboard.prep_workspace import fill_missing_explanations_with_cloud

            payload = self._read_source_json()
            if payload is None:
                return
            if payload.get("consent") is not True:
                self.json_reply(
                    400,
                    {"error": "User consent is required before sending lesson prompts to a cloud AI provider."},
                )
                return
            raw_model = payload.get("model")
            model = raw_model.strip() if isinstance(raw_model, str) and raw_model.strip() else None
            try:
                result = fill_missing_explanations_with_cloud(
                    project,
                    str(payload.get("series") or "").strip(),
                    str(payload.get("episode") or "").strip(),
                    provider=str(payload.get("provider") or "").strip(),
                    model=model,
                    consent=True,
                )
            except PrepWorkspaceError as exc:
                self.json_reply(exc.status, {"error": exc.message, **human_gate_flags()})
                return
            self.json_reply(200, result)

        def post_v2_prep_draft_mcq(self) -> None:
            from vlp.dashboard.prep_workspace import draft_practice_mcq_for_objective

            payload = self._read_source_json()
            if payload is None:
                return
            provider = str(payload.get("provider") or "ollama").strip().lower() or "ollama"
            consent = payload.get("consent") is True
            if provider != "ollama" and not consent:
                self.json_reply(
                    400,
                    {"error": "User consent is required before sending lesson prompts to a cloud AI provider."},
                )
                return
            raw_model = payload.get("model")
            model = raw_model.strip() if isinstance(raw_model, str) and raw_model.strip() else None
            try:
                result = draft_practice_mcq_for_objective(
                    project,
                    str(payload.get("series") or "").strip(),
                    str(payload.get("episode") or "").strip(),
                    provider=provider,
                    model=model,
                    consent=consent,
                )
            except PrepWorkspaceError as exc:
                self.json_reply(exc.status, {"error": exc.message, **human_gate_flags()})
                return
            self.json_reply(200, result)

        def post_v2_prep_web_research(self) -> None:
            from vlp.dashboard.prep_workspace import run_web_research_for_objective

            payload = self._read_source_json()
            if payload is None:
                return
            if payload.get("consent") is not True:
                self.json_reply(
                    400,
                    {"error": "User consent is required before searching the web for topic context."},
                )
                return
            try:
                result = run_web_research_for_objective(
                    project,
                    str(payload.get("series") or "").strip(),
                    str(payload.get("episode") or "").strip(),
                    consent=True,
                    force_web=bool(payload.get("force_web")),
                )
            except PrepWorkspaceError as exc:
                self.json_reply(exc.status, {"error": exc.message, **human_gate_flags()})
                return
            self.json_reply(200, result)

        def post_v2_prep_evidence_draft(self) -> None:
            from vlp.ai import cloud_explainer
            from vlp.dashboard.prep_workspace import draft_evidence_for_objective

            payload = self._read_source_json()
            if payload is None:
                return
            provider = str(payload.get("provider") or "ollama").strip().lower()
            consent = payload.get("consent") is True
            if provider in cloud_explainer.CLOUD_PROVIDERS and not consent:
                self.json_reply(
                    400,
                    {"error": "User consent is required before sending passage excerpts to a cloud AI provider."},
                )
                return
            raw_model = payload.get("model")
            model = raw_model.strip() if isinstance(raw_model, str) and raw_model.strip() else None
            raw_fallback = payload.get("fallback_ollama_model")
            fallback_model = raw_fallback.strip() if isinstance(raw_fallback, str) and raw_fallback.strip() else None
            try:
                result = draft_evidence_for_objective(
                    project,
                    str(payload.get("series") or "").strip(),
                    str(payload.get("episode") or "").strip(),
                    provider=provider,
                    model=model,
                    consent=consent,
                    fallback_ollama_model=fallback_model,
                )
            except PrepWorkspaceError as exc:
                self.json_reply(exc.status, {"error": exc.message, **human_gate_flags()})
                return
            self.json_reply(200, result)

        def post_ollama_pull(self) -> None:
            from vlp.ai.ollama_explainer import pull_ollama_model

            payload = self._read_source_json()
            if payload is None:
                return
            if payload.get("consent") is not True:
                self.json_reply(400, {"error": "User consent is required before downloading a model."})
                return
            model_name = str(payload.get("model") or "").strip()
            res = pull_ollama_model(model_name)
            status_code = 200 if res.get("ok") else (400 if res.get("status") == "rejected" else 503)
            self.json_reply(status_code, res)

        def post_v2_prep_ollama_fill(self) -> None:
            from vlp.dashboard.prep_workspace import fill_missing_explanations_with_ollama

            payload = self._read_source_json()
            if payload is None:
                return
            raw_model = payload.get("model")
            model = raw_model.strip() if isinstance(raw_model, str) and raw_model.strip() else None
            try:
                result = fill_missing_explanations_with_ollama(
                    project,
                    str(payload.get("series") or "").strip(),
                    str(payload.get("episode") or "").strip(),
                    model=model,
                )
            except PrepWorkspaceError as exc:
                self.json_reply(exc.status, {"error": exc.message, **human_gate_flags()})
                return
            self.json_reply(200, result)

        def post_v2_prep_edits(self) -> None:
            payload = self._read_source_json()
            if payload is None:
                return
            series_key = str(payload.get("series") or "").strip()
            episode_id = str(payload.get("episode") or "").strip()
            edits = payload.get("edits")
            reviewer = str(payload.get("reviewer") or "teacher").strip() or "teacher"
            save_to_bank = bool(payload.get("save_to_bank", False))
            if not isinstance(edits, dict) or not edits:
                self.json_reply(400, {"error": "Provide at least one field edit to save."})
                return
            try:
                result = save_objective_field_edits(
                    project,
                    series_key,
                    episode_id,
                    edits,
                    reviewer=reviewer,
                    save_to_bank=save_to_bank,
                )
            except PrepWorkspaceError as exc:
                self.json_reply(exc.status, {"error": exc.message})
                return
            self.json_reply(200, result)

        def post_v2_prep_build(self) -> None:
            payload = self._read_source_json()
            if payload is None:
                return
            series_key = str(payload.get("series") or "").strip()
            episode_id = str(payload.get("episode") or "").strip()
            force = bool(payload.get("force", False))
            raw_style = payload.get("teaching_style")
            teaching_style = str(raw_style).strip() if isinstance(raw_style, str) and raw_style.strip() else None
            try:
                result = build_objective_lesson_preview(
                    project, series_key, episode_id, force=force, teaching_style=teaching_style
                )
            except PrepWorkspaceError as exc:
                self.json_reply(exc.status, {"error": exc.message})
                return
            self.json_reply(200, result)

        def post_v2_prep_upgrade_plan(self) -> None:
            from vlp.dashboard.prep_workspace import plan_episode_upgrade

            payload = self._read_source_json()
            if payload is None:
                return
            raw_chunks = payload.get("chunk_ids")
            chunk_ids = [str(c).strip() for c in raw_chunks if str(c).strip()] if isinstance(raw_chunks, list) else None
            try:
                result = plan_episode_upgrade(
                    project,
                    str(payload.get("series") or "").strip(),
                    str(payload.get("episode") or "").strip(),
                    str(payload.get("mode") or "").strip(),
                    teaching_style=str(payload.get("teaching_style") or "").strip() or None,
                    theme=str(payload.get("theme") or "").strip() or None,
                    voice=str(payload.get("voice") or "").strip() or None,
                    chunk_ids=chunk_ids,
                )
            except PrepWorkspaceError as exc:
                self.json_reply(exc.status, {"error": exc.message})
                return
            self.json_reply(200, result)

        def post_v2_prep_backup_revision(self) -> None:
            from vlp.dashboard.prep_workspace import backup_existing_revision

            payload = self._read_source_json()
            if payload is None:
                return
            try:
                result = backup_existing_revision(
                    project,
                    str(payload.get("series") or "").strip(),
                    str(payload.get("episode") or "").strip(),
                    reason=str(payload.get("reason") or "pre-upgrade"),
                )
            except PrepWorkspaceError as exc:
                self.json_reply(exc.status, {"error": exc.message})
                return
            self.json_reply(200, result)

        def post_v2_prep_produce(self) -> None:
            nonlocal child
            payload = self._read_source_json()
            if payload is None:
                return
            series_key = str(payload.get("series") or "").strip()
            episode_id = str(payload.get("episode") or "").strip()
            tts = str(payload.get("tts") or "").strip()
            try:
                check = check_video_production_eligibility(project, series_key, episode_id)
            except PrepWorkspaceError as exc:
                self.json_reply(exc.status, {"error": exc.message})
                return
            if not check["eligible"]:
                self.json_reply(409, {"status": "blocked", **check})
                return
            with controls:
                if child is not None and child.poll() is None:
                    self.json_reply(
                        409,
                        {"error": "Another production worker is already running.", **human_gate_flags()},
                    )
                    return
                project.output_dir.mkdir(parents=True, exist_ok=True)
                try:
                    with FileLock(str(project.output_dir / "autopilot.db") + ".lock", timeout=0):
                        plan = Plan(project, series_key)
                        change_fields = {
                            "action": "run_selected",
                            "rev": plan.rev,
                            "episodes": json.dumps([episode_id]),
                            "voice": tts or "edge",
                        }
                        new_run_id = plan.change(change_fields)
                    if not new_run_id:
                        self.json_reply(
                            409,
                            {"error": "Production batch could not be queued for this objective.", **human_gate_flags()},
                        )
                        return
                    child = subprocess.Popen(
                        command(project.root, "resume", new_run_id, plan.redo),
                        cwd=project.root,
                        stdin=subprocess.DEVNULL,
                    )
                except Timeout:
                    self.json_reply(409, {"error": "Another batch holds the project lock.", **human_gate_flags()})
                    return
                except (PlanError, PageError, ValueError, KeyError) as exc:
                    self.json_reply(409, {"error": str(exc), **human_gate_flags()})
                    return
                except (OSError, sqlite3.Error, WorkflowError):
                    self.json_reply(503, {"error": "Workflow unavailable.", **human_gate_flags()})
                    return
            self.json_reply(
                202,
                {
                    "status": "queued",
                    "run_id": new_run_id,
                    "series": series_key,
                    "episode_id": episode_id,
                    **human_gate_flags(),
                },
            )

        def post_v2_prep_bulk(self) -> None:
            payload = self._read_source_json()
            if payload is None:
                return
            series_key = str(payload.get("series") or "").strip()
            force = bool(payload.get("force", False))
            resume = bool(payload.get("resume", True))
            try:
                result = prepare_series_batch(project, series_key, force=force, resume=resume)
            except PrepWorkspaceError as exc:
                self.json_reply(exc.status, {"error": exc.message})
                return
            self.json_reply(200, result)

        def post_v2_prep_bulk_draft(self) -> None:
            payload = self._read_source_json()
            if payload is None:
                return
            series_key = str(payload.get("series") or "").strip()
            provider = str(payload.get("provider") or "ollama").strip().lower() or "ollama"
            consent = payload.get("consent") is True
            if provider != "ollama" and not consent:
                self.json_reply(
                    400,
                    {"error": "User consent is required before sending series prompts to a cloud AI provider."},
                )
                return
            raw_model = payload.get("model")
            model = raw_model.strip() if isinstance(raw_model, str) and raw_model.strip() else None
            try:
                result = bulk_draft_missing_explanations(
                    project,
                    series_key,
                    provider=provider,
                    model=model,
                    consent=consent,
                )
            except PrepWorkspaceError as exc:
                self.json_reply(exc.status, {"error": exc.message, **human_gate_flags()})
                return
            self.json_reply(200, result)

        def get_studio_series(self, query: dict[str, list[str]] | None = None) -> None:
            force_refresh = bool(query and query.get("refresh") == ["1"])
            self.json_reply(200, list_studio_series(project, force_refresh=force_refresh))

        def get_studio_topic_status(self, query: dict[str, list[str]]) -> None:
            series_key = query.get("series", [""])[0]
            episode_id = query.get("episode", [""])[0]
            try:
                result = get_studio_topic_status(project, series_key, episode_id)
            except StudioError as exc:
                self.json_reply(exc.status, {"error": exc.message})
                return
            self.json_reply(200, result)

        def get_studio_publish_preview(self, query: dict[str, list[str]]) -> None:
            series_key = query.get("series", [""])[0]
            episode_id = query.get("episode", [""])[0]
            try:
                result = get_studio_publish_preview(project, series_key, episode_id)
            except StudioError as exc:
                self.json_reply(exc.status, {"error": exc.message})
                return
            self.json_reply(200, result)

        def post_syllabus_parse(self) -> None:
            import base64

            from vlp.sources.syllabus_import import parse_syllabus_bytes

            payload = self._read_source_json(max_bytes=22 * 1024 * 1024)
            if payload is None:
                return
            filename = str(payload.get("filename") or "syllabus").strip()
            raw_b64 = payload.get("content_base64")
            raw_text = payload.get("content_text")
            try:
                if isinstance(raw_b64, str) and raw_b64:
                    data = base64.b64decode(raw_b64, validate=True)
                elif isinstance(raw_text, str):
                    data = raw_text.encode("utf-8")
                else:
                    raise ValueError("Upload a syllabus file (PDF, image, Excel .xlsx, CSV, JSON, or TXT).")
                result = parse_syllabus_bytes(
                    filename,
                    data,
                    language=str(payload.get("language") or "mr"),
                    vision_consent=bool(payload.get("vision_consent")),
                )
            except (ValueError, OSError) as exc:
                self.json_reply(400, {"error": str(exc)})
                return
            self.json_reply(200, result)

        def post_syllabus_save(self) -> None:
            from vlp.dashboard.cache import invalidate_cache
            from vlp.dashboard.series_setup import (
                SetupError,
                ensure_series_from_sources,
                sync_series_syllabus_episodes,
            )
            from vlp.lessons.lesson import LessonError
            from vlp.sources.syllabus import save_syllabus_json

            payload = self._read_source_json(max_bytes=4 * 1024 * 1024)
            if payload is None:
                return
            exam = str(payload.get("exam") or "").strip()
            klass = str(payload.get("class") or "").strip()
            paper = str(payload.get("paper") or "").strip()
            subject = str(payload.get("subject") or "").strip()
            language = str(payload.get("language") or "").strip() or None
            spec = payload.get("spec")
            if not all((exam, klass, paper, subject)):
                self.json_reply(400, {"error": "Select exam, class, paper, and subject first."})
                return
            if not isinstance(spec, dict):
                self.json_reply(400, {"error": "Missing syllabus specification."})
                return
            sources_root = (project.root / "sources").resolve()
            syl_path = (sources_root / exam / klass / paper / subject / "syllabus" / "syllabus.json").resolve()
            if not syl_path.is_relative_to(sources_root):
                self.json_reply(400, {"error": "Invalid syllabus scope path."})
                return
            try:
                saved = save_syllabus_json(syl_path, spec)
                series_key = str(payload.get("series_key") or "").strip()
                notes: list[str] = []
                if not series_key:
                    series_key, _created, _msg = ensure_series_from_sources(
                        project, exam, klass, paper, subject, language=language, populate_syllabus=True
                    )
                if series_key:
                    notes = sync_series_syllabus_episodes(project, series_key)
            except (LessonError, SetupError, OSError, ValueError) as exc:
                self.json_reply(400, {"error": str(exc)})
                return
            invalidate_cache()
            total_subtopics = sum(len(u.get("subtopics") or []) for u in saved.get("units") or [])
            self.json_reply(200, {
                "ok": True,
                "series": series_key,
                "syllabus_path": str(syl_path.relative_to(project.root)),
                "unit_count": len(saved.get("units") or []),
                "subtopic_count": total_subtopics,
                "notes": notes,
                "message": f"Saved syllabus ({total_subtopics} sub-topics) and synced {series_key}.",
            })

        def post_studio_series_create(self) -> None:
            from vlp.dashboard.cache import invalidate_cache

            payload = self._read_source_json(max_bytes=68 * 1024 * 1024)
            if payload is None:
                return
            try:
                result = create_studio_series(project, payload)
            except StudioError as exc:
                self.json_reply(exc.status, {"error": exc.message, **human_gate_flags()})
                return
            invalidate_cache()
            self.json_reply(201 if result.get("created") else 200, result)

        def post_studio_topic_confirm_mcqs(self) -> None:
            from vlp.dashboard.studio import confirm_studio_mcq_answers

            payload = self._read_source_json()
            if payload is None:
                return
            try:
                result = confirm_studio_mcq_answers(project, payload)
            except StudioError as exc:
                self.json_reply(exc.status, {"error": exc.message, **human_gate_flags()})
                return
            self.json_reply(200, result)

        def post_studio_topic_run(self) -> None:
            nonlocal child
            payload = self._read_source_json()
            if payload is None:
                return

            def queue_render(s_key: str, ep_id: str, tts_voice: str) -> tuple[str | None, str | None]:
                nonlocal child
                with controls:
                    if child is not None and child.poll() is None:
                        return None, "Another production worker is already running."
                    project.output_dir.mkdir(parents=True, exist_ok=True)
                    try:
                        with FileLock(str(project.output_dir / "autopilot.db") + ".lock", timeout=0):
                            plan = Plan(project, s_key)
                            change_fields: dict[str, str] = {
                                "action": "run_selected",
                                "rev": plan.rev,
                                "episodes": json.dumps([ep_id]),
                                "voice": tts_voice or "edge",
                            }
                            try:
                                new_run_id = plan.change(change_fields)
                            except PlanError as plan_exc:
                                # Explicit Lesson Studio Regenerate allows re-rendering a qa_passed
                                # (unapproved) lesson when only the "already passed QA" guard fired.
                                ep_info = plan.info.get(ep_id) or {}
                                ep_obj = ep_info.get("state")
                                is_protected = ep_obj is not None and (
                                    ep_obj.at_least("approved") or ep_obj.data.get("upload") or ep_obj.imported
                                )
                                if (
                                    str(payload.get("mode") or "").lower() == "regenerate"
                                    and "already passed QA with a real voice" in str(plan_exc)
                                    and not is_protected
                                    and not ep_info.get("generation_active")
                                ):
                                    new_run_id = WorkflowStore(plan.db).start(
                                        plan.path, [ep_id], config={"tts": tts_voice or "edge"}
                                    )
                                else:
                                    raise
                        if not new_run_id:
                            return None, "Production batch could not be queued for this topic."
                        child = subprocess.Popen(
                            command(project.root, "resume", new_run_id, plan.redo),
                            cwd=project.root,
                            stdin=subprocess.DEVNULL,
                        )
                        return new_run_id, None
                    except Timeout:
                        return None, "Another batch holds the project lock."
                    except (PlanError, PageError, ValueError, KeyError) as exc:
                        return None, str(exc)
                    except (OSError, sqlite3.Error, WorkflowError) as exc:
                        import logging

                        logging.getLogger(__name__).warning("Studio queue_render failed for %s/%s: %s", s_key, ep_id, exc)
                        return None, f"Workflow unavailable: {exc}"

            use_background = bool(payload.get("background", True))
            try:
                if use_background:
                    result = start_studio_topic_pipeline(project, payload, queue_render_fn=queue_render)
                else:
                    result = run_studio_topic_pipeline(project, payload, queue_render_fn=queue_render)
            except StudioError as exc:
                self.json_reply(exc.status, {"error": exc.message, **human_gate_flags()})
                return
            status_code = 202 if result.get("status") in {"queued", "running"} else 200
            self.json_reply(status_code, result)
        def json_reply(self, status: int, payload: dict) -> None:
            self.send(status, "application/json", json.dumps(payload).encode())

        def project_lock_free(self) -> bool:
            project.output_dir.mkdir(parents=True, exist_ok=True)
            try:
                with FileLock(str(project.output_dir / "autopilot.db") + ".lock", timeout=0):
                    return True
            except Timeout:
                return False

        def child_active(self) -> bool:
            return child is not None and child.poll() is None

        def reconcile_publish(self, store: PublishStore, rows: list[dict]) -> list[dict]:
            """A queued or running job whose worker is gone (no live child, project lock free) was interrupted."""
            fresh = []
            for row in rows:
                if row["status"] in {"queued", "running"} and not self.child_active() and self.project_lock_free():
                    store.mark_interrupted(row["id"])
                    row = store.get(row["id"]) or row
                fresh.append(row)
            return fresh

        def publish_status(self, query: dict[str, list[str]]) -> None:
            if not enable_publish:
                self.json_reply(403, {"error": DISABLED_MESSAGE, "enabled": False})
                return
            store = PublishStore(publish_store_path, create=False)
            try:
                job_id = query.get("id", [""])[0]
                if job_id:
                    row = store.get(job_id)
                    if row is None:
                        self.json_reply(404, {"error": "Publish job unavailable."})
                        return
                    row = self.reconcile_publish(store, [row])[0]
                    self.json_reply(200, {"enabled": True, "job": public_publish_job(row)})
                    return
                info = settings(project, query.get("series", [""])[0])
                rows = self.reconcile_publish(store, store.list(info["series"]))
                self.json_reply(200, {
                    "enabled": True, **info, "active": self.child_active(),
                    "jobs": [public_publish_job(row) for row in rows],
                })
            except PublishError as exc:
                self.json_reply(exc.status, {"error": exc.message, "enabled": True})
            except (OSError, sqlite3.Error, ValueError):
                self.json_reply(503, {"error": "Publishing status unavailable.", "enabled": True})

        def publish_preview(self, report: dict, retry_of: str | None) -> dict:
            count = len(report["eligible"])
            payload = {**report, "nonce": None, "confirmation_phrase": None, "expires_in": None}
            if count:
                phrase = confirmation_phrase(count)
                nonce, ttl = confirmations.issue(binding(report), phrase, retry_of)
                payload.update(nonce=nonce, confirmation_phrase=phrase, expires_in=ttl)
            return payload

        def publish_control(self, path: str, fields: dict[str, list[str]], account: sqlite3.Row | None = None) -> None:
            nonlocal child
            allowed = {
                "/api/publish/preview": {"token", "series", "episodes", "privacy"},
                "/api/publish/start": {"token", "nonce", "confirmation"},
                "/api/publish/retry": {"token", "job"},
            }[path]
            if set(fields) != allowed:
                self.json_reply(400, {"error": "Invalid publish fields."})
                return
            try:
                if path == "/api/publish/preview":
                    try:
                        episodes = json.loads(fields["episodes"][0])
                    except json.JSONDecodeError:
                        raise PublishError(400, "Episode selection is invalid.") from None
                    report = eligibility(project, fields["series"][0], valid_episode_list(episodes),
                                         fields["privacy"][0])
                    self.json_reply(200, self.publish_preview(report, None))
                    return
                if path == "/api/publish/retry":
                    previous = PublishStore(publish_store_path, create=False).get(fields["job"][0])
                    if previous is None:
                        raise PublishError(404, "Publish job unavailable.")
                    failed = retry_episodes(previous)
                    if not failed:
                        raise PublishError(409, "This job has no failed or interrupted uploads to retry.")
                    report = eligibility(project, previous["series"], failed, previous["privacy"], resume=failed)
                    self.json_reply(200, self.publish_preview(report, previous["id"]))
                    return
                if self.child_active():
                    raise PublishError(409, "Another dashboard job is active. Wait for it to finish.")
                if not self.project_lock_free():
                    raise PublishError(409, "Another job holds the project lock.")
                item = confirmations.consume(fields["nonce"][0])
                bound = item["binding"]
                if account is not None:
                    from vlp.access import allowed as series_allowed

                    if not enable_publish or not series_allowed(account, bound["series"], project):
                        raise PublishError(403, "No publishing permission for this series.")
                if fields["confirmation"][0].strip() != item["phrase"]:
                    raise PublishError(422, f"The confirmation must be exactly {item['phrase']}. Preview again.")
                report = eligibility(project, bound["series"], [ep for ep, _video, _bundle in bound["episodes"]],
                                     bound["privacy"], resume=bound["resume"])
                if report["ineligible"] or binding(report) != bound:
                    raise PublishError(409, "Eligibility, hashes, privacy or channel changed since the preview. "
                                            "Preview again.")
                store = PublishStore(publish_store_path)
                job = store.create(bound, item["retry_of"])
                append_audit(project, "start", job=job["id"], series=job["series"], privacy=job["privacy"],
                             episodes=job["episodes"], outcome="queued")
                argv = [
                    sys.executable, "-m", "vlp.dashboard.publish_worker",
                    "--root", str(project.root.resolve()), "--job", job["id"],
                ]
                try:
                    child = subprocess.Popen(
                        argv, cwd=project.root, stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    )
                except OSError:
                    for result in job["results"]:
                        store.update(job["id"], episode=result["episode"], result_status="failed",
                                     result_error="WORKER_START_FAILED")
                    store.update(job["id"], status="failed", error_code="WORKER_START_FAILED")
                    append_audit(project, "result", job=job["id"], series=job["series"], privacy=job["privacy"],
                                 episodes=job["episodes"], outcome="failed")
                    raise PublishError(503, "Could not start the upload worker.") from None
                self.json_reply(202, {"id": job["id"], "status": "queued"})
            except PublishError as exc:
                self.json_reply(exc.status, {"error": exc.message})
            except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
                self.json_reply(503, {"error": "Publishing unavailable."})

        def control(self, body: bytes) -> None:
            nonlocal child
            origin = f"http://127.0.0.1:{cast(HTTPServer, self.server).server_port}"
            if not self.valid_host() or self.headers.get_all("Origin") != [origin]:
                self.send(403, "text/plain", b"Local origin required")
                return
            path = urlsplit(self.path).path
            planner_api = path in {"/api/planner", "/api/lesson-image", "/api/workspace"}
            generation_request = path == "/api/generation"
            publish_request = path in publish_paths
            retry_match = re.fullmatch(r"/api/sources/process/([0-9a-f]{32})/retry", path)
            source_process = path == "/api/sources/process" or (
                retry_match is not None
            )
            setup_request = path == "/api/setup/series"
            theme_request = path in {"/api/themes/series", "/api/themes/lesson"}

            def control_error(status: int, message: str) -> None:
                if planner_api or source_process or generation_request or publish_request or setup_request or theme_request:
                    self.send(status, "application/json", json.dumps({"error": message}).encode())
                else:
                    self.send(status, "text/plain", message.encode())

            run_id = parse_qs(urlsplit(self.path).query).get("run", [default_run])[0]
            planner_paths = {"/plan", "/api/planner", "/api/workspace"}
            known_control = planner_api or path in {"/pause", "/resume", *planner_paths}
            valid_batch_path = planner_api or path in planner_paths or bool(IDENT.fullmatch(run_id))
            if publish_request and not enable_publish:
                self.send(403, "application/json", json.dumps({"error": DISABLED_MESSAGE, "enabled": False}).encode())
                return
            if (
                not source_process and not generation_request and not publish_request
                and not setup_request and not theme_request
                and (not known_control or not valid_batch_path)
            ):
                control_error(404, "Unknown control")
                return
            try:
                if not body or self.headers.get_content_type() != "application/x-www-form-urlencoded":
                    raise ValueError
                fields = parse_qs(body.decode(), max_num_fields=8)
                if any(len(values) != 1 for values in fields.values()):
                    raise ValueError
                if not hmac.compare_digest(fields.get("token", [""])[0].encode(), token.encode()):
                    raise ValueError
            except ValueError:
                control_error(403, "Invalid control request")
                return
            if path == "/api/workspace" and (
                fields.get("action") != ["import_workspace"]
                or set(fields) - {"token", "action", "series", "episode", "rev", "lesson", "figures"}
            ):
                control_error(400, "Invalid workspace request")
                return
            if path == "/api/lesson-image":
                try:
                    key, episode = fields["series"][0], fields["episode"][0]
                    chosen = series_or_none(project, key) if IDENT.fullmatch(key) else None
                    if (not chosen or not IDENT.fullmatch(episode)
                            or episode not in {e["id"] for e in chosen.data["episodes"]}):
                        raise ValueError
                    edit = (fields["crop"][0], fields["mode"][0], fields.get("target", [""])[0])
                    with FileLock(str(project.output_dir / "autopilot.db") + ".lock", timeout=0):
                        image_mapping.update(chosen, episode, edit, fields["version"][0])
                except (Timeout, KeyError, ValueError, OSError, TypeError):
                    control_error(409, "Cannot change this image. Check for a busy, protected or changed lesson.")
                    return
                self.send(200, "application/json", b'{"ok":true}')
                return
            if publish_request:
                self.publish_control(path, fields)
                return
            if theme_request:
                try:
                    if path == "/api/themes/series":
                        if not ({"token", "series"} <= set(fields) <= {"token", "series", "theme"}):
                            raise ThemeError(400, "Provide series and theme.")
                        res = set_series_theme(project, fields["series"][0], fields.get("theme", [""])[0])
                    else:
                        if not ({"token", "series", "episode"} <= set(fields) <= {"token", "series", "episode", "theme"}):
                            raise ThemeError(400, "Provide series, episode, and theme.")
                        res = set_lesson_theme(
                            project,
                            fields["series"][0],
                            fields["episode"][0],
                            fields.get("theme", [""])[0],
                        )
                    self.send(200, "application/json", json.dumps(res).encode())
                except ThemeError as exc:
                    control_error(exc.status, exc.message)
                return
            if setup_request:
                wanted = {"token", "exam", "class", "paper", "subject", "language"}
                if set(fields) != wanted:
                    control_error(400, "Choose the exam, class, paper, subject and language.")
                    return
                try:
                    key, created, note = ensure_series_from_sources(
                        project, fields["exam"][0], fields["class"][0], fields["paper"][0],
                        fields["subject"][0], fields["language"][0],
                    )
                    if not created:
                        sync_series_syllabus_episodes(project, key)
                except SetupError as exc:
                    control_error(400, str(exc))
                    return
                except OSError:
                    control_error(503, "The series file could not be written. Check the project folder.")
                    return
                self.send(201 if created else 200, "application/json", json.dumps({
                    "series": key, "created": created, "message": note,
                }).encode())
                return
            try:
                if generation_request:
                    allowed_fields = {"token", "series", "episodes", "provider", "action"}
                    if set(fields) - allowed_fields or not allowed_fields.issubset(fields):
                        control_error(400, "Invalid generation fields")
                        return
                    series_key = fields["series"][0]
                    provider = fields["provider"][0]
                    action = fields["action"][0]
                    if provider not in {"manual", "template", "textbook"} or action not in {
                        "script", "plan-only", "use-plan", "rebuild",
                    }:
                        control_error(400, "Choose how to make the lesson and a supported action")
                        return
                    if action in {"plan-only", "use-plan"} and provider != "template":
                        control_error(400, "Plan actions require the local template provider")
                        return
                    if action == "rebuild" and provider != "textbook":
                        control_error(400, "Rebuild requires the automatic textbook provider")
                        return
                    try:
                        episodes = json.loads(fields["episodes"][0])
                    except json.JSONDecodeError:
                        control_error(400, "Episode selection is invalid")
                        return
                    if (
                        not isinstance(episodes, list) or not 1 <= len(episodes) <= 32
                        or any(not isinstance(episode, str) or not IDENT.fullmatch(episode) for episode in episodes)
                        or len({episode.casefold() for episode in episodes}) != len(episodes)
                    ):
                        control_error(400, "Select 1 to 32 unique episode IDs")
                        return
                    try:
                        series = project.series(series_key)
                    except (ConfigError, OSError, ValueError):
                        control_error(400, "Select an existing series")
                        return
                    configured_ids = {str(item.get("id", "")) for item in series.data["episodes"]}
                    if any(episode not in configured_ids for episode in episodes):
                        control_error(400, "Every selected episode must belong to the series")
                        return
                    try:
                        with StateStore(series.out_dir).open(read_only=True) as states:
                            for episode in episodes:
                                state = states.episode(episode)
                                if state.state == "uploaded" or state.imported:
                                    control_error(409, "Uploaded or imported episodes cannot be generated")
                                    return
                    except (OSError, ValueError, KeyError):
                        control_error(503, "Episode state unavailable")
                        return
                    root = project.root.resolve()
                    existing: list[str] = []
                    for episode in episodes:
                        lesson_path = series.lesson_path(episode)
                        plan_path = lesson_path.with_suffix(".slide-plan.md")
                        if (
                            lesson_path.is_symlink() or plan_path.is_symlink()
                            or not lesson_path.resolve().is_relative_to(root)
                            or not plan_path.resolve().is_relative_to(root)
                        ):
                            control_error(400, "Lesson output path is not safe")
                            return
                        # Existing lessons and plans are skipped by the worker unless rebuilding or V2-upgrading.
                        if (plan_path if action == "plan-only" else lesson_path).exists():
                            if provider == "textbook" and action == "rebuild":
                                try:
                                    raw_lesson = json.loads(lesson_path.read_text(encoding="utf-8"))
                                except (OSError, ValueError):
                                    raw_lesson = {}
                                syllabus_built = (
                                    isinstance(raw_lesson, dict)
                                    and isinstance(raw_lesson.get("meta"), dict)
                                    and raw_lesson["meta"].get("lesson_mode") == "syllabus_concept"
                                    and exam_lesson.syllabus_subtopic_episode(series, episode) is not None
                                )
                                if not syllabus_built and exam_lesson.classify_lesson_origin(raw_lesson) == "user_authored":
                                    control_error(
                                        409, f"{episode} was written or edited by you and cannot be overwritten automatically.",
                                    )
                                    return
                                continue
                            if provider == "textbook" and action == "script" and exam_lesson.needs_regeneration(series, episode):
                                continue
                            existing.append(episode)
                            continue
                        if action == "use-plan" and (
                            not plan_path.is_file() or not plan_path.read_text(encoding="utf-8").strip()
                        ):
                            control_error(400, f"No saved slide plan is available for {episode}")
                            return
                    # Say why each existing lesson was skipped. An empty draft from "I'll write it myself"
                    # blocks "Build it from a template file"; the Planner row offers to move it aside.
                    skipped_reasons: list[dict[str, str]] = []
                    for episode in existing:
                        reason = explain_code("PLAN_EXISTS" if action == "plan-only" else "LESSON_EXISTS", episode) or ""
                        if action != "plan-only" and provider in ("template", "textbook"):
                            try:
                                untouched = is_untouched_draft(json.loads(
                                    series.lesson_path(episode).read_text(encoding="utf-8")))
                            except (OSError, ValueError):
                                untouched = False
                            if untouched:
                                reason = (f"{episode} has an empty draft from “I'll write it myself”, so the "
                                          "template was not used. Press Move draft aside on its row (a backup is "
                                          "kept), then build it from the template again.")
                        skipped_reasons.append({"episode": episode, "reason": reason})
                    if len(existing) == len(episodes):
                        what = "a slide plan" if action == "plan-only" else "a lesson"
                        drafts = [item["reason"] for item in skipped_reasons if "empty draft" in item["reason"]]
                        control_error(
                            409, " ".join([
                                f"Nothing to generate: {', '.join(existing)} already "
                                f"{'has' if len(existing) == 1 else 'have'} {what}. Existing files are never overwritten.",
                                *drafts,
                            ]),
                        )
                        return
                    if child is not None and child.poll() is None:
                        control_error(409, "Another dashboard job is active")
                        return
                    project.output_dir.mkdir(parents=True, exist_ok=True)
                    try:
                        with FileLock(str(project.output_dir / "autopilot.db") + ".lock", timeout=0):
                            pass
                    except Timeout:
                        control_error(409, "Another job holds the project lock")
                        return
                    generation_store = GenerationStore(generation_store_path)
                    job = generation_store.create(series.name, episodes, provider, action)
                    job_id = job["id"]
                    argv = [
                        sys.executable, "-m", "vlp.dashboard.generation_worker",
                        "--root", str(root), "--job", job_id,
                    ]
                    try:
                        child = subprocess.Popen(
                            argv, cwd=project.root, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        )
                    except OSError:
                        generation_store.update(
                            job_id, status="failed", progress=100, error_code="WORKER_START_FAILED"
                        )
                        for episode in episodes:
                            generation_store.update(
                                job_id, episode=episode, result_status="failed",
                                result_error="WORKER_START_FAILED",
                            )
                        control_error(503, "Could not start generation worker")
                        return
                    self.send(202, "application/json", json.dumps({
                        "id": job_id, "status": "queued", "skipped": existing,
                        "skipped_reasons": skipped_reasons,
                    }).encode())
                    return
                if source_process:
                    store = SourceStore(source_store_path)
                    source_id = fields.get("id", [""])[0]
                    record = store.get(source_id)
                    if record is None:
                        control_error(404, "Unknown source job")
                        return
                    if retry_match is not None and retry_match.group(1) != source_id:
                        control_error(400, "Retry path does not match source job")
                        return
                    if fields.get("series", [record["series"]])[0] != record["series"]:
                        control_error(400, "Series does not match source upload")
                        return
                    retry = path.endswith("/retry")
                    if (retry and record["status"] != "failed") or (
                        not retry and record["status"] not in {"uploaded", "failed"}
                    ):
                        control_error(409, "Source job is not ready to process")
                        return
                    if child is not None and child.poll() is None:
                        control_error(409, "Another dashboard job is active")
                        return
                    ocr = fields.get("ocr", ["0"])[0] == "1"
                    ocr_lang = fields.get("ocr_lang", ["eng"])[0]
                    if ocr and (not re.fullmatch(r"[A-Za-z+_-]{1,32}", ocr_lang) or not shutil.which("tesseract")):
                        control_error(400, "OCR language or Tesseract is unavailable")
                        return
                    project.output_dir.mkdir(parents=True, exist_ok=True)
                    try:
                        with FileLock(str(project.output_dir / "autopilot.db") + ".lock", timeout=0):
                            pass
                    except Timeout:
                        control_error(409, "Another job holds the project lock")
                        return
                    store.update(source_id, status="processing", error_code=None,
                                 retry_count=int(record.get("retry_count") or 0) + int(retry))
                    argv = [
                        sys.executable, "-m", "vlp.dashboard.sources_worker",
                        "--root", str(project.root.resolve()), "--job", source_id,
                    ]
                    if ocr:
                        argv.extend(["--ocr", "--ocr-lang", ocr_lang])
                    try:
                        child = subprocess.Popen(
                            argv, cwd=project.root, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        )
                    except OSError:
                        store.update(source_id, status="failed", error_code="WORKER_START_FAILED")
                        control_error(503, "Could not start source worker")
                        return
                    self.send(202, "application/json", json.dumps({"id": source_id, "status": "processing"}).encode())
                    return
                if path in planner_paths:
                    page = PlannerPage.parse(parse_qs(urlsplit(self.path).query))
                    if child is not None and child.poll() is None:
                        control_error(409, "Worker active. Wait for it to finish.")
                        return
                    project.output_dir.mkdir(parents=True, exist_ok=True)
                    with FileLock(str(project.output_dir / "autopilot.db") + ".lock", timeout=0):
                        plan = Plan(project, fields.get("series", [""])[0])
                        run_id = plan.change({k: v[0] for k, v in fields.items()})
                    if not run_id:
                        from vlp.dashboard.cache import invalidate_cache

                        invalidate_cache()
                        if planner_api:
                            fresh = Plan(project, plan.key).snapshot(page)
                            self.send(200, "application/json", json.dumps({
                                "plan": fresh, "result": plan.result,
                            }).encode())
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
                    # Resume redoes only lessons whose inputs changed since they stopped.
                    if path in planner_paths:
                        redo = plan.redo
                    else:
                        redo, held = resume_selection(
                            series_or_none(project, run_series_key(project, run_id)),
                            [dict(job) for job in WorkflowStore(project.output_dir / "autopilot.db").jobs(run_id)],
                        )
                        if not held:
                            redo = None  # Nothing is held back, so the plain resume command does the same.
                    # The child rechecks and holds this lock for the entire run.
                    child = subprocess.Popen(command(project.root, "resume", run_id, redo), cwd=project.root,
                                             stdin=subprocess.DEVNULL)
            except Timeout:
                control_error(409, "Another batch is running.")
                return
            except PageError as exc:
                control_error(400, str(exc))
                return
            except PlanError as exc:
                control_error(409, str(exc))
                return
            except (ValueError, KeyError):
                control_error(409, "Refresh the planner. Check for duplicate IDs, missing inputs or invalid fields.")
                return
            except (OSError, sqlite3.Error, WorkflowError):
                control_error(503, "Workflow unavailable")
                return
            if planner_api:
                action = fields.get("action", [""])[0]
                self.send(200, "application/json", json.dumps({
                    "run_id": run_id, "action": action, "skipped": plan.skipped,
                }).encode())
                return
            self.send(303, "text/plain", b"", redirect=batch_location(project, run_id))

    class DashboardServer(ThreadingHTTPServer):
        # A cold tab fetches modules, styles and data in a burst.
        request_queue_size = 32

    server = DashboardServer(("127.0.0.1", port), Handler)
    if "pymupdf" not in sys.modules:
        # Loading the optional PDF backend can otherwise stall the first objective for a second.
        # Import only. No scanning, extraction or processing of teacher material at startup.
        def warm_pdf_backend() -> None:
            with contextlib.suppress(ImportError, OSError):
                __import__("pymupdf")

        threading.Thread(target=warm_pdf_backend, name="vlp-pdf-startup", daemon=True).start()
    return server


def serve(project: Project, run_id: str, port: int, timezone: str, *, enable_publish: bool = False) -> int:
    threading.Thread(
        target=warm_theme_previews,
        args=(project.output_dir / ".cache" / "theme-previews",),
        daemon=True,
        name="vlp-warm-themes",
    ).start()
    with create_server(project, run_id, port, ZoneInfo(timezone), enable_publish=enable_publish) as server:
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        if enable_publish:
            print("Publishing enabled: terminal-approved videos only, private or unlisted.", flush=True)
        with contextlib.suppress(KeyboardInterrupt):
            server.serve_forever()
    return 0
