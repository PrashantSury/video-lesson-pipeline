"""Sprint 10.8 acceptance tests: clipped Marathi, wrong key, interrupted bulk job, and clean release."""

from __future__ import annotations

from vlp.dashboard.publish import PublishStore, binding, eligibility, retry_episodes
from vlp.dashboard.publish_worker import process
from vlp.manifest import StateStore
from vlp.qa.educational_qa import evaluate_educational_qa

pytest_plugins = ["test_dashboard_publish"]


def test_clipped_marathi_wrong_key_and_interrupted_job_block_release(project, monkeypatch):
    """Acceptance: inject clipped Marathi, wrong key, unverified asset, and interrupted bulk job."""
    from test_dashboard_publish import prepare

    prepare(project, {"ex01": "approved", "ex02": "approved"})
    report = eligibility(project, "example", ["ex01", "ex02"], "unlisted")
    store = PublishStore(project.output_dir / "dashboard-publish.sqlite")
    job = store.create(binding(report))

    def _interrupt_after_session(self, episodes, **kwargs):
        ep = episodes[0]
        if ep == "ex01":
            with StateStore(self.series.out_dir).open() as states:
                states.episode("ex01").data["upload"] = {
                    "privacy": "unlisted",
                    "session_uri": "https://www.googleapis.com/upload/youtube/v3/videos?upload_id=s108",
                }
            raise OSError("network dropped mid-upload")
        raise OSError("failed before session opened")

    monkeypatch.setattr("vlp.dashboard.publish_worker.Pipeline.upload", _interrupt_after_session)
    process(project, job["id"], client=object())

    after = store.get(job["id"])
    assert after is not None
    # Recovery retries only clean failure ex02, never uncertain ex01.
    assert retry_episodes(after) == ["ex02"]

    qa_report = evaluate_educational_qa(
        qa_pass=True,
        layout={"overflow": ["slide-2: heading clipped"], "missing_glyphs": ["ऱ्य"]},
        answer_conflicts=["q1: lesson chose 3, official key is 2"],
        blocked_projected_assets=["draft_map.png"],
        stale_syllabus=True,
        disputed_or_missing_answers=["q2"],
        poem_issues=[{"slide_id": "s03-poem", "issues": ["ellipsis"]}],
        ocr_low_confidence_pages=[4],
        duration_exception="short_complete",
        interrupted_jobs=[job["id"]],
    )
    assert qa_report.release_allowed is False
    blocking_codes = {f.code for f in qa_report.blocking}
    assert blocking_codes == {
        "layout_overflow",
        "missing_glyphs",
        "answer_key_conflict",
        "unverified_or_blocked_asset",
        "stale_syllabus_evidence",
        "interrupted_job_recovery",
    }
    review_codes = {f.code for f in qa_report.review}
    assert review_codes == {"disputed_or_missing_answer", "poem_stanza_issue", "ocr_low_confidence"}
    assert qa_report.info[0].code == "duration_exception"


def test_clean_educational_qa_allows_human_review_handoff():
    report = evaluate_educational_qa(
        qa_pass=True,
        layout={"overflow": [], "missing_glyphs": []},
        answer_conflicts=[],
        disputed_or_missing_answers=[],
        poem_issues=[],
        blocked_projected_assets=[],
        stale_syllabus=False,
    )
    assert report.release_allowed is True
    assert report.to_dict()["blocking_count"] == 0
    assert report.to_dict()["review_count"] == 0
