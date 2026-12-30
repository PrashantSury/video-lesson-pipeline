"""Offline Dashboard scale checks. Run pytest -s to see cold and median warm timings."""

from __future__ import annotations

from statistics import median
from time import perf_counter
from unittest.mock import patch

import pytest
import yaml

from vlp.config import Project
from vlp.dashboard import studio
from vlp.dashboard.cache import get_cached, invalidate_cache
from vlp.dashboard.planner import Plan, PlannerPage
from vlp.dashboard.prep_workspace import list_prep_catalog
from vlp.dashboard.snapshot import board_snapshot, episode_index
from vlp.manifest import StateStore


def _inventory(root, size, files):
    project = Project(root)
    (root / "config").mkdir()
    folder = root / "content/series"
    folder.mkdir(parents=True)
    episodes = [
        {"id": f"e{i}", "topic": f"Topic {i}", "lesson": f"content/lessons/bench/e{i}.json"}
        for i in range(size)
    ]
    data = {
        "name": "bench", "language": "en", "episodes": episodes,
        "sources": {"exam": "demo", "class": "class-5", "paper": "paper-1", "subject": "reasoning"},
    }
    (folder / "bench.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    series = project.series("bench")
    notes = series.subject_dir / "notes"
    notes.mkdir(parents=True)
    for i in range(files):
        (notes / f"note{i}.txt").write_text("synthetic", encoding="utf-8")
    with StateStore(series.out_dir).open() as store:
        for episode in episodes:
            store.episode(episode["id"])
    return project


def _measure(name, load):
    samples = []
    for _ in range(4):
        start = perf_counter()
        result = load()
        samples.append((perf_counter() - start) * 1000)
    print(f"{name} cold {samples[0]:.1f} ms, warm median {median(samples[1:]):.1f} ms")
    return result


@pytest.mark.parametrize(("size", "files"), [(10, 10), (100, 100), (100, 1000), (500, 1000), (1000, 1000)])
def test_dashboard_growth(tmp_path, size, files):
    """Assert work counts and completeness, independent of filesystem and CPU speed."""
    project = _inventory(tmp_path, size, files)
    print(f"\n{size} episodes, {files} files")
    invalidate_cache()
    preview = _measure("preview", lambda: episode_index(project, recorded=False))
    assert len(preview["episodes"]) == size
    board = _measure("board", lambda: get_cached(
        f"board:{project.root}", lambda: board_snapshot(project), root=project.root))
    assert len(board["episodes"]) == size
    with patch("vlp.dashboard.planner.textbook_lesson.source_text_path") as text_path:
        planner = _measure("planner", lambda: get_cached(
            f"planner:{project.root}", lambda: Plan(project, "bench").snapshot(PlannerPage.parse({})),
            root=project.root))
        text_path.assert_not_called()
    assert planner["total_count"] == size

    with (
        patch.object(project, "series", wraps=project.series) as load_series,
        patch.object(StateStore, "open", autospec=True, side_effect=StateStore.open) as open_store,
        patch.object(studio, "qa_details") as qa,
    ):
        catalog = _measure("studio", lambda: studio.list_studio_series(project, discover=False))
        assert len(catalog["series"][0]["topics"]) == size
        load_series.assert_called_once_with("bench")
        open_store.assert_called_once()
        qa.assert_not_called()
    invalidate_cache()


def test_warm_prep_catalog_preserves_series_and_video_state(tmp_path):
    project = _inventory(tmp_path, 10, 10)
    configs = tmp_path / "content/series"
    peer = yaml.safe_load((configs / "bench.yaml").read_text(encoding="utf-8"))
    peer["name"] = "other"
    peer["episodes"] = [{"id": "e0", "topic": "Other", "lesson": "content/lessons/other/custom.json"}]
    (configs / "other.yaml").write_text(yaml.safe_dump(peer), encoding="utf-8")
    other = project.series("other")
    lesson = other.lesson_path("e0")
    lesson.parent.mkdir(parents=True, exist_ok=True)
    lesson.write_text("{}", encoding="utf-8")
    video = other.episode_dir("e0") / "final.mp4"
    video.parent.mkdir(parents=True, exist_ok=True)
    video.write_bytes(b"synthetic")
    with StateStore(other.out_dir).open() as store:
        store.episode("e0").import_rendered("a" * 64, "b" * 64, "fixture")
    state_before = (other.out_dir / "state.json").read_bytes()
    invalidate_cache()
    list_prep_catalog(project)
    with (
        patch.object(project, "series", wraps=project.series) as load_series,
        patch.object(StateStore, "open", side_effect=AssertionError("unexpected second manifest read")),
        patch.object(studio, "qa_details", side_effect=AssertionError("unexpected QA read")),
    ):
        catalog = studio.list_studio_series(project, discover=False)
    assert load_series.call_count == 2
    first = {s["series"]: s["topics"][0] for s in catalog["series"]}
    assert first["bench"]["status"] == "not_started"
    assert first["other"]["state"] == "rendered"
    assert first["other"]["qa_pending"] and not first["other"]["qa_passed"]
    assert (other.out_dir / "state.json").read_bytes() == state_before
    assert lesson.read_text(encoding="utf-8") == "{}"
    invalidate_cache()
