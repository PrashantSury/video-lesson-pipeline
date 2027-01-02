"""Backend orchestration for the unified 3-stage VLP Lesson Studio.

Reuses the existing series setup, lesson preparation, Ollama auto-drafting,
unified lesson rebuild, render queue, and QA/review modules without duplicating
pipeline logic or exposing approval/publish mutations.
"""

from __future__ import annotations

import base64
import binascii
import contextlib
import json
import logging
import re
import sqlite3
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]

from vlp.ai.cloud_explainer import cloud_ai_status
from vlp.ai.ollama_explainer import check_ollama_status
from vlp.config import ConfigError, Project, Series
from vlp.dashboard.artifacts import episode_details, human_review_summary, qa_details
from vlp.dashboard.media import IDENT, asset_path
from vlp.dashboard.prep_workspace import (
    PrepWorkspaceError,
    backup_existing_revision,
    build_objective_lesson_preview,
    check_video_production_eligibility,
    draft_practice_mcq_for_objective,
    fill_missing_explanations_with_cloud,
    fill_missing_explanations_with_ollama,
    human_gate_flags,
    inspect_objective,
    list_episode_revisions,
    list_prep_catalog,
    prepare_objective_workspace,
)
from vlp.dashboard.prep_workspace import (
    lesson_is_complete as _lesson_is_complete,
)
from vlp.dashboard.prep_workspace import (
    stamp_prepared_digest as _stamp_prepared_digest,
)
from vlp.dashboard.series_setup import (
    LANGUAGES,
    SLUG,
    SetupError,
    discover_series_from_sources,
    ensure_series_from_sources,
    nice,
)
from vlp.lessons import exam_lesson
from vlp.lessons.teaching_styles import list_teaching_styles, recommend_teaching_style
from vlp.sources.boards import normalize_class, slug

log = logging.getLogger(__name__)

MAX_STUDIO_FILE_BYTES = 25 * 1024 * 1024
MAX_STUDIO_TOTAL_BYTES = 48 * 1024 * 1024
ALLOWED_UPLOAD_KINDS: dict[str, str] = {
    "syllabus": "syllabus",
    "textbook": "books",
    "books": "books",
    "practice-papers": "practice-papers",
    "previous-papers": "previous-papers",
    "answer-keys": "answer-keys",
    "notes": "notes",
}
LANGUAGE_MEDIUM: dict[str, str] = {"mr": "marathi", "en": "english", "hi": "hindi"}
SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,120}$")


