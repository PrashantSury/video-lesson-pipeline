"""Move draft aside, then continue a parked batch, when the lesson can be built from the textbook."""

import contextlib
import json
import sqlite3

from test_series_setup import sources  # noqa: F401 - fixture
from test_textbook_lesson import book_series  # noqa: F401 - fixture
from vlp.dashboard.planner import Plan, PlanError
from vlp.orchestrator.checkpoints import WorkflowStore
from vlp.pipeline import Pipeline


def row_for(series, episode):
    return next(r for r in Plan(series.project, series.name).snapshot()["rows"] if r["episode"] == episode)


def park(db, run, code):
    with contextlib.closing(sqlite3.connect(db.path)) as conn, conn:
        conn.execute("UPDATE jobs SET status='needs_input', stage='script', error_code=? WHERE run_id=?", (code, run))


def act(series, **fields):
    plan = Plan(series.project, series.name)
    run = plan.change({"rev": plan.rev, **fields})
    return run, plan


def test_empty_draft_parked_in_a_batch_can_be_moved_aside_and_continued_from_the_textbook(project, book_series):  # noqa: F811
    series = book_series
    episode = series.data["episodes"][0]["id"]
    Pipeline(series).script(episode, provider="manual", offline=True)
    draft = series.lesson_path(episode)
    original = draft.read_bytes()
    assert json.loads(original)["meta"]["status"] == "draft"
    db = WorkflowStore(project.output_dir / "autopilot.db")
    run = db.start(series.path.relative_to(project.root).as_posix(), [episode], config={"tts": "silent"})
    park(db, run, "DRAFT")

    row = row_for(series, episode)
    assert row["can_move_draft"] is True and row["continue_run"] is None
    assert "Press Move draft aside" in row["reason"] and "textbook" in row["reason"]
    assert "still a draft. Press Finish lesson" not in row["reason"]

    _, plan = act(series, action="move_draft", episode=episode)
    assert not draft.exists()
    assert (series.out_dir / plan.result["moved"]).read_bytes() == original
    assert "built from the textbook" in plan.result["message"]
    assert "Press Continue" in plan.result["message"]

    row = row_for(series, episode)
    assert row["display_status"] == "Ready to continue"
    assert row["continue_run"] == run
    assert "still a draft" not in row["reason"] and "Press Continue" in row["reason"]

    resumed, plan = act(series, action="continue", run=run)
    assert resumed == run
    assert plan.redo in (None, [episode])
    assert not plan.skipped


def test_continue_still_waits_while_the_empty_draft_is_there(project, book_series):  # noqa: F811
    series = book_series
    episode = series.data["episodes"][0]["id"]
    Pipeline(series).script(episode, provider="manual", offline=True)
    db = WorkflowStore(project.output_dir / "autopilot.db")
    run = db.start(series.path.relative_to(project.root).as_posix(), [episode], config={"tts": "silent"})
    park(db, run, "DRAFT")
    try:
        act(series, action="continue", run=run)
    except PlanError as exc:
        assert "Nothing can continue yet" in str(exc)
    else:
        raise AssertionError("continue should wait while the draft is still there")
    assert series.lesson_path(episode).is_file()


def test_short_video_reason_is_plain_and_does_not_ask_to_pad(project):
    from vlp.dashboard.reasons import qa_problems

    problems = qa_problems({"duration_180_420s": {"pass": False, "value": 91.7}})
    assert problems == [
        "Too short: the video is 91.7 seconds long, under the 180–420 second (3 min–7 min) range set for this "
        "series. Nothing was added to pad it. You can still watch it; to allow shorter videos, the series' "
        "minimum length would have to be lowered."
    ]
