"""Permanent regression tests for prepared.json <-> lesson.json state sync in Lesson Studio."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from vlp.config import Project
from vlp.dashboard.prep_workspace import (
    lesson_is_complete as _lesson_is_complete,
)
from vlp.dashboard.prep_workspace import (
    prepared_digest as _prepared_digest,
)
from vlp.dashboard.prep_workspace import (
    stamp_prepared_digest as _stamp_prepared_digest,
)


def _write_project(tmp_path: Path, *, lesson: dict[str, Any] | None) -> Project:
    (tmp_path / "config").mkdir(parents=True)
    (tmp_path / "config" / "style.yaml").write_text("theme: light_whiteboard\n", encoding="utf-8")
    (tmp_path / "content" / "series").mkdir(parents=True)
    (tmp_path / "content" / "series" / "demo-iq.yaml").write_text(
        "name: demo-iq\nlanguage: mr\naudience: Class 4\nepisodes:\n  - id: st-1-1\n    topic: Demo\n",
        encoding="utf-8",
    )
    (tmp_path / "content" / "lessons" / "demo-iq").mkdir(parents=True)
    if lesson is not None:
        (tmp_path / "content" / "lessons" / "demo-iq" / "st-1-1.json").write_text(
            json.dumps(lesson, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    return Project(tmp_path)


def _complete_lesson() -> dict[str, Any]:
    return {
        "id": "st-1-1",
        "title": "Demo",
        "language": "mr",
        "meta": {"render_blocked": False},
        "slides": [
            {"id": "s01", "kind": "text", "stage": "concept", "body": ["Rule"]},
            {"id": "s02", "kind": "text", "stage": "examples", "body": ["Ex"]},
            {"id": "s03", "kind": "text", "stage": "common_mistake", "body": ["Trap"]},
            {
                "id": "s04",
                "kind": "mcq",
                "stage": "mcq",
                "q": "Q?",
                "options": ["A", "B", "C", "D"],
                "answer": 1,
                "answer_verification": {"status": "verified_official_key"},
            },
        ],
    }


def test_complete_lesson_is_protected_from_stale_incomplete_prepared_json(tmp_path: Path):
    project = _write_project(tmp_path, lesson=_complete_lesson())
    series = project.series("demo-iq")
    stale_prepared = {
        "blocking_fields": ["concept.points", "mcqs"],
        "template": {"concept": {"points": []}},
    }
    # Even with an older/incomplete prepared.json, clean lesson.json stays protected.
    assert _lesson_is_complete(series, "st-1-1", prepared=stale_prepared) is True


def test_blocked_or_unverified_lesson_triggers_rebuild(tmp_path: Path):
    blocked = _complete_lesson()
    blocked["meta"]["render_blocked"] = True
    project = _write_project(tmp_path, lesson=blocked)
    series = project.series("demo-iq")
    verified_prepared = {
        "blocking_fields": [],
        "template": {"mcqs": [{"answer": 1, "answer_verification": {"status": "human_verified"}}]},
    }
    assert _lesson_is_complete(series, "st-1-1", prepared=verified_prepared) is False

    # Also false when render_blocked is False but an MCQ is still unverified.
    unverified = _complete_lesson()
    unverified["slides"][3]["answer_verification"] = {"status": "unverified"}
    project2 = _write_project(tmp_path / "p2", lesson=unverified)
    assert _lesson_is_complete(project2.series("demo-iq"), "st-1-1", prepared=verified_prepared) is False


def test_missing_lesson_always_runs_full_pipeline(tmp_path: Path):
    project = _write_project(tmp_path, lesson=None)
    assert _lesson_is_complete(project.series("demo-iq"), "st-1-1") is False


def test_prepared_digest_detects_studio_edit_and_triggers_rebuild(tmp_path: Path):
    project = _write_project(tmp_path, lesson=_complete_lesson())
    series = project.series("demo-iq")
    prep_v1 = {
        "blocking_fields": [],
        "template": {"mcqs": [{"answer": 1, "answer_verification": {"status": "human_verified"}}]},
    }
    _stamp_prepared_digest(series, "st-1-1", prep_v1)
    assert _prepared_digest(prep_v1)
    assert _lesson_is_complete(series, "st-1-1", prepared=prep_v1) is True

    # User updates the verified answer in Studio -> digest changes -> auto-rebuild!
    prep_v2 = {
        "blocking_fields": [],
        "template": {"mcqs": [{"answer": 3, "answer_verification": {"status": "human_verified"}}]},
    }
    assert _lesson_is_complete(series, "st-1-1", prepared=prep_v2) is False


def test_unchanged_since_does_not_deadlock_on_g1b_blocked_only(tmp_path: Path):
    from vlp.dashboard.inputs import unchanged_since

    project = _write_project(tmp_path, lesson=_complete_lesson())
    series = project.series("demo-iq")
    ep_out = series.out_dir / "st-1-1"
    ep_out.mkdir(parents=True)
    stopped_ts = (series.lesson_path("st-1-1")).stat().st_mtime + 100.0

    # Only g1b_voice_sync BLOCKED (no ASR transcript yet) -> must NOT deadlock regeneration.
    (ep_out / "qa.json").write_text(
        json.dumps({
            "_pass": False,
            "g1a_numeric_consistency": {"pass": True},
            "g1b_voice_sync": {"pass": False, "value": "BLOCKED"},
        }),
        encoding="utf-8",
    )
    assert unchanged_since(series, "st-1-1", "QA_FAILED", stopped_ts) is False

    # Actual g1b FAIL (real audio defect) -> retry guard stays active.
    (ep_out / "qa.json").write_text(
        json.dumps({"_pass": False, "g1b_voice_sync": {"pass": False, "value": "FAIL"}}),
        encoding="utf-8",
    )
    assert unchanged_since(series, "st-1-1", "QA_FAILED", stopped_ts) is True