class StudioError(ValueError):
    """Plain-language error returned to the Studio UI."""

    def __init__(self, message: str, *, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status



def _safe_qa_details(project: Project, series_key: str, episode_id: str) -> dict[str, Any] | None:
    try:
        return qa_details(project, series_key, episode_id)
    except (OSError, RuntimeError, ConfigError, ValueError):
        return None


def _safe_episode_details(project: Project, series_key: str, episode_id: str) -> dict[str, Any] | None:
    try:
        return episode_details(project, series_key, episode_id)
    except (OSError, RuntimeError, ConfigError, ValueError):
        return None


def _safe_human_review_summary(project: Project, series_key: str, episode_id: str) -> dict[str, Any] | None:
    try:
        return human_review_summary(project, series_key, episode_id)
    except (OSError, RuntimeError, ConfigError, ValueError):
        return None


def _validate_scope_token(raw: Any, field: str, *, is_class: bool = False) -> str:
    text = str(raw or "").strip()
    if not text:
        raise StudioError(f"Enter a {field}.")
    if ".." in text or "/" in text or "\\" in text or "\x00" in text:
        raise StudioError(f"Invalid characters in {field}.")
    if is_class:
        try:
            token = normalize_class(text)
        except ValueError:
            token = slug(text)
    else:
        token = slug(text)
    if not token or not SLUG.fullmatch(token):
        raise StudioError(f"Invalid {field}: use letters, numbers, or hyphens.")
    return token


def _sanitize_upload_filename(raw: Any, kind: str) -> str:
    name = str(raw or "").strip()
    if not name or "/" in name or "\\" in name or ".." in name or "\x00" in name:
        raise StudioError("Invalid file name.")
    if Path(name).name != name or not SAFE_FILENAME_RE.fullmatch(name):
        raise StudioError(f"Unsafe file name: {name}")
    suffix = Path(name).suffix.lower()
    allowed_ext = {".pdf", ".txt"} if kind == "syllabus" else {".pdf"}
    if suffix not in allowed_ext:
        raise StudioError(f"Unsupported file type for {kind}: {name}. Upload PDF files.")
    return name


def _series_sources_meta(series: Series) -> dict[str, str]:
    src = series.data.get("sources")
    if isinstance(src, Mapping):
        exam = str(src.get("exam") or "").strip()
        klass = str(src.get("class") or "").strip()
        paper = str(src.get("paper") or "").strip()
        subject = str(src.get("subject") or "").strip()
        return {
            "exam_key": exam,
            "class_key": klass,
            "paper_key": paper,
            "subject_key": subject,
            "exam": nice(exam) if exam else "",
            "class_label": nice(klass) if klass else "",
            "paper": nice(paper) if paper else "",
            "subject": nice(subject) if subject else "",
        }
    return {
        "exam_key": "",
        "class_key": "",
        "paper_key": "",
        "subject_key": "",
        "exam": "",
        "class_label": "",
        "paper": "",
        "subject": "",
    }


def _topic_missing_count(series: Series, episode_id: str) -> int:
    """Fast local count of missing explanation fields without running full source scans."""
    tpl_path = exam_lesson.teacher_template_path(series, episode_id)
    if tpl_path is None:
        return 0
    try:
        from vlp.config import load_yaml

        raw = load_yaml(tpl_path)
    except (ConfigError, OSError, yaml.YAMLError):
        return 0
    if not isinstance(raw, Mapping):
        return 0
    missing = 0
    for key in ("concept_explanation", "common_mistake"):
        val = raw.get(key)
        if not isinstance(val, str) or not val.strip() or val.strip().upper().startswith("MISSING"):
            missing += 1
    mcqs = raw.get("mcqs")
    if isinstance(mcqs, list):
        for q in mcqs:
            if not isinstance(q, Mapping):
                continue
            for sub in ("method", "why_right"):
                val = q.get(sub)
                if not isinstance(val, str) or not val.strip() or val.strip().upper().startswith("MISSING"):
                    missing += 1
    return missing


def _summarize_series_entry(
    project: Project, raw_entry: Mapping[str, Any], loaded_series: dict[str, Series]
) -> dict[str, Any] | None:
    series_key = str(raw_entry.get("series") or "").strip()
    if not series_key or not IDENT.fullmatch(series_key):
        return None
    try:
        series = loaded_series.get(series_key) or project.series(series_key)
    except (ConfigError, OSError, ValueError):
        return None

    meta = _series_sources_meta(series)
    exam_label = str(raw_entry.get("exam") or meta["exam"] or "General").strip()
    subject_label = str(raw_entry.get("subject") or meta["subject"] or raw_entry.get("title") or series_key).strip()
    class_label = meta["class_label"]
    paper_label = str(raw_entry.get("paper") or meta["paper"] or "").strip()
    lang = series.language
    lang_label = LANGUAGES.get(lang, lang.upper())

    rec = recommend_teaching_style(subject=subject_label, language=lang)
    topics: list[dict[str, Any]] = []
    ready_count = 0
    rendered_count = 0

    for obj in raw_entry.get("objectives") or []:
        if not isinstance(obj, Mapping):
            continue
        ep_id = str(obj.get("episode_id") or "").strip()
        if not ep_id:
            continue
        code = str(obj.get("objective_id") or ep_id).strip()
        title = str(obj.get("title") or ep_id).strip()
        unit = str(obj.get("unit") or "").strip()
        state = str(obj.get("state") or "not_started").strip()
        has_video = bool(obj.get("video_exists"))
        lesson_exists = bool(obj.get("lesson_exists"))
        has_template = bool(obj.get("has_template"))
        missing_count = _topic_missing_count(series, ep_id) if has_template and not (has_video or lesson_exists) else 0

        thumb = next((n for n in ("thumbnail.png", "thumbnail.jpg") if asset_path(series, ep_id, n)), None) if has_video else None

        if has_video:
            status = "rendered"
            status_label = "Rendered"
            rendered_count += 1
        elif lesson_exists or (has_template and missing_count == 0):
            status = "ready"
            status_label = "Ready"
            ready_count += 1
        else:
            status = "not_started"
            status_label = "Not started"

        topics.append(
            {
                "episode": ep_id,
                "code": code,
                "title": title,
                "unit": unit,
                "status": status,
                "status_label": status_label,
                "has_video": has_video,
                "video_url": f"/api/preview/{series_key}/{ep_id}/final.mp4" if has_video else None,
                "thumbnail_url": f"/api/preview/{series_key}/{ep_id}/{thumb}" if thumb else None,
                # A recorded pipeline state cannot establish current QA.
                # The selected topic checks the live registered video and report.
                "qa_passed": False,
                "qa_pending": has_video,
                "missing_count": missing_count,
                "state": state,
            }
        )

    display_title = " · ".join(p for p in (exam_label, class_label, subject_label) if p) or series_key
    return {
        "series": series_key,
        "title": display_title,
        "exam": exam_label,
        "class_label": class_label,
        "paper": paper_label,
        "subject": subject_label,
        "language": lang,
        "language_label": lang_label,
        "topic_count": len(topics),
        "ready_count": ready_count,
        "rendered_count": rendered_count,
        "recommended_teaching_style": rec["recommended_style"],
        "recommended_teaching_style_reason": rec["reason"],
        "topics": topics,
    }


def list_studio_series(
    project: Project,
    *,
    discover: bool = True,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """List all syllabus-wise series and clean topic summaries for Stage 1.

    Uses the shared Dashboard TTL cache so repeated screen loads stay sub-second;
    pass `force_refresh=True` (or `?refresh=1`) to re-scan `sources/` immediately.
    """
    from vlp.dashboard.cache import get_cached

    cache_key = f"studio_series:{project.root.resolve()}:discover={int(discover)}"

    def _compute() -> dict[str, Any]:
        if discover and force_refresh:
            try:
                discover_series_from_sources(project)
            except Exception as exc:  # pragma: no cover - defensive against partial source trees
                log.warning("Series auto-discovery skipped: %s", exc)

        loaded_series: dict[str, Series] = {}
        catalog = list_prep_catalog(project, force_refresh=force_refresh, loaded_series=loaded_series)
        series_list: list[dict[str, Any]] = []
        for raw_entry in catalog.get("series") or []:
            if isinstance(raw_entry, Mapping):
                summary = _summarize_series_entry(project, raw_entry, loaded_series)
                if summary is not None:
                    series_list.append(summary)

        return {
            "series": series_list,
            "teaching_styles": list_teaching_styles(),
            "languages": [{"key": k, "label": v} for k, v in LANGUAGES.items()],
            "publish_enabled": False,
            **human_gate_flags(),
        }

    return get_cached(cache_key, _compute, force=force_refresh, root=project.root)


def create_studio_series(project: Project, payload: Mapping[str, Any]) -> dict[str, Any]:
    """Create standard sources/ folders, save uploaded PDFs, and initialize the series."""
    exam = _validate_scope_token(payload.get("exam"), "exam")
    klass = _validate_scope_token(payload.get("class") or payload.get("class_name"), "class", is_class=True)
    paper = _validate_scope_token(payload.get("paper") or "paper-1", "paper")
    subject = _validate_scope_token(payload.get("subject"), "subject")
    language = str(payload.get("language") or "mr").strip().lower()
    if language not in LANGUAGES:
        raise StudioError("Choose Marathi (mr), English (en), or Hindi (hi).")

    exam_display = " ".join(str(payload.get("exam_name") or nice(exam)).split())[:120] or nice(exam)
    raw_files = payload.get("files") or []
    if not isinstance(raw_files, list):
        raise StudioError("Files must be a list.")

    # Pre-validate all uploads before writing anything to disk.
    decoded_files: list[tuple[str, str, bytes]] = []
    total_bytes = 0
    for item in raw_files:
        if not isinstance(item, Mapping):
            raise StudioError("Each uploaded file must be an object.")
        raw_kind = str(item.get("kind") or "syllabus").strip().lower()
        target_kind = ALLOWED_UPLOAD_KINDS.get(raw_kind)
        if target_kind is None:
            raise StudioError(f"Unsupported file category: {raw_kind}")
        filename = _sanitize_upload_filename(item.get("filename"), raw_kind)
        b64 = item.get("content_base64")
        if not isinstance(b64, str) or not b64.strip():
            raise StudioError(f"Uploaded file {filename} is empty.")
        try:
            content = base64.b64decode(b64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise StudioError(f"Uploaded file {filename} has invalid base64 content.") from exc
        if not content:
            raise StudioError(f"Uploaded file {filename} is empty.")
        if len(content) > MAX_STUDIO_FILE_BYTES:
            raise StudioError(f"{filename} exceeds the 25 MB per-file limit.")
        total_bytes += len(content)
        if total_bytes > MAX_STUDIO_TOTAL_BYTES:
            raise StudioError("Total uploaded files exceed the 48 MB limit.")
        if Path(filename).suffix.lower() == ".pdf" and not content.startswith(b"%PDF-"):
            raise StudioError(f"{filename} is not a valid PDF file.")
        decoded_files.append((target_kind, filename, content))

    sources_root = project.root / "sources"
    if sources_root.is_symlink():
        raise StudioError("The sources folder is not safe to write to.", status=400)
    sources_root.mkdir(parents=True, exist_ok=True)
    resolved_sources = sources_root.resolve()

    exam_dir = sources_root / exam
    subject_dir = exam_dir / klass / paper / subject
    for part in (exam_dir, exam_dir / klass, exam_dir / klass / paper, subject_dir):
        if part.is_symlink():
            raise StudioError("Unsafe symlink inside sources directory.", status=400)
    subject_dir.mkdir(parents=True, exist_ok=True)
    if not subject_dir.resolve().is_relative_to(resolved_sources):
        raise StudioError("Series destination escapes sources directory.", status=400)

    # Ensure standard subfolders exist.
    for sub in ("syllabus", "books", "practice-papers"):
        sub_dir = subject_dir / sub
        if sub_dir.is_symlink():
            raise StudioError(f"Unsafe symlink at sources/{sub}.", status=400)
        sub_dir.mkdir(parents=True, exist_ok=True)

    # Create minimal exam.yaml if none exists yet.
    exam_yaml = exam_dir / "exam.yaml"
    if not exam_yaml.exists():
        exam_meta = {
            "name": exam_display,
            "medium": LANGUAGE_MEDIUM.get(language, "english"),
        }
        exam_yaml.write_text(
            yaml.safe_dump(exam_meta, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
            newline="\n",
        )

    saved_files: list[dict[str, str]] = []
    for target_kind, filename, content in decoded_files:
        dest_dir = subject_dir / target_kind
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_path = dest_dir / filename
        if dest_path.is_symlink() or not dest_path.resolve().is_relative_to(resolved_sources):
            raise StudioError(f"Unsafe destination for {filename}.", status=400)
        dest_path.write_bytes(content)
        saved_files.append(
            {
                "kind": target_kind,
                "filename": filename,
                "relative_path": dest_path.relative_to(sources_root).as_posix(),
            }
        )

    try:
        series_key, created, message = ensure_series_from_sources(
            project,
            exam,
            klass,
            paper,
            subject,
            language=language,
            populate_syllabus=True,
        )
    except SetupError as exc:
        raise StudioError(str(exc), status=400) from exc

    all_series = list_studio_series(project, discover=False)["series"]
    created_summary = next((s for s in all_series if s["series"] == series_key), None)
    return {
        "created": created,
        "series": series_key,
        "message": message,
        "saved_files": saved_files,
        "series_summary": created_summary,
        **human_gate_flags(),
    }


def _build_pipeline_steps(
    *,
    prepared: bool,
    ollama_state: str,
    ollama_note: str,
    rebuilt: bool,
    render_state: str,
    render_note: str,
    qa_state: str,
    qa_note: str,
) -> list[dict[str, str]]:
    return [
        {
            "id": "prepare",
            "label": "1. Preparing lesson content",
            "status": "done" if prepared else "pending",
            "note": "Syllabus objective & textbook examples loaded" if prepared else "Not started",
        },
        {
            "id": "ollama",
            "label": "2. Auto-filling explanations",
            "status": ollama_state,
            "note": ollama_note,
        },
        {
            "id": "rebuild",
            "label": "3. Selecting visuals & building slides",
            "status": "done" if rebuilt else "pending",
            "note": "Visuals, vector icons & animations ready" if rebuilt else "Waiting for lesson text",
        },
        {
            "id": "render",
            "label": "4. Generating voiceover & video",
            "status": render_state,
            "note": render_note,
        },
        {
            "id": "qa",
            "label": "5. Automated quality check",
            "status": qa_state,
            "note": qa_note,
        },
    ]


def _latest_production(project: Project, series: Series, episode: str) -> dict[str, Any]:
    from contextlib import closing

    path = project.output_dir / "autopilot.db"
    if not path.is_file():
        return {}
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        row = db.execute(
            """SELECT run_id, status, stage, error_code, updated_utc, tts
               FROM jobs JOIN runs USING(run_id) WHERE series=? AND episode=?
               ORDER BY created_utc DESC, runs.rowid DESC LIMIT 1""",
            (series.path.relative_to(project.root).as_posix(), episode),
        ).fetchone()
    return dict(row) if row else {}


def _sanitize_tree_homoglyphs(obj: Any) -> tuple[Any, int]:
    """Recursively sanitize stray Cyrillic/Armenian lookalikes adjacent to Devanagari."""
    from vlp.audio.speech import sanitize_devanagari_homoglyphs

    if isinstance(obj, str):
        cleaned = sanitize_devanagari_homoglyphs(obj)
        return cleaned, (1 if cleaned != obj else 0)
    if isinstance(obj, list):
        total = 0
        out_list: list[Any] = []
        for item in obj:
            c_item, n = _sanitize_tree_homoglyphs(item)
            out_list.append(c_item)
            total += n
        return out_list, total
    if isinstance(obj, dict):
        total = 0
        out_dict: dict[str, Any] = {}
        for k, v in obj.items():
            c_val, n = _sanitize_tree_homoglyphs(v)
            out_dict[k] = c_val
            total += n
        return out_dict, total
    return obj, 0


def _auto_heal_lesson_translit_and_glyphs(
    project: Project,
    series_key: str,
    episode_id: str,
) -> dict[str, int]:
    """Auto-sanitize homoglyphs and auto-fill unmapped Latin words in a built lesson JSON."""
    from vlp.audio.speech import fallback_latin_to_devanagari, leftover_latin
    from vlp.lessons.lesson import Lesson
    from vlp.util import atomic_write_json

    try:
        series = project.series(series_key)
        lp = series.lesson_path(episode_id)
        if not lp.is_file():
            return {"sanitized": 0, "translit_added": 0}
        data = json.loads(lp.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {"sanitized": 0, "translit_added": 0}
    except (ConfigError, OSError, ValueError):
        return {"sanitized": 0, "translit_added": 0}

    data, sanitized = _sanitize_tree_homoglyphs(data)
    translit_added = 0
    if str(data.get("language") or "").lower()[:2] in {"mr", "hi"}:
        style = project.style()
        words = dict(data.get("translit") or {}) if isinstance(data.get("translit"), dict) else {}
        spoken_mr = data.get("spoken_mr") if isinstance(data.get("spoken_mr"), dict) else None
        base_lang = str(data.get("language") or "mr")
        # Scan speech text across all slides and auto-register any unmapped English loanwords.
        for sl in data.get("slides") or []:
            if not isinstance(sl, dict):
                continue
            for item in sl.get("say") or []:
                if not isinstance(item, str) or ":" not in item:
                    continue
                txt = item.split(":", 1)[1].split("|", 1)[0]
                for missing_word in leftover_latin(
                    base_lang, txt, style, words, base_lang=base_lang, lesson_spoken=spoken_mr
                ):
                    key = missing_word.lower()
                    if key not in words:
                        words[key] = fallback_latin_to_devanagari(missing_word)
                        translit_added += 1
        if translit_added:
            data["translit"] = words
        # Keep lesson valid by touching nothing else when clean
        _ = Lesson  # keep import validated

    if sanitized or translit_added:
        atomic_write_json(lp, data)
    return {"sanitized": sanitized, "translit_added": translit_added}


def preflight_studio_topic(
    project: Project,
    series_key: str,
    episode_id: str,
) -> list[str]:
    """Run prep + educational QA + translit + glyph checks together and return ALL blockers."""
    from vlp.audio.speech import leftover_latin
    from vlp.lessons.lesson import Lesson
    from vlp.qa.review import FontBook, lesson_glyph_problems

    issues: list[str] = []
    try:
        elig = check_video_production_eligibility(project, series_key, episode_id)
    except PrepWorkspaceError as exc:
        return [exc.message]
    if not elig.get("eligible"):
        for r in elig.get("block_reasons") or []:
            if r:
                msg = (
                    "Could not validate the answer. Check the question, options and source key."
                    if "answer_verification" in str(r)
                    else str(r)
                )
                if msg not in issues:
                    issues.append(msg)

    try:
        series = project.series(series_key)
        lp = series.lesson_path(episode_id)
    except ConfigError:
        return issues
    if not lp.is_file():
        return issues

    try:
        data = json.loads(lp.read_text(encoding="utf-8"))
        meta = data.get("meta") if isinstance(data, dict) else None
        if isinstance(meta, Mapping) and meta.get("render_blocked"):
            for f in meta.get("educational_qa_findings") or []:
                if isinstance(f, Mapping) and str(f.get("severity") or "") == "blocking":
                    msg = str(f.get("message") or f.get("code") or "")
                    if msg and msg not in issues:
                        issues.append(f"QA: {msg}")
        lesson = Lesson.load(lp)
        style = project.style()
        words = dict(data.get("translit") or {}) if isinstance(data.get("translit"), dict) else {}
        spoken_mr = data.get("spoken_mr") if isinstance(data.get("spoken_mr"), dict) else None
        base_lang = str(data.get("language") or "mr")
        unmapped: set[str] = set()
        for sl in data.get("slides") or []:
            if not isinstance(sl, dict):
                continue
            for item in sl.get("say") or []:
                if not isinstance(item, str) or ":" not in item:
                    continue
                txt = item.split(":", 1)[1].split("|", 1)[0]
                unmapped.update(
                    leftover_latin(base_lang, txt, style, words, base_lang=base_lang, lesson_spoken=spoken_mr)
                )
        if unmapped:
            issues.append(f"Translit: unmapped English word(s) {sorted(unmapped)}")
        theme = str(((series.data.get("style") or {}).get("theme")) or "light_whiteboard")
        glyph_probs = lesson_glyph_problems(lesson, FontBook(style, theme))
        if glyph_probs:
            bad = ", ".join(f"{ch!r}" for ch in list(glyph_probs)[:4])
            issues.append(f"Glyph: missing glyph(s) {bad}")
    except (OSError, ValueError, KeyError, ConfigError) as exc:
        issues.append(f"Lesson check error: {exc}")

    return issues


def _built_lesson_block_reason(series: Series, episode_id: str) -> str:
    """Return the first blocking QA reason stored on the built lesson JSON, or empty string."""
    try:
        lp = series.lesson_path(episode_id)
        if not lp.is_file():
            return ""
        data = json.loads(lp.read_text(encoding="utf-8"))
        meta = data.get("meta") if isinstance(data, dict) else None
        if not isinstance(meta, Mapping) or not meta.get("render_blocked"):
            return ""
        findings = meta.get("educational_qa_findings") or []
        blocking = [
            str(f.get("message") or f.get("code") or "")
            for f in findings
            if isinstance(f, Mapping) and str(f.get("severity") or "") == "blocking"
        ]
        if blocking:
            return f"Blocked by QA: {blocking[0]}"
        return "Built lesson is marked render_blocked — rebuild or fix flagged items in Lesson Prep"
    except (OSError, ValueError, KeyError):
        return ""


def get_studio_topic_status(project: Project, series_key: str, episode_id: str) -> dict[str, Any]:
    """Return Stage 2 preview & 5-step status for one topic."""
    if not IDENT.fullmatch(series_key) or not IDENT.fullmatch(episode_id):
        raise StudioError("Invalid series or topic identifier.", status=400)
    try:
        series = project.series(series_key)
    except (ConfigError, OSError, ValueError) as exc:
        raise StudioError("Series not found.", status=404) from exc

    # An in-flight preparation may hold the source or state lock. Poll only its progress.
    live = get_studio_job_status(series_key, episode_id)
    if live and live["status"] == "running":
        steps = _build_pipeline_steps(prepared=False, ollama_state="pending", ollama_note="Waiting",
                                      rebuilt=False, render_state="pending", render_note="Waiting",
                                      qa_state="pending", qa_note="Waiting")
        current = int(live.get("active_step") or 1)
        for index, step in enumerate(steps, 1):
            step["status"] = step["state"] = "done" if index < current else "running" if index == current else "pending"
            step["note"] = "Completed" if index < current else str(live["detail"]) if index == current else "Waiting"
        return {"series": series_key, "episode": episode_id, "state": "running", "steps": steps,
                "pipeline_running": True, "has_video": False, "qa_passed": False,
                "pipeline_job": {key: live.get(key) for key in ("status", "active_step", "detail", "elapsed_s", "error")},
                **human_gate_flags()}

    try:
        obj = inspect_objective(project, series_key, episode_id)
    except PrepWorkspaceError as exc:
        raise StudioError(exc.message, status=exc.status) from exc

    vid = obj.get("video_status") or obj.get("video") or {}
    state = str(vid.get("state") or "not_started")
    has_video = bool(vid.get("video_exists")) or (asset_path(series, episode_id, "final.mp4") is not None)
    thumb = next((n for n in ("thumbnail.png", "thumbnail.jpg") if asset_path(series, episode_id, n)), None)
    qa = _safe_qa_details(project, series_key, episode_id)
    qa_status = str((qa or {}).get("status") or "missing")
    qa_passed = qa_status == "recorded"
    checks = list((qa or {}).get("checks") or [])
    checks_passed = sum(1 for c in checks if isinstance(c, Mapping) and c.get("passed"))

    summary = obj.get("status_summary") or {}
    missing_count = int(summary.get("missing") or 0)
    needs_review_count = int(summary.get("needs_review") or 0)
    lesson_exists = bool(vid.get("lesson_exists"))

    production = _latest_production(project, series, episode_id)
    status = production.get("status")
    active = status in ("queued", "running", "retry_wait")
    blocked = status in ("needs_input", "failed", "paused")
    checking = production.get("stage") in ("qa", "preview")
    if (active or blocked) and not checking:
        has_video = False
        render_state = "running" if active else "attention"
        render_note = "Rendering voiceover and slides…" if active else "Generation stopped. Check Batch History."
        if production.get("error_code") == "TTS_REQUIRED":
            render_note = f"Batch voice ({production['tts']}) no longer matches the series. Regenerate with the current voice."
        elif blocked and production.get("error_code"):
            render_note += f" ({production['error_code']})"
    elif has_video:
        render_state = "done"
        render_note = "Preview video ready to watch"
    elif state in ("running", "queued", "rendering"):
        render_state = "running"
        render_note = "Rendering voiceover and slides…"
    else:
        render_state = "pending"
        if missing_count > 0:
            render_note = f"{missing_count} explanation field(s) still missing"
        else:
            pf_issues = preflight_studio_topic(project, series_key, episode_id)
            if not pf_issues:
                render_note = "Ready to render"
            else:
                render_state = "attention"
                render_note = " · ".join(pf_issues[:3]) + (
                    f" (+{len(pf_issues) - 3} more)" if len(pf_issues) > 3 else ""
                )

    if active or blocked:
        qa_passed = False
        checks_passed = 0
        checks = []
        qa_step_state = ("running" if active else "attention") if checking else "pending"
        qa_status = qa_step_state
        qa_note = ("Checking video" if active else "Check Batch History") if checking else "Waiting for a new video"
    elif qa_passed:
        qa_step_state = "done"
        qa_note = f"Passed ({checks_passed}/{len(checks)} checks)" if checks else "All quality checks passed"
    elif qa_status == "failed":
        qa_step_state = "attention"
        failures = [f"{c.get('name')}: {c.get('value')}" for c in checks if isinstance(c, Mapping) and not c.get("passed")]
        qa_note = " · ".join(failures) or "Quality check reported issues — review or regenerate"
    elif has_video:
        qa_step_state = "attention"
        qa_note = "Quality report pending or stale"
    else:
        qa_step_state = "pending"
        qa_note = "Runs automatically after video render"

    # If the authored lesson JSON already has the required stages (e.g. completed
    # via CLI or direct edit after an older prep draft), do not report stale
    # blocking_fields from an outdated prepared.json snapshot.
    if missing_count > 0 and lesson_exists and _lesson_is_complete(series, episode_id):
        missing_count = 0

    ollama_state = "done" if missing_count == 0 else "attention"
    ollama_note = (
        "All explanation fields filled"
        if missing_count == 0
        else f"{missing_count} field(s) missing — click Auto-fill & Generate below"
    )

    steps = _build_pipeline_steps(
        prepared=bool(obj.get("template") or lesson_exists or has_video),
        ollama_state=ollama_state,
        ollama_note=ollama_note,
        rebuilt=lesson_exists or has_video,
        render_state=render_state,
        render_note=render_note,
        qa_state=qa_step_state,
        qa_note=qa_note,
    )

    rec = recommend_teaching_style(subject=series_key, language=series.language)
    job = get_studio_job_status(series_key, episode_id)
    pipeline_running = bool(job is not None and job.get("status") == "running")
    if pipeline_running and job is not None:
        has_video = qa_passed = False
        qa_status = "pending"
        qa_note = "Waiting for a new video"
        active_idx = max(1, min(len(steps), int(job.get("active_step") or 1))) - 1
        for idx, step in enumerate(steps):
            if idx < active_idx:
                step["status"] = step["state"] = "done"
            elif idx == active_idx:
                step["status"] = step["state"] = "running"
                if job.get("detail"):
                    step["note"] = step["detail"] = str(job["detail"])
            else:
                step["status"] = step["state"] = "pending"
                step["note"] = "Waiting for the previous step"
    elif job and job.get("status") == "error" and not active:
        has_video = qa_passed = False
        idx = max(1, min(4, int(job.get("active_step") or 1))) - 1
        steps[idx].update(status="attention", note=job.get("error") or "Generation stopped")
        for step in steps[idx + 1:]:
            step.update(status="pending", note="Waiting for the previous step")
    unverified_mcqs: list[dict[str, Any]] = []
    if missing_count == 0 and not pipeline_running:
        unverified_mcqs = _collect_unverified_mcqs(project, series_key, episode_id)
    return {
        "series": series_key,
        "episode": episode_id,
        "title": str(obj.get("topic_title") or obj.get("title") or episode_id),
        "code": str(obj.get("objective_id") or episode_id),
        "state": "running" if pipeline_running or active else status if blocked else state,
        "pipeline_running": pipeline_running or active,
        "run_id": production.get("run_id"),
        "pipeline_job": (
            {
                "status": job.get("status"),
                "active_step": job.get("active_step"),
                "detail": job.get("detail"),
                "elapsed_s": job.get("elapsed_s", 0.0),
                "error": job.get("error"),
            }
            if job is not None
            else None
        ),
        "has_video": has_video,
        "video_url": f"/api/preview/{series_key}/{episode_id}/final.mp4" if has_video else None,
        "thumbnail_url": f"/api/preview/{series_key}/{episode_id}/{thumb}" if thumb else None,
        "missing_count": missing_count,
        "needs_review_count": needs_review_count,
        "unverified_mcqs": unverified_mcqs,
        "source_review": obj.get("source_review"),
        "recommended_teaching_style": rec["recommended_style"],
        "steps": steps,
        "qa": {
            "passed": qa_passed,
            "status": qa_status,
            "checks_passed": checks_passed,
            "checks_total": len(checks),
            "warnings": list((qa or {}).get("warnings") or []),
            "summary": qa_note,
        },
        "revisions": list_episode_revisions(series, episode_id),
        **human_gate_flags(),
    }


_STUDIO_JOBS_LOCK = threading.Lock()
_STUDIO_JOBS: dict[tuple[str, str], dict[str, Any]] = {}


def _set_studio_job(series_key: str, episode_id: str, **updates: Any) -> dict[str, Any]:
    key = (series_key, episode_id)
    with _STUDIO_JOBS_LOCK:
        cur = dict(_STUDIO_JOBS.get(key) or {})
        cur.update(updates)
        _STUDIO_JOBS[key] = cur
        return dict(cur)


def get_studio_job_status(series_key: str, episode_id: str) -> dict[str, Any] | None:
    """Return live progress for a background Studio topic pipeline job, if any."""
    with _STUDIO_JOBS_LOCK:
        raw = _STUDIO_JOBS.get((series_key, episode_id))
        if raw is None:
            return None
        out = dict(raw)
    started = float(out.get("started_at") or 0.0)
    if out.get("status") == "running" and started > 0:
        out["elapsed_s"] = round(max(0.0, time.monotonic() - started), 1)
    return out


def clear_studio_job_status(series_key: str, episode_id: str) -> None:
    """Clear tracked background job state (used by tests and explicit resets)."""
    with _STUDIO_JOBS_LOCK:
        _STUDIO_JOBS.pop((series_key, episode_id), None)


def start_studio_topic_pipeline(
    project: Project,
    payload: Mapping[str, Any],
    *,
    queue_render_fn: Callable[[str, str, str], tuple[str | None, str | None]] | None = None,
) -> dict[str, Any]:
    """Start the Studio topic pipeline in a background thread and return immediately (202)."""
    series_key = str(payload.get("series") or "").strip()
    episode_id = str(payload.get("episode") or "").strip()
    if not IDENT.fullmatch(series_key) or not IDENT.fullmatch(episode_id):
        raise StudioError("Choose a valid series and topic.", status=400)

    mode = str(payload.get("mode") or "generate").strip().lower()
    if mode not in {"generate", "regenerate", "render_only"}:
        raise StudioError("Mode must be 'generate', 'regenerate', or 'render_only'.", status=400)

    existing = get_studio_job_status(series_key, episode_id)
    if existing is not None and existing.get("status") == "running":
        return {
            "series": series_key,
            "episode": episode_id,
            "status": "running",
            "already_running": True,
            "active_step": int(existing.get("active_step") or 1),
            "detail": str(existing.get("detail") or "Pipeline already running…"),
            "elapsed_s": float(existing.get("elapsed_s") or 0.0),
            **human_gate_flags(),
        }

    started = time.monotonic()
    _set_studio_job(
        series_key,
        episode_id,
        status="running",
        active_step=1,
        detail="Preparing lesson content & reading source PDFs (first scan is cached)…",
        started_at=started,
        elapsed_s=0.0,
        error=None,
    )

    def _progress(step: int, detail: str) -> None:
        _set_studio_job(series_key, episode_id, active_step=step, detail=detail)

    def _worker() -> None:
        try:
            res = run_studio_topic_pipeline(
                project,
                payload,
                queue_render_fn=queue_render_fn,
                _progress_cb=_progress,
            )
            _set_studio_job(
                series_key,
                episode_id,
                status="queued" if res.get("run_id") else (
                    "error" if res.get("status") in {"busy", "error"} else str(res.get("status") or "done")
                ),
                active_step=4 if res.get("run_id") else 5,
                detail=str(
                    (res.get("steps") or [{}, {}, {}, {}])[3].get("note")
                    if not res.get("run_id") and len(res.get("steps") or []) >= 4
                    else res.get("status") or "done"
                ),
                error=str(
                    (res.get("steps") or [{}, {}, {}, {}])[3].get("note")
                    if not res.get("run_id") and res.get("status") in {"busy", "error"} and len(res.get("steps") or []) >= 4
                    else ""
                ) or None,
                elapsed_s=round(max(0.0, time.monotonic() - started), 1),
                result=res,
            )
        except Exception as exc:
            _set_studio_job(
                series_key,
                episode_id,
                status="error",
                detail=str(exc),
                error=str(exc),
                elapsed_s=round(max(0.0, time.monotonic() - started), 1),
            )

    threading.Thread(
        target=_worker,
        name=f"studio-run-{series_key}-{episode_id}",
        daemon=True,
    ).start()

    steps = _build_pipeline_steps(
        prepared=False,
        ollama_state="pending",
        ollama_note="Waiting for source preparation",
        rebuilt=False,
        render_state="pending",
        render_note="Waiting for lesson slides",
        qa_state="pending",
        qa_note="Runs automatically after video render",
    )
    if steps:
        steps[0]["status"] = steps[0]["state"] = "running"
        steps[0]["note"] = steps[0]["detail"] = "Preparing lesson content & reading source PDFs (first scan is cached)…"
    return {
        "series": series_key,
        "episode": episode_id,
        "status": "running",
        "overall_status": "preparing",
        "active_step": 1,
        "detail": "Preparing lesson content & reading source PDFs (first scan is cached)…",
        "steps": steps,
        **human_gate_flags(),
    }


def _collect_unverified_mcqs(
    project: Project,
    series_key: str,
    episode_id: str,
) -> list[dict[str, Any]]:
    """Surface locally validated drafts for final review without repeating eligibility scans."""
    from vlp.lessons import lesson_prep

    try:
        series = project.series(series_key)
        prep_path = lesson_prep.prepared_objective_path(series, episode_id)
        if not prep_path.is_file():
            return []
        rec = json.loads(prep_path.read_text(encoding="utf-8"))
        mcqs = (rec.get("template") or {}).get("mcqs") if isinstance(rec, dict) else None
        if not isinstance(mcqs, list):
            return []
    except (OSError, ValueError, KeyError):
        return []
    out: list[dict[str, Any]] = []
    review_indices = [
        idx for idx in range(len(mcqs))
        if (rec.get("field_statuses") or {}).get(f"mcqs.{idx}.answer_verification") == "NEEDS_REVIEW"
        and f"mcqs.{idx}.answer_verification" not in (rec.get("blocking_fields") or [])
    ]
    for idx in review_indices:
        if not isinstance(mcqs[idx], Mapping):
            continue
        item = mcqs[idx]
        options = [str(opt) for opt in (item.get("options") or [])]
        raw_ans = item.get("answer")
        answer = int(raw_ans) if isinstance(raw_ans, int) and not isinstance(raw_ans, bool) else 1
        out.append({
            "index": idx,
            "q": str(item.get("q") or ""),
            "options": options,
            "answer": answer,
            "method": str(item.get("method") or ""),
            "why_right": str(item.get("why_right") or ""),
            "source": str(item.get("source") or item.get("paper_ref") or "draft"),
        })
    return out


def confirm_studio_mcq_answers(project: Project, payload: Mapping[str, Any]) -> dict[str, Any]:
    """Record explicit owner confirmation for one or more unverified MCQ answers."""
    from vlp.lessons import lesson_prep
    from vlp.util import atomic_write_json

    series_key = str(payload.get("series") or "").strip()
    episode_id = str(payload.get("episode") or "").strip()
    verifier = str(payload.get("verified_by") or "").strip()
    confirmations = payload.get("confirmations")
    if not IDENT.fullmatch(series_key) or not IDENT.fullmatch(episode_id):
        raise StudioError("Choose a valid series and topic.", status=400)
    if not verifier or verifier.upper() == "MISSING":
        raise StudioError("Enter your name in 'Verified by' to confirm MCQ answers.", status=400)
    if not isinstance(confirmations, list) or not confirmations:
        raise StudioError("Select at least one MCQ to confirm.", status=400)

    try:
        series = project.series(series_key)
    except ConfigError as exc:
        raise StudioError(str(exc), status=404) from exc
    prep_path = lesson_prep.prepared_objective_path(series, episode_id)
    if not prep_path.is_file():
        raise StudioError("Prepared objective file not found.", status=404)
    try:
        rec = json.loads(prep_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise StudioError("Could not read prepared objective.", status=500) from exc
    mcqs = (rec.get("template") or {}).get("mcqs") if isinstance(rec, dict) else None
    if not isinstance(mcqs, list):
        raise StudioError("No MCQs found for this topic.", status=400)

    statuses = dict(rec.get("field_statuses") or {})
    confirmed = 0
    for entry in confirmations:
        if not isinstance(entry, Mapping):
            continue
        idx = entry.get("index")
        if not isinstance(idx, int) or isinstance(idx, bool) or idx < 0 or idx >= len(mcqs):
            continue
        mcq = mcqs[idx]
        if not isinstance(mcq, dict):
            continue
        options = mcq.get("options") or []
        edited_q = entry.get("q")
        if isinstance(edited_q, str) and edited_q.strip() and edited_q.strip() != str(mcq.get("q") or "").strip():
            mcq["q"] = edited_q.strip()
            statuses[f"mcqs.{idx}.q"] = "TEACHER_VERIFIED"
        ans = entry.get("answer")
        if isinstance(ans, int) and not isinstance(ans, bool) and 1 <= ans <= max(1, len(options)):
            mcq["answer"] = ans
            statuses[f"mcqs.{idx}.answer"] = "TEACHER_VERIFIED"
        mcq["answer_verification"] = {
            "status": "human_verified",
            "verified_by": verifier,
            "detail": f"Confirmed in Lesson Studio by {verifier}",
        }
        statuses[f"mcqs.{idx}.answer_verification"] = "TEACHER_VERIFIED"
        confirmed += 1

    if not confirmed:
        raise StudioError("No matching MCQs were updated.", status=400)

    rec["field_statuses"] = statuses
    updated = lesson_prep._recompute_record_statuses(rec, sources_root=series.sources_root)
    atomic_write_json(prep_path, updated)
    return {
        "confirmed": confirmed,
        "topic": get_studio_topic_status(project, series_key, episode_id),
        **human_gate_flags(),
    }


def _auto_heal_prepared_objective(
    project: Project,
    series_key: str,
    episode_id: str,
) -> dict[str, Any]:
    """Promote verbatim evidence drafts and run source/key/truth_verifier auto-repair."""
    from vlp.lessons import lesson_prep
    from vlp.util import atomic_write_json

    try:
        series = project.series(series_key)
        prep_path = lesson_prep.prepared_objective_path(series, episode_id)
        if not prep_path.is_file():
            return {"changed": False, "repairs": 0, "evidence_promoted": 0}
        rec = json.loads(prep_path.read_text(encoding="utf-8"))
        if not isinstance(rec, dict) or not isinstance(rec.get("template"), dict):
            return {"changed": False, "repairs": 0, "evidence_promoted": 0}
    except (OSError, ValueError, KeyError):
        return {"changed": False, "repairs": 0, "evidence_promoted": 0}

    template = rec["template"]
    statuses = dict(rec.get("field_statuses") or {})
    promoted = 0
    mcqs = template.get("mcqs")
    if isinstance(mcqs, list):
        for idx, mcq in enumerate(mcqs):
            if not isinstance(mcq, dict):
                continue
            if not str(mcq.get("evidence_quote") or "").strip():
                draft = mcq.get("evidence_draft")
                quotes = draft.get("evidence_quotes") if isinstance(draft, dict) else None
                if isinstance(quotes, list) and quotes and str(quotes[0] or "").strip():
                    mcq["evidence_quote"] = str(quotes[0]).strip()
                    statuses[f"mcqs.{idx}.evidence_quote"] = "DETERMINISTICALLY_PREPARED"
                    promoted += 1

    before_tpl = json.dumps(template, sort_keys=True, ensure_ascii=False)
    template, sanitized_n = _sanitize_tree_homoglyphs(template)
    rec["template"] = template
    rec["field_statuses"] = statuses
    updated = lesson_prep._recompute_record_statuses(rec, sources_root=series.sources_root)
    repairs = len(updated.get("auto_repairs") or [])
    after_tpl = json.dumps(updated.get("template"), sort_keys=True, ensure_ascii=False)
    changed = bool(promoted or repairs or sanitized_n or before_tpl != after_tpl)
    if changed:
        atomic_write_json(prep_path, updated)
    return {"changed": changed, "repairs": repairs, "evidence_promoted": promoted, "sanitized": sanitized_n}


def _needs_mcq_draft(prepared: Mapping[str, Any]) -> bool:
    return any(
        isinstance(entry, Mapping)
        and str(entry.get("field") or "") == "mcqs"
        and str(entry.get("status") or "").upper() == "MISSING"
        for entry in (prepared.get("missing_report") or [])
    )


def _missing_non_mcq_count(prepared: Mapping[str, Any]) -> int:
    return sum(
        1
        for entry in (prepared.get("missing_report") or [])
        if isinstance(entry, Mapping)
        and str(entry.get("field") or "") != "mcqs"
        and str(entry.get("status") or "").upper() == "MISSING"
    )


def _collect_unresolved_fields(inspected: Mapping[str, Any]) -> list[dict[str, str]]:
    """Return a compact, deduplicated list of only genuinely blocking fields for inline Studio fixing."""
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    template_raw = inspected.get("template")
    template: Mapping[str, Any] = template_raw if isinstance(template_raw, Mapping) else {}
    for diag in inspected.get("field_diagnostics") or []:
        if not isinstance(diag, Mapping) or diag.get("severity") != "blocking":
            continue
        field = str(diag.get("field") or "").strip()
        if not field or field in seen:
            continue
        seen.add(field)
        out.append({
            "field": field,
            "code": str(diag.get("code") or "blocking"),
            "message": str(diag.get("message") or "Needs review before rendering."),
            "current": "",
        })
    for entry in inspected.get("missing_report") or []:
        if not isinstance(entry, Mapping) or not entry.get("blocks_render"):
            continue
        field = str(entry.get("field") or "").strip()
        if not field or field in seen:
            continue
        seen.add(field)
        out.append({
            "field": field,
            "code": str(entry.get("status") or "MISSING"),
            "message": str(entry.get("why_required") or "Required field is missing."),
            "current": str(template.get(field) or "") if isinstance(template.get(field), str) else "",
        })
    return out


def run_studio_topic_pipeline(
    project: Project,
    payload: Mapping[str, Any],
    *,
    queue_render_fn: Callable[[str, str, str], tuple[str | None, str | None]] | None = None,
    _progress_cb: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Run the unified VLP pipeline for a topic (Prepare -> Ollama -> Rebuild -> Render)."""
    series_key = str(payload.get("series") or "").strip()
    episode_id = str(payload.get("episode") or "").strip()
    if not IDENT.fullmatch(series_key) or not IDENT.fullmatch(episode_id):
        raise StudioError("Choose a valid series and topic.", status=400)

    mode = str(payload.get("mode") or "generate").strip().lower()
    if mode not in {"generate", "regenerate", "render_only"}:
        raise StudioError("Mode must be 'generate', 'regenerate', or 'render_only'.", status=400)

    raw_style = payload.get("teaching_style")
    teaching_style = str(raw_style).strip() if isinstance(raw_style, str) and raw_style.strip() else None
    use_ollama = bool(payload.get("use_ollama", True))
    raw_model = payload.get("ollama_model")
    ollama_model = str(raw_model).strip() if isinstance(raw_model, str) and raw_model.strip() else None
    raw_ai_provider = str(payload.get("ai_provider") or "auto").strip().lower() or "auto"
    if raw_ai_provider not in {"auto", "ollama", "gemini", "groq", "openrouter"}:
        raw_ai_provider = "auto"
    cloud_consent = bool(payload.get("cloud_consent", False))
    raw_cloud_model = payload.get("cloud_model")
    cloud_model = str(raw_cloud_model).strip() if isinstance(raw_cloud_model, str) and raw_cloud_model.strip() else None
    tts = str(payload.get("tts") or "").strip()

    # Smart single-button behavior: automatically preserve a complete authored lesson
    # (official questions, teacher edits, fixes) instead of overwriting it from stale
    # prepared.json snapshots. If prepared.json was validly updated/verified after the
    # last build (prepared_digest changed without blocking_fields), rebuild automatically.
    effective_mode = mode
    if mode in {"generate", "regenerate"}:
        _existing_prepared: Mapping[str, Any] | None = None
        with contextlib.suppress(PrepWorkspaceError):
            _existing_prepared = inspect_objective(project, series_key, episode_id)
        if _lesson_is_complete(project.series(series_key), episode_id, prepared=_existing_prepared):
            effective_mode = "render_only"

    if effective_mode == "render_only":
        series = project.series(series_key)
        lp = series.lesson_path(episode_id)
        if not lp.is_file():
            raise StudioError("No lesson file exists yet. Click Generate Video first.", status=400)
        if _progress_cb is not None:
            _progress_cb(4, "Rendering video with your current lesson content (reusing unchanged chunks)…")
        if queue_render_fn is None:
            raise StudioError("Render queue is unavailable.", status=500)
        render_run_id, queue_err = queue_render_fn(series_key, episode_id, tts)
        if queue_err:
            raise StudioError(queue_err, status=409)
        topic = get_studio_topic_status(project, series_key, episode_id)
        return {
            "status": "queued",
            "mode": "render_only",
            "run_id": render_run_id,
            "message": "Rendering started using your existing lesson content and cached chunks.",
            "topic": topic,
            "steps": topic.get("steps") or [],
        }

    # Step 1: Prepare lesson content from sources/
    if _progress_cb is not None:
        _progress_cb(1, "Preparing lesson content & checking cached source PDFs…")
    try:
        prepared = prepare_objective_workspace(project, series_key, episode_id, force=False)
    except PrepWorkspaceError as exc:
        raise StudioError(exc.message, status=exc.status) from exc

    vid = prepared.get("video_status") or prepared.get("video") or {}
    if vid.get("protected"):
        raise StudioError("Protected episode. Create a new revision first.", status=409)
    backup_info: dict[str, Any] | None = None
    if vid.get("video_exists") or vid.get("lesson_exists"):
        try:
            backup_info = backup_existing_revision(project, series_key, episode_id, reason="studio-" + mode)
        except (PrepWorkspaceError, OSError) as exc:
            raise StudioError("Could not back up this revision. Rebuild stopped.", status=409) from exc
        if not backup_info.get("backed_up"):
            raise StudioError("No revision saved. Rebuild stopped.", status=409)

    # Step 1b (Phase 1 & 3): Auto-promote verbatim evidence drafts and run source/key/truth_verifier auto-repair.
    heal_before = _auto_heal_prepared_objective(project, series_key, episode_id)
    if heal_before["changed"]:
        with contextlib.suppress(PrepWorkspaceError):
            prepared = inspect_objective(project, series_key, episode_id)

    summary = prepared.get("status_summary") or {}
    missing_count = int(summary.get("missing") or 0)

    # Step 2: Optional auto-fill for MISSING fields only (Auto: Ollama -> Gemini -> Groq -> OpenRouter :free)
    if _progress_cb is not None:
        _progress_cb(2, "Checking/auto-filling missing explanations…")
    ollama_state = "done"
    ollama_note = (
        f"Auto-healed {heal_before['repairs']} repair(s), {heal_before['evidence_promoted']} evidence quote(s)"
        if (heal_before["repairs"] or heal_before["evidence_promoted"])
        else "All explanations already filled"
    )
    if missing_count > 0:
        cloud_order = ("gemini", "groq", "openrouter")
        provider_labels = {
            "ollama": "local Ollama",
            "gemini": "Gemini (free)",
            "groq": "Groq (free)",
            "openrouter": "OpenRouter (:free)",
        }
        cloud_providers = (cloud_ai_status().get("providers") or {})
        candidates: list[str]
        if raw_ai_provider == "auto":
            candidates = (["ollama"] if use_ollama else []) + [
                p for p in cloud_order if bool((cloud_providers.get(p) or {}).get("configured"))
            ]
        elif raw_ai_provider == "ollama":
            candidates = ["ollama"] if use_ollama else []
        else:
            candidates = [raw_ai_provider]

        notes: list[str] = []
        total_drafted = 0
        used_labels: list[str] = []
        needs_consent = False
        for cand in candidates:
            if missing_count <= 0:
                break
            label = provider_labels.get(cand, cand)
            if cand == "ollama":
                status = check_ollama_status()
                if not status.get("available"):
                    notes.append("Ollama offline")
                    continue
                if _progress_cb is not None:
                    _progress_cb(2, f"Drafting {missing_count} missing field(s) with {label}…")
                try:
                    drafted_n = 0
                    if _missing_non_mcq_count(prepared) > 0:
                        filled = fill_missing_explanations_with_ollama(
                            project,
                            series_key,
                            episode_id,
                            model=ollama_model or status.get("recommended_model"),
                        )
                        _auto_heal_prepared_objective(project, series_key, episode_id)
                        prepared = inspect_objective(project, series_key, episode_id) if filled else filled
                        drafted_n += len(filled.get("filled_fields") or filled.get("drafted_fields") or [])
                    if _needs_mcq_draft(prepared):
                        if _progress_cb is not None:
                            _progress_cb(2, f"Drafting practice MCQ with {label}…")
                        draft_practice_mcq_for_objective(
                            project,
                            series_key,
                            episode_id,
                            provider="ollama",
                            model=ollama_model or status.get("recommended_model"),
                            consent=False,
                        )
                        _auto_heal_prepared_objective(project, series_key, episode_id)
                        prepared = inspect_objective(project, series_key, episode_id)
                        drafted_n += 1
                    missing_count = int((prepared.get("status_summary") or {}).get("missing") or 0)
                    total_drafted += drafted_n
                    if label not in used_labels:
                        used_labels.append(label)
                except PrepWorkspaceError as exc:
                    notes.append(f"Ollama skipped: {exc.message}")
            else:
                configured = bool((cloud_providers.get(cand) or {}).get("configured"))
                if not configured:
                    notes.append(f"{label} key missing")
                    continue
                if not cloud_consent:
                    needs_consent = True
                    continue
                if _progress_cb is not None:
                    _progress_cb(2, f"Drafting {missing_count} missing field(s) with {label}…")
                try:
                    drafted_n = 0
                    if _missing_non_mcq_count(prepared) > 0:
                        filled = fill_missing_explanations_with_cloud(
                            project,
                            series_key,
                            episode_id,
                            provider=cand,
                            model=(cloud_model if cand == raw_ai_provider else None),
                            consent=True,
                        )
                        _auto_heal_prepared_objective(project, series_key, episode_id)
                        prepared = inspect_objective(project, series_key, episode_id) if filled else filled
                        drafted_n += len(filled.get("filled_fields") or filled.get("drafted_fields") or [])
                    if _needs_mcq_draft(prepared):
                        if _progress_cb is not None:
                            _progress_cb(2, f"Drafting practice MCQ with {label}…")
                        draft_practice_mcq_for_objective(
                            project,
                            series_key,
                            episode_id,
                            provider=cand,
                            model=(cloud_model if cand == raw_ai_provider else None),
                            consent=True,
                        )
                        _auto_heal_prepared_objective(project, series_key, episode_id)
                        prepared = inspect_objective(project, series_key, episode_id)
                        drafted_n += 1
                    missing_count = int((prepared.get("status_summary") or {}).get("missing") or 0)
                    total_drafted += drafted_n
                    if label not in used_labels:
                        used_labels.append(label)
                except PrepWorkspaceError as exc:
                    notes.append(f"{label} skipped: {exc.message}")

        if missing_count == 0:
            ollama_state = "done"
            via = " + ".join(used_labels) if used_labels else "auto-fill"
            ollama_note = (
                f"Drafted {total_drafted} teaching field(s) with {via}"
                if total_drafted
                else f"All fields verified with {via}"
            )
        elif needs_consent and not used_labels:
            ollama_state = "attention"
            ollama_note = (
                f"{missing_count} field(s) missing — allow cloud AI consent and click Auto-fill & Generate"
            )
        elif used_labels:
            ollama_state = "attention"
            ollama_note = (
                f"Drafted {total_drafted} with {' + '.join(used_labels)}; {missing_count} field(s) still missing"
            )
        elif notes:
            ollama_state = "attention"
            ollama_note = f"{missing_count} field(s) missing — {' · '.join(notes[:2])}"
        elif not use_ollama and raw_ai_provider == "ollama":
            ollama_state = "attention"
            ollama_note = f"{missing_count} field(s) missing (Ollama auto-fill turned off)"
        else:
            ollama_state = "attention"
            ollama_note = f"{missing_count} field(s) missing — start Ollama or configure a free cloud key"

    # Step 3: Rebuild only after the previous revision has been preserved.
    if _progress_cb is not None:
        _progress_cb(3, "Selecting visuals & building slides…")
    rebuilt = False
    rebuild_note = "Waiting for missing explanations"
    try:
        preview = build_objective_lesson_preview(
            project,
            series_key,
            episode_id,
            force=True,
            teaching_style=teaching_style,
        )
        rebuilt = preview.get("status") == "built" and bool(preview.get("render_eligible"))
        rebuild_note = str(preview.get("message") or "Lesson preview is incomplete")
    except PrepWorkspaceError as exc:
        rebuild_note = exc.message

    # Step 3b: Auto-heal foreign-script homoglyphs and unmapped English loanwords on the built lesson JSON.
    healed_lesson = _auto_heal_lesson_translit_and_glyphs(project, series_key, episode_id)
    _stamp_prepared_digest(project.series(series_key), episode_id, prepared)
    if healed_lesson["sanitized"] or healed_lesson["translit_added"]:
        log.info(
            "Studio auto-healed %s/%s (sanitized=%d, translit_added=%d)",
            series_key,
            episode_id,
            healed_lesson["sanitized"],
            healed_lesson["translit_added"],
        )

    # Step 4: Unified pre-flight check (prep + QA + translit + glyph) & Render queue
    if _progress_cb is not None:
        _progress_cb(4, "Running pre-flight checks & queueing video render…")
    pf_issues = preflight_studio_topic(project, series_key, episode_id)
    try:
        elig = check_video_production_eligibility(project, series_key, episode_id)
    except PrepWorkspaceError as exc:
        elig = {"eligible": False, "reasons": [exc.message]}

    run_id: str | None = None
    render_state = "pending"
    render_note = "Waiting for required lesson text"
    overall_status = "needs_content"

    if not rebuilt:
        elig = {"eligible": False, "block_reasons": pf_issues or [rebuild_note]}
    elif pf_issues:
        elig = {"eligible": False, "block_reasons": pf_issues}
    if elig.get("eligible") and queue_render_fn is not None:
        queued_run_id, queue_err = queue_render_fn(series_key, episode_id, tts)
        if queued_run_id:
            run_id = queued_run_id
            render_state = "running"
            render_note = "Rendering voiceover & 1080p MP4 video…"
            overall_status = "queued"
        else:
            render_state = "attention"
            render_note = queue_err or "Could not start render worker right now"
            overall_status = "busy"
    elif elig.get("eligible"):
        render_state = "done" if vid.get("video_exists") else "pending"
        render_note = "Lesson ready for video rendering"
        overall_status = "ready"
    else:
        reasons = elig.get("block_reasons") or elig.get("reasons") or []
        render_state = "attention"
        render_note = str(reasons[0]) if reasons else "Complete missing explanation fields first"
        overall_status = "needs_content"

    steps = _build_pipeline_steps(
        prepared=True,
        ollama_state=ollama_state,
        ollama_note=ollama_note,
        rebuilt=rebuilt,
        render_state=render_state,
        render_note=render_note,
        qa_state="pending",
        qa_note="Runs automatically after video render",
    )
    steps[2]["note"] = rebuild_note

    topic_status = get_studio_topic_status(project, series_key, episode_id)
    blocking_fields: list[str] = []
    unresolved_fields: list[dict[str, str]] = []
    try:
        inspected_final = inspect_objective(project, series_key, episode_id)
        blocking_fields = list(inspected_final.get("blocking_fields") or [])
        unresolved_fields = _collect_unresolved_fields(inspected_final)
    except PrepWorkspaceError:
        blocking_fields = []
        unresolved_fields = []
    return {
        "series": series_key,
        "episode": episode_id,
        "mode": mode,
        "status": overall_status,
        "blocking_fields": blocking_fields,
        "unresolved_fields": unresolved_fields,
        "auto_heal": heal_before,
        "run_id": run_id,
        "backup": backup_info,
        "steps": steps,
        "topic": topic_status,
        **human_gate_flags(),
    }


def get_studio_publish_preview(project: Project, series_key: str, episode_id: str) -> dict[str, Any]:
    """Build Stage 3 editable YouTube metadata, thumbnail preview, and locked signoff info."""
    if not IDENT.fullmatch(series_key) or not IDENT.fullmatch(episode_id):
        raise StudioError("Invalid series or topic identifier.", status=400)
    try:
        series = project.series(series_key)
    except (ConfigError, OSError, ValueError) as exc:
        raise StudioError("Series not found.", status=404) from exc

    meta = _series_sources_meta(series)
    subtopic = exam_lesson.syllabus_subtopic_episode(series, episode_id) or {}
    ep_cfg = next(
        (e for e in (series.data.get("episodes") or []) if isinstance(e, Mapping) and str(e.get("id") or "") == episode_id),
        {},
    )
    code = str(subtopic.get("subtopic_id") or ep_cfg.get("syllabus_subtopic_id") or episode_id)
    topic_title = str(subtopic.get("title") or ep_cfg.get("topic") or ep_cfg.get("title") or episode_id)

    details = _safe_episode_details(project, series_key, episode_id)
    review = _safe_human_review_summary(project, series_key, episode_id)
    qa = _safe_qa_details(project, series_key, episode_id)

    recorded_meta = (details or {}).get("metadata") or {}
    exam_label = meta["exam"] or "Scholarship Exam"
    class_label = meta["class_label"]
    subject_label = meta["subject"] or series_key

    default_title_parts = [topic_title]
    scope_part = " ".join(p for p in (class_label, exam_label, subject_label) if p)
    if scope_part:
        default_title_parts.append(scope_part)
    if code and code != topic_title:
        default_title_parts.append(f"Topic {code}")
    default_title = " | ".join(default_title_parts)

    title = str(recorded_meta.get("title") or "").strip() or default_title

    default_desc = (
        f"{scope_part or series_key} — Topic {code}: {topic_title}.\n\n"
        "In this lesson:\n"
        "- Clear concept explanation with textbook examples\n"
        "- Common exam mistake to avoid\n"
        "- Practice MCQs with step-by-step reasoning"
    )
    description = str(recorded_meta.get("description") or "").strip() or default_desc

    # Channel privacy default
    visibility = "unlisted"
    channel_path = project.config_dir / "channel.yaml"
    if channel_path.is_file():
        try:
            ch = yaml.safe_load(channel_path.read_text(encoding="utf-8")) or {}
            if isinstance(ch, Mapping):
                yt = ch.get("youtube")
                if isinstance(yt, Mapping) and str(yt.get("privacy") or "").lower() in {"private", "unlisted"}:
                    visibility = str(yt["privacy"]).lower()
        except (OSError, yaml.YAMLError):
            pass

    playlist = " ".join(p for p in (class_label, exam_label, subject_label) if p) or series_key

    has_video = asset_path(series, episode_id, "final.mp4") is not None
    thumb = next((n for n in ("thumbnail.png", "thumbnail.jpg") if asset_path(series, episode_id, n)), None)
    qa_passed = bool(qa is not None and qa.get("status") == "recorded")
    syllabus_verified = bool(subtopic) or bool(ep_cfg.get("syllabus_objective_id") or ep_cfg.get("syllabus_subtopic_id"))

    checklist = [
        {
            "id": "video",
            "label": "Preview video rendered",
            "passed": has_video,
        },
        {
            "id": "qa",
            "label": "Video QA passed (audio, sync, visuals)",
            "passed": qa_passed,
        },
        {
            "id": "syllabus",
            "label": f"Syllabus objective {code} & MCQ order verified",
            "passed": syllabus_verified,
        },
    ]

    return {
        "series": series_key,
        "episode": episode_id,
        "code": code,
        "topic_title": topic_title,
        "title": title,
        "description": description,
        "visibility": visibility,
        "playlist": playlist,
        "has_video": has_video,
        "video_url": f"/api/preview/{series_key}/{episode_id}/final.mp4" if has_video else None,
        "thumbnail_url": f"/api/preview/{series_key}/{episode_id}/{thumb}" if thumb else None,
        "checklist": checklist,
        "review_ready": bool((review or {}).get("ready", False)),
        "blocked": list((review or {}).get("blocked") or []),
        "lock_notice": "Approve & Publish stay locked until you explicitly enable publishing. Nothing uploads automatically.",
        "approve_enabled": False,
        "signoff_enabled": False,
        "publish_enabled": False,
        **human_gate_flags(),
    }
