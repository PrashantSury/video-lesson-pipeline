"""Local series planning. Only explicit starts reserve workflow jobs."""

import hashlib
import json
import re
import sqlite3
from contextlib import closing
from typing import Any

import yaml  # type: ignore[import-untyped]

from vlp.config import Project
from vlp.dashboard.generation_jobs import GenerationStore
from vlp.dashboard.reasons import explain_code, template_blockers, workflow_reason
from vlp.dashboard.snapshot import IDENT
from vlp.dashboard.source_jobs import SourceError, SourceStore, list_sources
from vlp.dashboard.status import derive_status, validated_render_provenance
from vlp.manifest import StateStore
from vlp.orchestrator.checkpoints import WorkflowStore
from vlp.util import atomic_write_bytes, atomic_write_json


def suggest_prefix(ids: list[str], fallback: str) -> str:
    for episode_id in ids:
        match = re.fullmatch(r"(.*?)(\d+)", episode_id)
        if match and 0 < len(match.group(1)) <= 120 and IDENT.fullmatch(match.group(1)):
            return match.group(1)
    return fallback[:110] + "-"


def mint_episode_ids(prefix: str, count: int, reserved: set[str]) -> list[str]:
    if not IDENT.fullmatch(prefix) or len(prefix) > 120 or not 1 <= count <= 32:
        raise ValueError("Use a short episode ID prefix and add 1 to 32 topics.")
    width = 2
    largest = 0
    for episode_id in reserved:
        if episode_id.casefold().startswith(prefix.casefold()):
            suffix = episode_id[len(prefix):]
            if suffix.isdigit():
                largest = max(largest, int(suffix))
                width = max(width, len(suffix))
    ids: list[str] = []
    number = largest + 1
    while len(ids) < count:
        episode_id = f"{prefix}{number:0{width}d}"
        if len(episode_id) > 128:
            raise ValueError("Episode ID exceeds the supported length.")
        if episode_id.casefold() not in reserved:
            ids.append(episode_id)
            reserved.add(episode_id.casefold())
        number += 1
    return ids


