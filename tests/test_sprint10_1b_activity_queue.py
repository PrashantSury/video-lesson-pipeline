"""Sprint 10.1B: Activity and upload queue — unknown remote outcomes, retry safety, and queue metadata."""

from __future__ import annotations

from test_dashboard_publish import prepare
from vlp.dashboard.artifacts import upload_rows
from vlp.dashboard.publish import (
    PublishStore,
    binding,
    eligibility,
    public_job,
    retry_episodes,
)
from vlp.dashboard.publish_worker import process
from vlp.manifest import StateStore

pytest_plugins = ["test_dashboard_publish"]


def _create_job(project, episodes: list[str], privacy: str = "unlisted") -> tuple[PublishStore, dict]:
    report = eligibility(project, "example", episodes, privacy)
    assert [item["episode"] for item in report["eligible"]] == episodes
    store = PublishStore(project.output_dir / "dashboard-publish.sqlite")
    job = store.create(binding(report))
    return store, job


def test_lost_response_after_checkpoint_records_unknown_outcome_and_blocks_blind_retry(project, monkeypatch):
    """Acceptance: simulate lost response after session checkpoint; retry must not publish twice."""
    prepare(project, {"ex01": "approved"})
    store, job = _create_job(project, ["ex01"])

    def _lost_response(self, episodes, **kwargs):
        with StateStore(self.series.out_dir).open() as states:
            states.episode("ex01").data["upload"] = {
                "privacy": "unlisted",
                "session_uri": "https://www.googleapis.com/upload/youtube/v3/videos?upload_id=abc123",
            }
        raise OSError("connection reset while reading upload response")

    monkeypatch.setattr("vlp.dashboard.publish_worker.Pipeline.upload", _lost_response)
    process(project, job["id"], client=object())

    after = store.get(job["id"])
    assert after is not None
    assert after["status"] == "failed"
    assert after["results"][0]["status"] == "unknown_outcome"
    assert after["results"][0]["error_code"] == "OUTCOME_UNKNOWN"
    assert retry_episodes(after) == []
    pub = public_job(after)
    assert pub["retry_possible"] is False
    assert "do not retry blindly" in pub["results"][0]["message"].lower()

    # Fresh eligibility check refuses blind duplicate insert while checkpoint exists.
    recheck = eligibility(project, "example", ["ex01"], "unlisted")
    assert recheck["eligible"] == []
    assert any("did not finish" in r for r in recheck["ineligible"][0]["reasons"])


def test_batch_retry_skips_unknown_outcome_and_retries_only_clean_failure(project, monkeypatch):
    prepare(project, {"ex01": "approved", "ex02": "approved"})
    store, job = _create_job(project, ["ex01", "ex02"])

    def _mixed_outcome(self, episodes, **kwargs):
        ep = episodes[0]
        if ep == "ex01":
            with StateStore(self.series.out_dir).open() as states:
                states.episode("ex01").data["upload"] = {
                    "privacy": "unlisted",
                    "session_uri": "https://www.googleapis.com/upload/youtube/v3/videos?upload_id=uncertain1",
                }
            return False  # ambiguous return without confirmed video_id or uploaded state
        raise OSError("failed before opening upload session")

    monkeypatch.setattr("vlp.dashboard.publish_worker.Pipeline.upload", _mixed_outcome)
    process(project, job["id"], client=object())

    after = store.get(job["id"])
    assert after is not None
    by_ep = {r["episode"]: r for r in after["results"]}
    assert by_ep["ex01"]["status"] == "unknown_outcome"
    assert by_ep["ex01"]["error_code"] == "OUTCOME_UNKNOWN"
    assert by_ep["ex02"]["status"] == "failed"
    assert by_ep["ex02"]["error_code"] == "UPLOAD_FAILED"
    assert retry_episodes(after) == ["ex02"]


def test_upload_rows_expose_checkpoint_uncertainty_and_eligibility(project):
    prepare(project, {"ex01": "approved", "ex02": "approved", "ex03": "uploaded"})
    with StateStore(project.series("example").out_dir).open() as states:
        states.episode("ex02").data["upload"] = {
            "privacy": "unlisted",
            "session_uri": "https://www.googleapis.com/upload/youtube/v3/videos?upload_id=xyz",
        }
    rows, skipped = upload_rows(project)
    assert skipped == 0
    by_id = {r["id"]: r for r in rows}

    assert by_id["ex01"]["eligible"] is True
    assert by_id["ex01"]["has_checkpoint"] is False
    assert by_id["ex01"]["outcome_uncertain"] is False

    assert by_id["ex02"]["status"] == "partial"
    assert by_id["ex02"]["eligible"] is False
    assert by_id["ex02"]["has_checkpoint"] is True
    assert by_id["ex02"]["outcome_uncertain"] is True

    assert by_id["ex03"]["status"] == "uploaded"
    assert by_id["ex03"]["eligible"] is False
    assert by_id["ex03"]["outcome_uncertain"] is False
