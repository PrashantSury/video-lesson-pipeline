"""Tests for Batch C: Dashboard upgrade modes, revision backup preservation, and style controls."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from vlp.config import Project
from vlp.dashboard.prep_workspace import (
    UPGRADE_MODES,
    PrepWorkspaceError,
    backup_existing_revision,
    list_episode_revisions,
    plan_episode_upgrade,
)
from vlp.manifest import StateStore


def _make_project(tmp_path: Path) -> Project:
    (tmp_path / "config").mkdir(parents=True, exist_ok=True)
    (tmp_path / "content" / "series").mkdir(parents=True, exist_ok=True)
    (tmp_path / "output").mkdir(parents=True, exist_ok=True)
    (tmp_path / "config" / "style.yaml").write_text(
        yaml.safe_dump({"theme": "chai_hybrid", "fps": 30, "width": 1280, "height": 720}),
        encoding="utf-8",
    )
    (tmp_path / "config" / "channel.yaml").write_text(
        yaml.safe_dump({"name": "Test Channel", "language": "mr"}),
        encoding="utf-8",
    )
    subject_dir = tmp_path / "sources" / "msce-scholarship" / "class-4" / "paper-1" / "marathi"
    (subject_dir / "syllabus").mkdir(parents=True, exist_ok=True)
    series_cfg = {
        "name": "class4-marathi",
        "language": "mr",
        "sources": {"exam": "msce-scholarship", "class": "class-4", "paper": "paper-1", "subject": "marathi"},
        "episodes": [{"id": "st-2-2", "syllabus_subtopic_id": "2.2", "topic": "विरुद्धार्थी शब्द"}],
    }
    (tmp_path / "content" / "series" / "class4-marathi.yaml").write_text(
        yaml.safe_dump(series_cfg, allow_unicode=True),
        encoding="utf-8",
    )
    return Project.find(tmp_path)


def test_upgrade_modes_and_invalid_inputs(tmp_path: Path) -> None:
    project = _make_project(tmp_path)
    assert set(UPGRADE_MODES) == {"rebuild_rerender", "render_only", "selective_scene", "qa_only"}

    with pytest.raises(PrepWorkspaceError, match="Unknown upgrade mode"):
        plan_episode_upgrade(project, "class4-marathi", "st-2-2", "magic_mode")

    with pytest.raises(PrepWorkspaceError, match="Unknown teaching style"):
        plan_episode_upgrade(project, "class4-marathi", "st-2-2", "render_only", teaching_style="not_a_style")

    qa_plan = plan_episode_upgrade(project, "class4-marathi", "st-2-2", "qa_only")
    assert qa_plan["eligible"] is False
    assert qa_plan["approve_enabled"] is False
    assert qa_plan["signoff_enabled"] is False

    sel_plan = plan_episode_upgrade(project, "class4-marathi", "st-2-2", "selective_scene")
    assert sel_plan["eligible"] is False
    assert any("chunk ID" in r for r in sel_plan["block_reasons"])


def test_revision_backup_preserves_original_artifacts(tmp_path: Path) -> None:
    project = _make_project(tmp_path)
    series = project.series("class4-marathi")
    ep_dir = series.episode_dir("st-2-2")
    ep_dir.mkdir(parents=True, exist_ok=True)
    orig_mp4 = ep_dir / "final.mp4"
    orig_qa = ep_dir / "qa.json"
    orig_mp4.write_bytes(b"ORIGINAL-VIDEO-BYTES")
    orig_qa.write_text('{"_pass": true}', encoding="utf-8")

    res = backup_existing_revision(project, "class4-marathi", "st-2-2", reason="benchmark-base")
    assert res["backed_up"] is True
    assert "final.mp4" in res["files"]
    assert "qa.json" in res["files"]
    assert orig_mp4.read_bytes() == b"ORIGINAL-VIDEO-BYTES"

    revs = list_episode_revisions(series, "st-2-2")
    assert len(revs) == 1
    assert revs[0]["has_video"] is True
    assert revs[0]["video_bytes"] == len(b"ORIGINAL-VIDEO-BYTES")

    # Protected approved state reports approval invalidation on render_only plan
    with StateStore(series.out_dir).open() as store:
        store.episode("st-2-2")._set("approved", "test")
        store.save()
    plan = plan_episode_upgrade(project, "class4-marathi", "st-2-2", "render_only", teaching_style="quiz")
    assert plan["teaching_style"] == "quiz"
    assert plan["invalidates_approval"] is True
    assert plan["preserves_original_revision"] is True
    assert plan["eligible"] is False
    assert any("approved" in r for r in plan["block_reasons"])
