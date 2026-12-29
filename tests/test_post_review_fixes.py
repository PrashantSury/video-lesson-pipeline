"""Post-review regression tests for the Sprint 13-18 review fixes (23 Dec 2026)."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import pytest

from test_sprint17_integration import _legacy_lesson
from vlp.dashboard import themes
from vlp.dashboard.slide_editor import compute_lesson_revision
from vlp.dashboard.sprint17_workflow import save_slide_edit_workflow
from vlp.lessons.objective_ledger import LedgerError, ObjectiveEntry, ObjectiveLedger


@pytest.mark.parametrize("mode,status", [
    ("not_applicable", "PASS"),
    ("not_applicable", "NOT_TESTED"),
    ("blocked", "PASS"),
    ("blocked", "FAIL"),
])
@pytest.mark.parametrize("as_mapping", [False, True])
def test_add_rejects_status_conflicting_with_source_mode(mode, status, as_mapping):
    ledger = ObjectiveLedger("demo")
    entry = {"objective_id": "x", "source_mode": mode, "coverage_status": status}
    with pytest.raises(LedgerError):
        ledger.add(entry if as_mapping else ObjectiveEntry(**entry))
    assert ledger.entries == []


@pytest.mark.parametrize("mode", ["not_applicable", "blocked"])
def test_loading_ledger_with_conflicting_status_is_rejected(mode, tmp_path: Path):
    path = tmp_path / "ledger.json"
    path.write_text(json.dumps({"exam_id": "demo", "entries": [
        {"objective_id": "x", "source_mode": mode, "coverage_status": "PASS"}]}), encoding="utf-8")
    with pytest.raises(LedgerError):
        ObjectiveLedger.load(path)
    with pytest.raises(LedgerError):
        ObjectiveLedger.from_dict({"exam_id": "demo", "entries": [
            {"objective_id": "x", "source_mode": mode, "coverage_status": "PASS"}]})


def test_consistent_source_mode_entries_still_accepted():
    ledger = ObjectiveLedger("demo")
    ledger.add(ObjectiveEntry("a", source_mode="not_applicable", coverage_status="NOT_APPLICABLE"))
    ledger.add(ObjectiveEntry("b", source_mode="blocked", coverage_status="BLOCKED"))
    assert ledger.summary()["denominator"] == 0


def test_theme_change_does_not_overwrite_concurrent_slide_edit(project, monkeypatch):
    series = project.series("example")
    lesson_path = series.lesson_path("ex01")
    lesson = _legacy_lesson()
    lesson_path.write_text(json.dumps(lesson, ensure_ascii=False), encoding="utf-8")

    loaded = threading.Event()
    release = threading.Event()
    real_write = themes.atomic_write_json

    def slow_write(path, data):
        # Pause the theme change after it has read the lesson but before it writes.
        loaded.set()
        release.wait(10)
        return real_write(path, data)

    monkeypatch.setattr(themes, "atomic_write_json", slow_write)
    errors: list[BaseException] = []

    def change_theme():
        try:
            themes.set_lesson_theme(project, "example", "ex01", "masterji")
        except BaseException as exc:
            errors.append(exc)

    def edit_slide():
        try:
            save_slide_edit_workflow(lesson_path, "s1", {"title": "Edited title"}, compute_lesson_revision(lesson))
        except BaseException as exc:
            errors.append(exc)

    t_theme = threading.Thread(target=change_theme)
    t_theme.start()
    assert loaded.wait(10)
    t_edit = threading.Thread(target=edit_slide)
    t_edit.start()
    time.sleep(0.5)  # give the edit a chance to slip in if it is not serialized
    release.set()
    t_theme.join(10)
    t_edit.join(10)
    assert errors == []
    saved = json.loads(lesson_path.read_text(encoding="utf-8"))
    assert saved["theme"] == "masterji"
    assert saved["slides"][0]["title"] == "Edited title"