class Plan:
    def __init__(self, project: Project, key: str):
        folder = project.root / "content/series"
        self.keys = sorted(p.stem for p in folder.glob("*.yaml")
                           if IDENT.fullmatch(p.stem) and p.resolve().parent == folder.resolve()
                           and not p.is_symlink())
        if not self.keys or (key and key not in self.keys):
            raise ValueError("Select an existing series.")
        self.key = key or self.keys[0]
        s = self.series = project.series(self.key)
        if not IDENT.fullmatch(s.name) or not s.out_dir.resolve().is_relative_to(project.output_dir.resolve()):
            raise ValueError("Invalid series name.")
        self.source = s.path.read_bytes()
        if yaml.safe_load(self.source) != s.data:
            raise ValueError("Series changed. Refresh the planner.")
        self.path = s.path.relative_to(project.root).as_posix()
        self.order = s.out_dir / "planner-order.json"
        self.db = project.output_dir / "autopilot.db"
        self.runs: list[tuple[str, str, str]] = []
        reasons: dict[str, str | None] = {}
        if self.db.exists():
            with closing(sqlite3.connect(self.db.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                for episode, status, run, code in db.execute(
                    """SELECT episode,status,run_id,error_code FROM jobs JOIN runs USING(run_id)
                       WHERE series=? ORDER BY created_utc""", (self.path,)
                ).fetchall():
                    self.runs.append((episode, status, run))
                    reasons[episode] = code
        latest_runs = {episode: (status, run) for episode, status, run in self.runs}
        active = {
            episode: (status, run) for episode, (status, run) in latest_runs.items()
            if status not in ("failed", "ready_for_review", "skipped")
        }
        latest_jobs = {episode: status for episode, (status, _) in latest_runs.items()}
        generation_latest: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
        for generation in GenerationStore(
            project.output_dir / "dashboard-generation.sqlite", create=False
        ).list(self.key, limit=50):
            for result in generation["results"]:
                generation_latest.setdefault(result["episode"], (generation, result))
        with StateStore(s.out_dir).open(read_only=True) as store:
            states = {ep.id: ep for ep in store.all()}
        self.topics = {ep["id"]: str(ep.get("topic", "")) for ep in s.data["episodes"]}
        self.reserved_ids = {str(e) for e in [*states, *self.topics]}
        self.reserved = {e.casefold() for e in self.reserved_ids}
        self.suggested_prefix = suggest_prefix(list(self.topics), s.name)
        try:
            source_rows = list_sources(
                project, self.key,
                SourceStore(project.output_dir / "dashboard-sources.sqlite", create=False),
            )
        except SourceError as exc:
            if exc.code == "SOURCE_MAPPING_REQUIRED":
                source_rows = []
                self.source_readiness = "not_configured"
            else:
                raise
        else:
            self.source_readiness = (
                "ready" if any(row["indexed"] for row in source_rows)
                else "processing" if any(row["status"] == "processing" for row in source_rows)
                else "failed" if any(row["status"] == "failed" for row in source_rows)
                else "missing"
            )
        saved = json.loads(self.order.read_bytes()) if self.order.exists() else []
        self.ids = list(dict.fromkeys([e for e in saved if e in self.topics] + list(self.topics)))
        self.ready: list[str] = []
        self.rows = {}
        self.statuses = {}
        self.job_ids = {}
        self.reasons: dict[str, str | None] = {}
        for e in self.ids:
            ep = states.get(e)
            run = ""
            generation, generation_result = generation_latest.get(e, ({}, {}))
            generation_active = generation.get("status") in {"queued", "running"} and (
                generation_result.get("status") in {"queued", "running"}
            )
            generation_failed = generation_result.get("status") == "failed"
            provenance = validated_render_provenance(ep.data.get("render_provenance")) if ep else None
            preview_only = bool(provenance and provenance["preview_only"])
            provenance_error = bool(
                ep and not ep.imported and ep.state in {"qa_passed", "approved"} and provenance is None
            )
            lesson_exists = s.lesson_path(e).is_file()
            template_exists = (s.subject_dir / "templates" / f"{e}.json").is_file()
            lesson_available = lesson_exists or template_exists
            draft = False
            lesson_error = False
            if lesson_exists:
                try:
                    lesson_data = json.loads(s.lesson_path(e).read_text(encoding="utf-8"))
                    meta = lesson_data.get("meta", {})
                    draft = isinstance(meta, dict) and meta.get("status") == "draft"
                except (OSError, ValueError, TypeError, AttributeError):
                    lesson_error = True
            # A parked batch job (needs_input) is waiting for a person, not running.
            workflow_status, workflow_run = active.get(e, ("", ""))
            parked = workflow_status == "needs_input"
            workflow_code = reasons.get(e) if e in latest_runs else None
            blockers: list[tuple[str, str]] = []
            if template_exists and not lesson_exists and IDENT.fullmatch(e):
                try:
                    blockers = template_blockers(s, e, self.topics[e])
                except (OSError, ValueError, TypeError, KeyError):
                    blockers = [("TEMPLATE_INVALID", explain_code("TEMPLATE_INVALID", e) or "")]
            reason: str | None = None
            if draft:
                reason = explain_code("DRAFT", e)
            elif generation_failed and not lesson_exists:
                reason = generation_result.get("message") or explain_code(generation_result.get("error_code"), e)
            elif latest_jobs.get(e) in ("failed", "needs_input") and workflow_code:
                reason = workflow_reason(workflow_code, e, s)
            elif blockers:
                reason = " ".join(message for _, message in blockers)
            if not IDENT.fullmatch(e):
                label = "Check ID"
            elif draft and (parked or e not in active) and not generation_active:
                label, run = "Needs content", workflow_run
            elif e in active:
                label, run = active[e]
            elif generation_active:
                label = "In progress"
            elif ep and (ep.at_least("qa_passed") or ep.data.get("upload") or ep.imported):
                label = ep.state
            elif lesson_error:
                label = "Check lesson"
            elif blockers and not lesson_exists:
                label = "Needs input"
            elif lesson_available:
                label = "Available"
                self.ready.append(e)
            else:
                label = "Needs input"
            self.rows[e] = (label, run)
            self.statuses[e] = derive_status(
                ep.state if ep else None,
                has_lesson=lesson_exists,
                source_readiness=self.source_readiness,
                source_required=bool(s.data.get("sources")) and not template_exists,
                active_job="generation" if generation_active else "workflow" if e in active and not parked else None,
                open_review=bool(ep and ep.open_review_items()),
                draft=draft,
                plan_ready=generation_result.get("status") == "plan_ready",
                preview_only=preview_only,
                error=(
                    lesson_error or latest_jobs.get(e) == "failed" or provenance_error
                    or (generation_failed and not lesson_exists)
                    or (parked and not draft and workflow_code not in (None, "DRAFT", "MISSING_LESSON"))
                ),
                blocked=bool(blockers) and not lesson_exists,
            )
            self.job_ids[e] = generation.get("id")
            self.reasons[e] = reason
        self.rev = hashlib.sha256(
            self.source + json.dumps([self.rows, self.statuses, self.reasons]).encode()
        ).hexdigest()

    def change(self, fields: dict[str, str]) -> str:
        if fields.get("rev") != self.rev or self.series.path.read_bytes() != self.source:
            raise ValueError("Queue changed. Refresh and try again.")
        action = fields.get("action")
        e = fields.get("episode", "").strip()
        if action == "start":
            limit = int(fields.get("limit", "0"))
            # "silent" is a preview only and can never be approved. "edge" renders a real voice that a
            # person can later sign off and approve in the terminal. Neither choice uploads anything.
            voice = fields.get("voice", "silent")
            if voice not in ("silent", "edge"):
                raise ValueError("Choose the silent preview or the real voice.")
            if not 1 <= limit <= 100 or not self.ready:
                raise ValueError("Choose 1 to 100 available lessons.")
            return WorkflowStore(self.db).start(self.path, self.ready[:limit], config={"tts": voice})
        if action in ("up", "down") and e in self.ids:
            i = self.ids.index(e)
            j = i + (1 if action == "down" else -1)
            if 0 <= j < len(self.ids):
                self.ids[i], self.ids[j] = self.ids[j], self.ids[i]
                atomic_write_json(self.order, self.ids)
        elif action == "add":
            topic = fields.get("topic", "").strip()
            if (not IDENT.fullmatch(e) or e.casefold() in self.reserved or not 0 < len(topic) <= 200
                    or not topic.isprintable()):
                raise ValueError("Use a unique episode ID and a short topic.")
            record = {"id": e, "topic": topic, "lesson": f"content/lessons/{self.series.name}/{e}.json"}
            self._append_records([record])
        elif action == "add_many":
            topics = [topic.strip() for topic in fields.get("topics", "").splitlines() if topic.strip()]
            mode = fields.get("mode", "bulk")
            prefix = fields.get("prefix", self.suggested_prefix).strip()
            if not topics or (mode == "single" and len(topics) != 1) or mode not in {"single", "bulk"}:
                raise ValueError("Single mode needs one topic; bulk mode needs at least one topic.")
            if len(topics) > 32 or any(len(topic) > 200 or not topic.isprintable() for topic in topics):
                raise ValueError("Add at most 32 topics, each no longer than 200 printable characters.")
            mint_episode_ids(prefix, len(topics), set(self.reserved))
            try:
                ids = json.loads(fields.get("ids", ""))
            except json.JSONDecodeError as exc:
                raise ValueError("Episode ID preview is invalid. Refresh and try again.") from exc
            if (
                not isinstance(ids, list) or len(ids) != len(topics)
                or any(not isinstance(episode_id, str) or not IDENT.fullmatch(episode_id) for episode_id in ids)
            ):
                raise ValueError("Episode ID preview does not match the topic list.")
            if len({episode_id.casefold() for episode_id in ids}) != len(ids) or any(
                episode_id.casefold() in self.reserved for episode_id in ids
            ):
                raise ValueError("Episode IDs must be unique and unused.")
            if any(not episode_id.casefold().startswith(prefix.casefold()) for episode_id in ids):
                raise ValueError("Episode IDs must match the selected prefix.")
            records = [
                {"id": episode_id, "topic": topic,
                 "lesson": f"content/lessons/{self.series.name}/{episode_id}.json"}
                for episode_id, topic in zip(ids, topics, strict=True)
            ]
            self._append_records(records)
        else:
            raise ValueError("Invalid queue action.")
        return ""

    def _append_records(self, records: list[dict[str, str]]) -> None:
        # Insert only new items. Preserve comments, quoting and unrelated YAML.
        text = self.source.decode("utf-8")
        root = yaml.compose(text)
        assert isinstance(root, yaml.MappingNode)
        node = next(v for k, v in root.value if k.value == "episodes")
        items = [json.dumps(record, ensure_ascii=False) for record in records]
        if node.flow_style:
            pos = node.end_mark.index - 1
            insert = (", " if self.ids else "") + ", ".join(items)
        else:
            pos = node.end_mark.index - node.end_mark.column
            if node.end_mark.index == len(text):
                pos = len(text)
            nl = "\r\n" if "\r\n" in text else "\n"
            insert = "".join(
                ("" if text[:pos].endswith(nl) or text[:pos].endswith("\n") else nl)
                + " " * node.start_mark.column + "- " + item + nl
                for item in items
            )
        updated = text[:pos] + insert + text[pos:]
        expected = {**self.series.data, "episodes": [*self.series.data["episodes"], *records]}
        if yaml.safe_load(updated) != expected:
            raise ValueError("Unsupported YAML layout. Add the lesson manually.")
        atomic_write_bytes(self.series.path, updated.encode())

    def snapshot(self) -> dict:
        rows = []
        for i, e in enumerate(self.ids):
            label, run = self.rows[e]
            rows.append({
                "position": i + 1,
                "episode": e,
                "topic": self.topics[e],
                "status": label,
                **self.statuses[e],
                "job_id": self.job_ids[e],
                "reason": self.reasons[e],
                "run_id": run or None,
                "can_move_up": i > 0,
                "can_move_down": i + 1 < len(self.ids),
            })
        recent = list(dict.fromkeys(run for _, _, run in reversed(self.runs)))[:5]
        return {
            "series": self.key,
            "series_options": self.keys,
            "revision": self.rev,
            "suggested_prefix": self.suggested_prefix,
            "suggested_ids": mint_episode_ids(self.suggested_prefix, 32, set(self.reserved)),
            "reserved_ids": sorted(self.reserved_ids, key=str.casefold),
            "source_readiness": self.source_readiness,
            "available_count": len(self.ready),
            "total_count": len(self.ids),
            "rows": rows,
            "recent_runs": recent,
        }
