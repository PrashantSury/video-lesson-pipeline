"""Child worker that uploads terminal-approved episodes for one dashboard publish job.

It holds the project lock for its whole life (mutually exclusive with the batch, source and generation
workers), re-derives eligibility and the confirmed hashes for every episode, then reuses Pipeline.upload with
its resumable, duplicate-protected uploader. Sign-in is never interactive here: missing or expired YouTube
credentials stop the job with AUTH_REQUIRED so the owner runs `vlp auth` in a terminal.
"""

from __future__ import annotations

import argparse
import logging
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any

from filelock import FileLock, Timeout

from vlp.config import ConfigError, Project
from vlp.dashboard.publish import (
    DASHBOARD_PRIVACY,
    PublishError,
    PublishStore,
    append_audit,
    eligibility,
    finish_status,
)
from vlp.delivery.upload import QuotaExceeded, UploadError
from vlp.lessons.lesson import LessonError
from vlp.manifest import StateError, StateStore
from vlp.pipeline import Pipeline

log = logging.getLogger("vlp.dashboard.publish")


def _client(project: Project) -> Any:
    from vlp.delivery.upload import build_client

    return build_client(project.channel(), interactive=False)


def _has_unknown_upload_outcome(pipe: Pipeline, ep: str) -> bool:
    """True when a resumable session started but no confirmed video_id was received back."""
    try:
        with StateStore(pipe.series.out_dir).open(read_only=True) as states:
            cp = states.episode(ep).data.get("upload")
            return isinstance(cp, dict) and bool(cp.get("session_uri")) and not bool(cp.get("video_id"))
    except (OSError, ValueError, sqlite3.Error):
        return False


def _record(project: Project, store: PublishStore, row: dict[str, Any], item: dict[str, Any], status: str,
            code: str | None = None, video_id: str | None = None) -> None:
    store.update(row["id"], episode=item["episode"], result_status=status, result_error=code, video_id=video_id)
    append_audit(project, "result", job=row["id"], series=row["series"], privacy=row["privacy"],
                 episodes=[{**item, "status": status, "error_code": code, "video_id": video_id}], outcome=status)


def process(project: Project, job_id: str, *, client: Any = None, media: Any = None) -> None:
    store = PublishStore(project.output_dir / "dashboard-publish.sqlite")
    row = store.get(job_id)
    if row is None:
        raise ValueError("unknown publish job")
    if row["status"] != "queued":
        return
    if row["privacy"] not in DASHBOARD_PRIVACY:
        # Defence in depth: a stored job that is not private or unlisted (for example public) never uploads.
        for item in row["episodes"]:
            store.update(job_id, episode=item["episode"], result_status="skipped", result_error="NOT_ELIGIBLE")
        store.update(job_id, status="failed", error_code="NOT_ELIGIBLE")
        return
    lock = FileLock(str(project.output_dir / "autopilot.db") + ".lock", timeout=0)
    try:
        with lock:
            store.update(job_id, status="running")
            try:
                pipe = Pipeline(project.series(row["series"]))
            except (ConfigError, OSError, ValueError, KeyError, TypeError):
                for item in row["episodes"]:
                    _record(project, store, row, item, "failed", "SERIES_CHANGED")
                store.update(job_id, status="failed", error_code="SERIES_CHANGED")
                return
            stop: str | None = None
            for item in row["episodes"]:
                ep = item["episode"]
                if stop is not None:
                    _record(project, store, row, item, "skipped", stop)
                    continue
                store.update(job_id, episode=ep, result_status="running")
                try:
                    report = eligibility(project, row["series"], [ep], row["privacy"], resume=row["resume"])
                except PublishError:
                    _record(project, store, row, item, "skipped", "NOT_ELIGIBLE")
                    continue
                current = report["eligible"][0] if report["eligible"] else None
                if current is None:
                    _record(project, store, row, item, "skipped", "NOT_ELIGIBLE")
                    continue
                if (current["video_sha256"], current["bundle_sha256"]) != (item["video_sha256"], item["bundle_sha256"]):
                    _record(project, store, row, item, "skipped", "CHANGED_SINCE_PREVIEW")
                    continue
                if client is None:
                    try:
                        client = _client(project)
                    except (UploadError, ConfigError, OSError, ValueError, ImportError, RuntimeError) as exc:
                        log.error("publish job %s: YouTube client unavailable (%s)", job_id, type(exc).__name__)
                        stop = "AUTH_REQUIRED"
                        _record(project, store, row, item, "failed", stop)
                        continue
                try:
                    done = pipe.upload([ep], limit=None, privacy=row["privacy"], allow_public=False,
                                       client=client, media=media)
                except QuotaExceeded:
                    stop = "QUOTA_EXCEEDED"
                    _record(project, store, row, item, "failed", stop)
                    continue
                except UploadError as exc:
                    text = str(exc)
                    if "does not own" in text or "no YouTube channel" in text:
                        code = "CHANNEL_MISMATCH"
                        log.error("publish job %s episode %s failed (%s)", job_id, ep, type(exc).__name__)
                        _record(project, store, row, item, "failed", code)
                        stop = code
                    elif _has_unknown_upload_outcome(pipe, ep):
                        log.error("publish job %s episode %s outcome unknown (%s)", job_id, ep, type(exc).__name__)
                        _record(project, store, row, item, "unknown_outcome", "OUTCOME_UNKNOWN")
                    else:
                        log.error("publish job %s episode %s failed (%s)", job_id, ep, type(exc).__name__)
                        _record(project, store, row, item, "failed", "UPLOAD_FAILED")
                    continue
                except (StateError, LessonError, ConfigError, OSError, ValueError, KeyError, TypeError,
                        RuntimeError, sqlite3.Error) as exc:
                    log.error("publish job %s episode %s failed (%s)", job_id, ep, type(exc).__name__)
                    if _has_unknown_upload_outcome(pipe, ep):
                        _record(project, store, row, item, "unknown_outcome", "OUTCOME_UNKNOWN")
                    else:
                        _record(project, store, row, item, "failed", "UPLOAD_FAILED")
                    continue
                video_id = None
                with StateStore(pipe.series.out_dir).open(read_only=True) as states:
                    state = states.episode(ep)
                    if state.state == "uploaded":
                        video_id = state.data.get("youtube_video_id")
                if done and isinstance(video_id, str):
                    _record(project, store, row, item, "uploaded", None, video_id)
                elif _has_unknown_upload_outcome(pipe, ep):
                    _record(project, store, row, item, "unknown_outcome", "OUTCOME_UNKNOWN")
                else:
                    _record(project, store, row, item, "failed", "NOT_UPLOADED")
    except Timeout:
        for item in row["episodes"]:
            _record(project, store, row, item, "failed", "PROJECT_BUSY")
        store.update(job_id, status="failed", error_code="PROJECT_BUSY")
        return
    latest = store.get(job_id)
    results = latest["results"] if latest else []
    status = finish_status(results)
    first_error = next((item["error_code"] for item in results if item["error_code"]), None)
    store.update(job_id, status=status, error_code=first_error)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--job", required=True)
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[0-9a-f]{32}", args.job):
        parser.error("invalid job id")
    process(Project(args.root.resolve()), args.job)
    return 0


if __name__ == "__main__":
    sys.exit(main())
