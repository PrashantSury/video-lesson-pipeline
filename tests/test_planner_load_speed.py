"""Planner loading reuses unchanged YAML and PDF reads instead of repeating them for every sub-topic."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import yaml

from vlp.config import Project
from vlp.dashboard import series_setup
from vlp.dashboard.planner import Plan
from vlp.sources import boards, source_pages
from vlp.yaml_cache import load_yaml_cached

REPO = Path(__file__).resolve().parents[1]
SERIES = "class4-scholarship-marathi"


def _project(tmp_path: Path) -> Project:
    (tmp_path / "config").mkdir()
    (tmp_path / "content" / "series").mkdir(parents=True)
    shutil.copytree(REPO / "sources", tmp_path / "sources")
    for name in (SERIES, "msce-scholarship-class-4-paper-1-maths"):
        src = REPO / "content" / "series" / f"{name}.yaml"
        if src.is_file():
            shutil.copy(src, tmp_path / "content" / "series" / src.name)
    return Project(tmp_path)


def _load(project: Project, key: str) -> dict:
    series_setup.discover_series_from_sources(project)
    return Plan(project, key).snapshot()


def test_yaml_cache_returns_fresh_copies_and_sees_file_changes(tmp_path: Path) -> None:
    path = tmp_path / "a.yaml"
    path.write_text("items: [1, 2]\n", encoding="utf-8")
    first = load_yaml_cached(path)
    first["items"].append(3)
    assert load_yaml_cached(path) == {"items": [1, 2]}
    path.write_text("items: [9]\n", encoding="utf-8")
    assert load_yaml_cached(path) == {"items": [9]}


def test_planner_repeat_load_does_not_reparse_or_rehash(tmp_path: Path, monkeypatch) -> None:
    project = _project(tmp_path)
    monkeypatch.setenv("VLP_SOURCE_PAGE_CACHE", str(tmp_path / "page-cache"))
    first = _load(project, SERIES)

    parses = {"n": 0}
    real_load = yaml.safe_load

    def counting_load(*args, **kwargs):
        parses["n"] += 1
        return real_load(*args, **kwargs)

    monkeypatch.setattr(yaml, "safe_load", counting_load)
    hashes = {"n": 0}
    real_sha = hashlib.sha256

    def counting_sha(*args, **kwargs):
        data = args[0] if args else kwargs.get("data", b"")
        if len(data) > 100_000:  # whole-PDF reads only; short revision hashes are not counted
            hashes["n"] += 1
        return real_sha(*args, **kwargs)

    monkeypatch.setattr(source_pages.hashlib, "sha256", counting_sha)
    second = _load(project, SERIES)
    maths = _load(project, "msce-scholarship-class-4-paper-1-maths")

    assert hashes["n"] == 0, "unchanged PDFs were hashed again"
    # Series files and a few uncached reads remain; the hundreds of repeated exam/profile reads must not.
    assert parses["n"] < 20, f"YAML parsed {parses['n']} times on a repeat Planner load"

    def lessons(snap: dict) -> dict:
        return {row["episode"]: row.get("syllabus_lesson") for row in snap["rows"]}

    assert lessons(first) == lessons(second)
    assert first["grouped_videos"] == second["grouped_videos"]
    statuses = [v for v in lessons(second).values() if isinstance(v, dict)]
    assert statuses, "syllabus sub-topic status missing"
    assert any("MISSING" in str(v) for v in statuses)
    assert maths["series"] == "msce-scholarship-class-4-paper-1-maths"
    assert SERIES in maths["series_options"]


def test_boards_yaml_read_still_reports_invalid_yaml(tmp_path: Path) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text("a: [unclosed\n", encoding="utf-8")
    try:
        boards._load_yaml(bad)
    except boards.BoardError:
        pass
    else:
        raise AssertionError("invalid YAML must raise BoardError")
