"""Sprint 17 (Phase E, Package E2 / R-11.6): Honest curriculum coverage & source workspace.

Pure stdlib + existing VLP module helpers for the coverage workspace:
- Explicit READY / BLOCKED / NOT_APPLICABLE item statuses honoring legitimate
  textbookless_iq mode and never inflating readiness denominators.
- Case-insensitive search (English and Devanagari), multi-field filtering, and deterministic
  pagination.
- Safe bulk-selection summary helper that keeps Approve, Sign-off, and Upload strictly disabled
  and human-gated.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from vlp.sources.source_mode import SOURCE_MODES
from vlp.util import sha256_json

DEFAULT_DASHBOARD_THEME = "chai_hybrid"

COVERAGE_STATUSES: tuple[str, ...] = ("READY", "BLOCKED", "NOT_APPLICABLE")

KNOWN_SOURCE_MODES: frozenset[str] = frozenset(
    (*SOURCE_MODES, "textbook_backed", "syllabus_only", "mixed")
)

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 200

HUMAN_GATE_NOTE = (
    "Approval, sign-off, and publishing are disabled in bulk workspace views and require individual human review."
)

DENOMINATOR_NOTE = (
    "Readiness percentage is calculated only over applicable items (Ready + Blocked). "
    "Not-applicable items are reported separately and never inflate readiness."
)

ALLOWED_SORT_FIELDS: frozenset[str] = frozenset(
    {"item_id", "objective_id", "exam", "class_level", "subject", "topic", "status", "source_mode"}
)


@dataclass(frozen=True)
class CoverageItem:
    """Single curriculum/objective coverage row in the coverage workspace."""

    item_id: str
    objective_id: str
    exam: str
    class_level: str
    subject: str
    topic: str
    status: str
    source_mode: str
    medium: str = "marathi"
    textbook_required: bool = True
    reason: str = ""
    series_id: str | None = None
    lesson_id: str | None = None
    provenance_digest: str = ""

    def __post_init__(self) -> None:
        if not self.item_id or not self.item_id.strip():
            raise ValueError("CoverageItem.item_id must be non-empty.")
        normalized_status = self.status.strip().upper()
        if normalized_status not in COVERAGE_STATUSES:
            raise ValueError(
                f"CoverageItem.status must be one of {COVERAGE_STATUSES}, got {self.status!r}."
            )
        object.__setattr__(self, "status", normalized_status)
        normalized_mode = self.source_mode.strip().lower()
        object.__setattr__(self, "source_mode", normalized_mode)
        if not self.provenance_digest:
            digest = sha256_json(
                {
                    "item_id": self.item_id,
                    "objective_id": self.objective_id,
                    "exam": self.exam,
                    "class_level": self.class_level,
                    "subject": self.subject,
                    "topic": self.topic,
                    "status": normalized_status,
                    "source_mode": normalized_mode,
                    "medium": self.medium,
                }
            )
            object.__setattr__(self, "provenance_digest", digest)

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.item_id,
            "objective_id": self.objective_id,
            "exam": self.exam,
            "class_level": self.class_level,
            "subject": self.subject,
            "topic": self.topic,
            "medium": self.medium,
            "status": self.status,
            "source_mode": self.source_mode,
            "textbook_required": self.textbook_required,
            "reason": self.reason,
            "series_id": self.series_id,
            "lesson_id": self.lesson_id,
            "provenance_digest": self.provenance_digest,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> CoverageItem:
        raw_mode = str(data.get("source_mode") or "blocked").strip().lower()
        default_tb_req = raw_mode not in {"textbookless_iq", "not_applicable", "syllabus", "syllabus_only"}
        return cls(
            item_id=str(data["item_id"]),
            objective_id=str(data.get("objective_id") or data["item_id"]),
            exam=str(data.get("exam") or ""),
            class_level=str(data.get("class_level") or ""),
            subject=str(data.get("subject") or ""),
            topic=str(data.get("topic") or ""),
            medium=str(data.get("medium") or "marathi"),
            status=str(data["status"]),
            source_mode=raw_mode,
            textbook_required=bool(data.get("textbook_required", default_tb_req)),
            reason=str(data.get("reason") or ""),
            series_id=str(data["series_id"]) if data.get("series_id") else None,
            lesson_id=str(data["lesson_id"]) if data.get("lesson_id") else None,
            provenance_digest=str(data.get("provenance_digest") or ""),
        )


@dataclass(frozen=True)
class CoverageSummary:
    """Honest curriculum coverage metrics with explicit applicable vs not-applicable denominators."""

    total_items: int
    applicable_total: int
    ready_count: int
    blocked_count: int
    not_applicable_count: int
    readiness_percent: float
    textbookless_iq_count: int
    by_status: dict[str, int]
    by_subject: dict[str, dict[str, int]]
    by_exam: dict[str, dict[str, int]]
    by_source_mode: dict[str, int]
    denominator_note: str = DENOMINATOR_NOTE
    theme: str = DEFAULT_DASHBOARD_THEME

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_items": self.total_items,
            "applicable_total": self.applicable_total,
            "ready_count": self.ready_count,
            "blocked_count": self.blocked_count,
            "not_applicable_count": self.not_applicable_count,
            "readiness_percent": self.readiness_percent,
            "textbookless_iq_count": self.textbookless_iq_count,
            "by_status": dict(self.by_status),
            "by_subject": {k: dict(v) for k, v in self.by_subject.items()},
            "by_exam": {k: dict(v) for k, v in self.by_exam.items()},
            "by_source_mode": dict(self.by_source_mode),
            "denominator_note": self.denominator_note,
            "theme": self.theme,
        }


@dataclass(frozen=True)
class PaginationInfo:
    """Deterministic pagination metadata for workspace views."""

    page: int
    page_size: int
    total_items: int
    total_pages: int
    has_previous: bool
    has_next: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "page": self.page,
            "page_size": self.page_size,
            "total_items": self.total_items,
            "total_pages": self.total_pages,
            "has_previous": self.has_previous,
            "has_next": self.has_next,
        }


@dataclass(frozen=True)
class CoverageWorkspace:
    """Paginated, filtered coverage workspace payload."""

    items: tuple[CoverageItem, ...]
    summary: CoverageSummary
    overall_summary: CoverageSummary
    pagination: PaginationInfo
    filters: dict[str, Any]
    theme: str = DEFAULT_DASHBOARD_THEME
    approve_enabled: bool = False
    signoff_enabled: bool = False
    upload_enabled: bool = False
    human_gate_note: str = HUMAN_GATE_NOTE

    def to_dict(self) -> dict[str, Any]:
        return {
            "items": [item.to_dict() for item in self.items],
            "summary": self.summary.to_dict(),
            "overall_summary": self.overall_summary.to_dict(),
            "pagination": self.pagination.to_dict(),
            "filters": dict(self.filters),
            "theme": self.theme,
            "approve_enabled": self.approve_enabled,
            "signoff_enabled": self.signoff_enabled,
            "upload_enabled": self.upload_enabled,
            "human_gate_note": self.human_gate_note,
        }


@dataclass(frozen=True)
class BulkSelectionSummary:
    """Safe bulk-selection summary that never enables Approve, Sign-off, or Upload."""

    requested_count: int
    selected_count: int
    selected_ids: tuple[str, ...]
    missing_ids: tuple[str, ...]
    ready_count: int
    blocked_count: int
    not_applicable_count: int
    by_status: dict[str, int]
    by_subject: dict[str, int]
    allowed_actions: tuple[dict[str, str], ...]
    approve_allowed: bool = False
    signoff_allowed: bool = False
    upload_allowed: bool = False
    human_gate_note: str = HUMAN_GATE_NOTE
    theme: str = DEFAULT_DASHBOARD_THEME

    def to_dict(self) -> dict[str, Any]:
        return {
            "requested_count": self.requested_count,
            "selected_count": self.selected_count,
            "selected_ids": list(self.selected_ids),
            "missing_ids": list(self.missing_ids),
            "ready_count": self.ready_count,
            "blocked_count": self.blocked_count,
            "not_applicable_count": self.not_applicable_count,
            "by_status": dict(self.by_status),
            "by_subject": dict(self.by_subject),
            "allowed_actions": [dict(a) for a in self.allowed_actions],
            "approve_allowed": self.approve_allowed,
            "signoff_allowed": self.signoff_allowed,
            "upload_allowed": self.upload_allowed,
            "human_gate_note": self.human_gate_note,
            "theme": self.theme,
        }


def _coerce_items(items: Sequence[CoverageItem | Mapping[str, Any]]) -> list[CoverageItem]:
    coerced: list[CoverageItem] = []
    for item in items:
        if isinstance(item, CoverageItem):
            coerced.append(item)
        else:
            coerced.append(CoverageItem.from_dict(item))
    return coerced


def summarize_coverage(items: Sequence[CoverageItem | Mapping[str, Any]]) -> CoverageSummary:
    """Compute honest coverage totals and readiness percentage over applicable items only."""
    coerced = _coerce_items(items)
    ready_count = 0
    blocked_count = 0
    not_applicable_count = 0
    textbookless_iq_count = 0

    by_subject: dict[str, dict[str, int]] = {}
    by_exam: dict[str, dict[str, int]] = {}
    by_source_mode: dict[str, int] = {}

    for item in coerced:
        if item.status == "READY":
            ready_count += 1
        elif item.status == "BLOCKED":
            blocked_count += 1
        else:
            not_applicable_count += 1

        if item.source_mode == "textbookless_iq":
            textbookless_iq_count += 1

        subj_key = item.subject or "Unspecified"
        subj_bucket = by_subject.setdefault(
            subj_key,
            {"READY": 0, "BLOCKED": 0, "NOT_APPLICABLE": 0, "applicable_total": 0},
        )
        subj_bucket[item.status] += 1
        if item.status != "NOT_APPLICABLE":
            subj_bucket["applicable_total"] += 1

        exam_key = item.exam or "Unspecified"
        exam_bucket = by_exam.setdefault(
            exam_key,
            {"READY": 0, "BLOCKED": 0, "NOT_APPLICABLE": 0, "applicable_total": 0},
        )
        exam_bucket[item.status] += 1
        if item.status != "NOT_APPLICABLE":
            exam_bucket["applicable_total"] += 1

        mode_key = item.source_mode or "unspecified"
        by_source_mode[mode_key] = by_source_mode.get(mode_key, 0) + 1

    applicable_total = ready_count + blocked_count
    total_items = applicable_total + not_applicable_count
    readiness_percent = round((ready_count / applicable_total) * 100.0, 2) if applicable_total > 0 else 0.0

    return CoverageSummary(
        total_items=total_items,
        applicable_total=applicable_total,
        ready_count=ready_count,
        blocked_count=blocked_count,
        not_applicable_count=not_applicable_count,
        readiness_percent=readiness_percent,
        textbookless_iq_count=textbookless_iq_count,
        by_status={
            "READY": ready_count,
            "BLOCKED": blocked_count,
            "NOT_APPLICABLE": not_applicable_count,
        },
        by_subject=dict(sorted(by_subject.items())),
        by_exam=dict(sorted(by_exam.items())),
        by_source_mode=dict(sorted(by_source_mode.items())),
        denominator_note=DENOMINATOR_NOTE,
        theme=DEFAULT_DASHBOARD_THEME,
    )


def _matches_search(item: CoverageItem, query_cf: str) -> bool:
    if not query_cf:
        return True
    haystack = " ".join(
        (
            item.item_id,
            item.objective_id,
            item.exam,
            item.class_level,
            item.subject,
            item.topic,
            item.medium,
            item.source_mode,
            item.reason,
        )
    ).casefold()
    return query_cf in haystack


def build_coverage_workspace(
    items: Sequence[CoverageItem | Mapping[str, Any]],
    *,
    search: str = "",
    status: str | None = None,
    subject: str | None = None,
    exam: str | None = None,
    source_mode: str | None = None,
    page: int = 1,
    page_size: int = DEFAULT_PAGE_SIZE,
    sort_by: str = "item_id",
    sort_desc: bool = False,
) -> CoverageWorkspace:
    """Filter, sort, summarize, and paginate curriculum coverage items deterministically."""
    if isinstance(page, bool) or not isinstance(page, int) or page < 1:
        raise ValueError(f"page must be a positive integer, got {page!r}.")
    if isinstance(page_size, bool) or not isinstance(page_size, int) or not (1 <= page_size <= MAX_PAGE_SIZE):
        raise ValueError(f"page_size must be between 1 and {MAX_PAGE_SIZE}, got {page_size!r}.")
    if sort_by not in ALLOWED_SORT_FIELDS:
        raise ValueError(f"sort_by must be one of {sorted(ALLOWED_SORT_FIELDS)}, got {sort_by!r}.")

    status_filter: str | None = None
    if status is not None and str(status).strip():
        status_filter = str(status).strip().upper()
        if status_filter not in COVERAGE_STATUSES:
            raise ValueError(f"status filter must be one of {COVERAGE_STATUSES}, got {status!r}.")

    subject_filter = str(subject).strip() if subject is not None and str(subject).strip() else None
    exam_filter = str(exam).strip() if exam is not None and str(exam).strip() else None
    source_mode_filter = (
        str(source_mode).strip().lower() if source_mode is not None and str(source_mode).strip() else None
    )
    search_clean = str(search or "").strip()
    search_cf = search_clean.casefold()

    coerced = _coerce_items(items)
    overall_summary = summarize_coverage(coerced)

    filtered: list[CoverageItem] = []
    for item in coerced:
        if status_filter and item.status != status_filter:
            continue
        if subject_filter and item.subject.casefold() != subject_filter.casefold():
            continue
        if exam_filter and item.exam.casefold() != exam_filter.casefold():
            continue
        if source_mode_filter and item.source_mode.casefold() != source_mode_filter.casefold():
            continue
        if not _matches_search(item, search_cf):
            continue
        filtered.append(item)

    filtered.sort(
        key=lambda item: (str(getattr(item, sort_by)).casefold(), item.item_id.casefold()),
        reverse=sort_desc,
    )

    filtered_summary = summarize_coverage(filtered)
    total_filtered = len(filtered)
    total_pages = math.ceil(total_filtered / page_size) if total_filtered > 0 else 0
    effective_page = min(page, total_pages) if total_pages > 0 else 1
    start = (effective_page - 1) * page_size if total_pages > 0 else 0
    page_items = tuple(filtered[start : start + page_size]) if total_pages > 0 else ()

    pagination = PaginationInfo(
        page=effective_page,
        page_size=page_size,
        total_items=total_filtered,
        total_pages=total_pages,
        has_previous=total_pages > 0 and effective_page > 1,
        has_next=total_pages > 0 and effective_page < total_pages,
    )

    return CoverageWorkspace(
        items=page_items,
        summary=filtered_summary,
        overall_summary=overall_summary,
        pagination=pagination,
        filters={
            "search": search_clean,
            "status": status_filter,
            "subject": subject_filter,
            "exam": exam_filter,
            "source_mode": source_mode_filter,
            "sort_by": sort_by,
            "sort_desc": sort_desc,
        },
        theme=DEFAULT_DASHBOARD_THEME,
        approve_enabled=False,
        signoff_enabled=False,
        upload_enabled=False,
        human_gate_note=HUMAN_GATE_NOTE,
    )


def summarize_bulk_selection(
    items: Sequence[CoverageItem | Mapping[str, Any]],
    selected_ids: Sequence[str],
) -> BulkSelectionSummary:
    """Summarize a bulk workspace selection while keeping Approve, Sign-off, and Upload disabled."""
    coerced = _coerce_items(items)
    by_id = {item.item_id: item for item in coerced}

    seen: set[str] = set()
    matched_items: list[CoverageItem] = []
    missing_ids: list[str] = []

    for raw_id in selected_ids:
        item_id = str(raw_id).strip()
        if not item_id or item_id in seen:
            continue
        seen.add(item_id)
        found = by_id.get(item_id)
        if found is None:
            missing_ids.append(item_id)
        else:
            matched_items.append(found)

    ready_count = sum(1 for item in matched_items if item.status == "READY")
    blocked_count = sum(1 for item in matched_items if item.status == "BLOCKED")
    not_applicable_count = sum(1 for item in matched_items if item.status == "NOT_APPLICABLE")

    by_subject: dict[str, int] = {}
    for item in matched_items:
        subj = item.subject or "Unspecified"
        by_subject[subj] = by_subject.get(subj, 0) + 1

    allowed_actions: tuple[dict[str, str], ...] = (
        (
            {
                "action_id": "open_in_planner",
                "label": "Open Selected in Planner",
                "description": "Jump to the Planner view filtered to the selected objectives.",
            },
            {
                "action_id": "export_coverage_summary",
                "label": "Export Coverage Summary",
                "description": "Download a read-only summary report for the selected items.",
            },
        )
        if matched_items
        else ()
    )

    return BulkSelectionSummary(
        requested_count=len(seen),
        selected_count=len(matched_items),
        selected_ids=tuple(item.item_id for item in matched_items),
        missing_ids=tuple(missing_ids),
        ready_count=ready_count,
        blocked_count=blocked_count,
        not_applicable_count=not_applicable_count,
        by_status={
            "READY": ready_count,
            "BLOCKED": blocked_count,
            "NOT_APPLICABLE": not_applicable_count,
        },
        by_subject=dict(sorted(by_subject.items())),
        allowed_actions=allowed_actions,
        approve_allowed=False,
        signoff_allowed=False,
        upload_allowed=False,
        human_gate_note=HUMAN_GATE_NOTE,
        theme=DEFAULT_DASHBOARD_THEME,
    )
