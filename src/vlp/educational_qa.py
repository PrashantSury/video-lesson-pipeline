"""Sprint 10.8: Combined technical + educational QA gate with explicit blocking severities.

Technical QA checks playable media (duration, silence, loudness, captions, thumbnail).
This module joins those signals with educational integrity checks so playable media cannot
silently ship clipped Marathi text, wrong/disputed answers, truncated poems, stale syllabus
evidence, unverified assets, or unresolved interrupted jobs.

Severity policy:
- ``blocking``: release is **blocked** (``release_allowed=False``) until fixed and re-verified.
- ``review``:   requires human inspection before approval/upload (never auto-cleared).
- ``info``:     informational note only.

This module is strictly read-only and never approves, signs off, or uploads any episode.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Finding:
    code: str
    severity: str  # "blocking" | "review" | "info"
    message: str


@dataclass
class EducationalQAReport:
    release_allowed: bool
    blocking: list[Finding] = field(default_factory=list)
    review: list[Finding] = field(default_factory=list)
    info: list[Finding] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "release_allowed": self.release_allowed,
            "blocking_count": len(self.blocking),
            "review_count": len(self.review),
            "blocking": [f.__dict__ for f in self.blocking],
            "review": [f.__dict__ for f in self.review],
            "info": [f.__dict__ for f in self.info],
        }


def evaluate_educational_qa(
    *,
    qa_pass: bool = True,
    layout: dict[str, Any] | None = None,
    answer_conflicts: list[str] | None = None,
    disputed_or_missing_answers: list[str] | None = None,
    poem_issues: list[dict[str, Any]] | None = None,
    blocked_projected_assets: list[str] | None = None,
    stale_syllabus: bool = False,
    ocr_low_confidence_pages: list[int] | None = None,
    duration_exception: str | None = None,
    interrupted_jobs: list[str] | None = None,
) -> EducationalQAReport:
    """Combine technical and educational checks into one deterministic release gate."""
    blocking: list[Finding] = []
    review: list[Finding] = []
    info: list[Finding] = []

    if not qa_pass:
        blocking.append(Finding("qa_failed", "blocking", "Technical QA did not pass."))

    lay = layout or {}
    if lay.get("overflow"):
        blocking.append(
            Finding("layout_overflow", "blocking", f"Text clipped/overflowed on {len(lay['overflow'])} element(s).")
        )
    if lay.get("missing_glyphs"):
        blocking.append(
            Finding("missing_glyphs", "blocking", f"Missing glyphs detected: {len(lay['missing_glyphs'])} item(s).")
        )

    for conflict in answer_conflicts or []:
        blocking.append(Finding("answer_key_conflict", "blocking", f"Contradicts official answer key: {conflict}"))

    for asset in blocked_projected_assets or []:
        blocking.append(
            Finding("unverified_or_blocked_asset", "blocking", f"Asset blocked or unverified: {asset}")
        )

    if stale_syllabus:
        blocking.append(
            Finding("stale_syllabus_evidence", "blocking", "Syllabus or linked evidence changed; regenerate first.")
        )

    for item in disputed_or_missing_answers or []:
        review.append(Finding("disputed_or_missing_answer", "review", f"Answer withheld pending review: {item}"))

    for entry in poem_issues or []:
        sid = entry.get("slide_id") or entry.get("slide_index")
        review.append(Finding("poem_stanza_issue", "review", f"Check poem stanza on slide {sid}."))

    if ocr_low_confidence_pages:
        review.append(
            Finding(
                "ocr_low_confidence",
                "review",
                f"OCR confidence below threshold on page(s): {', '.join(str(p) for p in ocr_low_confidence_pages)}.",
            )
        )

    if interrupted_jobs:
        blocking.append(
            Finding(
                "interrupted_job_recovery",
                "blocking",
                f"Unresolved interrupted/uncertain job(s): {', '.join(interrupted_jobs)}.",
            )
        )

    if duration_exception:
        info.append(Finding("duration_exception", "info", f"Duration exception noted: {duration_exception}."))

    return EducationalQAReport(
        release_allowed=not blocking,
        blocking=blocking,
        review=review,
        info=info,
    )
