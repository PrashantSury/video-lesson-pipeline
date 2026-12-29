"""Sprint 14 (Phase B, package B1): deterministic per-objective coverage ledger.

The ledger records, per syllabus objective, its paper location (single-paper, multi-paper or
nested-paper exams), edition/profile metadata, resolved source mode, coverage status and
provenance digest. Coverage summaries never inflate the denominator with BLOCKED or
NOT_APPLICABLE objectives, and never report a ratio when nothing is applicable.

Coverage statuses follow the VLP 2.0 evidence vocabulary:
``PASS`` / ``FAIL`` / ``BLOCKED`` / ``NOT_TESTED`` / ``NOT_APPLICABLE``.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from vlp.sources.source_mode import DEPTH_PROFILES, SOURCE_MODES, SourceResolution, canonical_digest, is_digest
from vlp.util import replace_with_retry

LEDGER_SCHEMA_VERSION = 1
COVERAGE_STATUSES: tuple[str, ...] = ("PASS", "FAIL", "BLOCKED", "NOT_TESTED", "NOT_APPLICABLE")
PAPER_STRUCTURES: tuple[str, ...] = ("single", "multi", "nested")
EXCLUDED_FROM_DENOMINATOR: frozenset[str] = frozenset({"BLOCKED", "NOT_APPLICABLE"})

_STATUS_ALIASES: dict[str, str] = {
    "pass": "PASS", "passed": "PASS", "ok": "PASS",
    "fail": "FAIL", "failed": "FAIL",
    "blocked": "BLOCKED",
    "not_tested": "NOT_TESTED", "not tested": "NOT_TESTED", "untested": "NOT_TESTED", "pending": "NOT_TESTED",
    "not_applicable": "NOT_APPLICABLE", "not applicable": "NOT_APPLICABLE", "n/a": "NOT_APPLICABLE",
    "na": "NOT_APPLICABLE",
}


class LedgerError(ValueError):
    """Raised for invalid ledger data."""


def normalize_status(value: Any) -> str:
    if value is None:
        return "NOT_TESTED"
    key = str(value).strip().casefold().replace("-", "_")
    status = _STATUS_ALIASES.get(key) or _STATUS_ALIASES.get(key.replace("_", " "))
    if status is None:
        raise LedgerError(f"unknown coverage status {value!r}; use one of {COVERAGE_STATUSES}")
    return status


def _paper_tuple(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        return tuple(p.strip() for p in value.split("/") if p.strip())
    if isinstance(value, (list, tuple)):
        out: list[str] = []
        for part in value:
            out.extend(_paper_tuple(part) if isinstance(part, (list, tuple)) else
                       ([str(part).strip()] if str(part).strip() else []))
        return tuple(out)
    return (str(value),)


@dataclass
class ObjectiveEntry:
    objective_id: str
    subject: str = ""
    paper_path: tuple[str, ...] = ()
    source_mode: str | None = None
    coverage_status: str = "NOT_TESTED"
    provenance_digest: str | None = None
    depth_profile: str | None = None
    reason: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def paper(self) -> str | None:
        return "/".join(self.paper_path) or None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "objective_id": self.objective_id,
            "subject": self.subject,
            "paper_path": list(self.paper_path),
            "paper": self.paper,
            "source_mode": self.source_mode,
            "coverage_status": self.coverage_status,
            "provenance_digest": self.provenance_digest,
            "depth_profile": self.depth_profile,
            "reason": self.reason,
        }
        if self.extra:
            data["extra"] = dict(self.extra)
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ObjectiveEntry:
        if not isinstance(data, Mapping):
            raise LedgerError("objective entry must be an object")
        oid = str(data.get("objective_id") or data.get("id") or "").strip()
        if not oid:
            raise LedgerError("objective entry without objective_id")
        paper_raw = data["paper_path"] if data.get("paper_path") is not None else data.get("paper")
        mode = data.get("source_mode")
        if mode is not None and mode not in SOURCE_MODES:
            raise LedgerError(f"objective {oid}: unknown source_mode {mode!r}")
        depth = data.get("depth_profile")
        if depth is not None and depth not in DEPTH_PROFILES:
            raise LedgerError(f"objective {oid}: unknown depth_profile {depth!r}")
        digest = data.get("provenance_digest")
        if digest is not None and not is_digest(digest):
            raise LedgerError(f"objective {oid}: provenance_digest must be a 64-char lowercase SHA-256 hex digest")
        known = {"objective_id", "id", "subject", "paper_path", "paper", "source_mode", "coverage_status",
                 "status", "provenance_digest", "depth_profile", "reason", "extra"}
        extra = dict(data.get("extra") or {})
        extra.update({k: v for k, v in data.items() if k not in known})  # backward compatible: keep unknown keys
        status_raw = data["coverage_status"] if "coverage_status" in data else data.get("status")
        return cls(
            objective_id=oid,
            subject=str(data.get("subject") or ""),
            paper_path=_paper_tuple(paper_raw),
            source_mode=mode,
            coverage_status=normalize_status(status_raw),
            provenance_digest=digest,
            depth_profile=depth,
            reason=None if data.get("reason") is None else str(data["reason"]),
            extra=extra,
        )


def summarize(entries: Iterable[ObjectiveEntry]) -> dict[str, Any]:
    """Counts by status plus denominator that excludes BLOCKED and NOT_APPLICABLE objectives."""
    counts = dict.fromkeys(COVERAGE_STATUSES, 0)
    total = 0
    for entry in entries:
        counts[entry.coverage_status] += 1
        total += 1
    denominator = total - sum(counts[s] for s in EXCLUDED_FROM_DENOMINATOR)
    return {
        "total": total,
        "counts": counts,
        "denominator": denominator,
        "passed": counts["PASS"],
        "pass_ratio": (counts["PASS"] / denominator) if denominator else None,
        "excluded": {s: counts[s] for s in sorted(EXCLUDED_FROM_DENOMINATOR)},
        "complete": denominator > 0 and counts["PASS"] == denominator,
    }


def infer_paper_structure(paths: Iterable[tuple[str, ...]]) -> str:
    paths = [p for p in paths if p]
    if any(len(p) > 1 for p in paths):
        return "nested"
    if len({p[0] for p in paths}) > 1:
        return "multi"
    return "single"


@dataclass
class ObjectiveLedger:
    exam_id: str
    class_level: str | None = None
    edition: str | None = None
    profile: str | None = None
    medium: str | None = None
    paper_structure: str | None = None  # single | multi | nested; inferred when None
    entries: list[ObjectiveEntry] = field(default_factory=list)
    schema_version: int = LEDGER_SCHEMA_VERSION
    extra: dict[str, Any] = field(default_factory=dict)

    # -- mutation -----------------------------------------------------------------
    def add(self, entry: ObjectiveEntry | Mapping[str, Any]) -> ObjectiveEntry:
        item = entry if isinstance(entry, ObjectiveEntry) else ObjectiveEntry.from_dict(entry)
        status = normalize_status(item.coverage_status)
        if item.source_mode == "not_applicable" and status != "NOT_APPLICABLE":
            raise LedgerError(f"objective {item.objective_id}: a not_applicable source mode must stay NOT_APPLICABLE")
        if item.source_mode == "blocked" and status != "BLOCKED":
            raise LedgerError(f"objective {item.objective_id}: a blocked source mode cannot be recorded as {status}")
        if any(e.objective_id == item.objective_id and e.paper_path == item.paper_path for e in self.entries):
            raise LedgerError(f"duplicate objective {item.objective_id!r} in paper {item.paper!r}")
        self.entries.append(item)
        return item

    def add_resolution(self, resolution: SourceResolution, coverage_status: str | None = None) -> ObjectiveEntry:
        spec = resolution.spec
        if coverage_status is None:
            status = {"blocked": "BLOCKED", "not_applicable": "NOT_APPLICABLE"}.get(resolution.source_mode, "NOT_TESTED")
        else:
            status = normalize_status(coverage_status)
        if resolution.source_mode == "blocked" and status not in ("BLOCKED",):
            raise LedgerError(f"objective {spec.objective_id}: a blocked source mode cannot be recorded as {status}")
        if resolution.source_mode == "not_applicable" and status != "NOT_APPLICABLE":
            raise LedgerError(f"objective {spec.objective_id}: a not_applicable source mode must stay NOT_APPLICABLE")
        reason = "; ".join(r.message for r in resolution.block_reasons) or None
        return self.add(ObjectiveEntry(
            objective_id=spec.objective_id, subject=spec.subject, paper_path=_paper_tuple(spec.paper),
            source_mode=resolution.source_mode, coverage_status=status,
            provenance_digest=spec.provenance_digest, depth_profile=spec.depth_profile, reason=reason,
        ))

    def set_status(self, objective_id: str, status: str, *, paper: Any = None, reason: str | None = None) -> None:
        new = normalize_status(status)
        path = _paper_tuple(paper) if paper is not None else None
        matches = [e for e in self.entries if e.objective_id == objective_id and (path is None or e.paper_path == path)]
        if not matches:
            raise LedgerError(f"unknown objective {objective_id!r}")
        for entry in matches:
            if entry.source_mode == "not_applicable" and new != "NOT_APPLICABLE":
                raise LedgerError(f"objective {objective_id}: not_applicable mode must stay NOT_APPLICABLE")
            if entry.source_mode == "blocked" and new != "BLOCKED":
                raise LedgerError(f"objective {objective_id}: blocked source mode cannot become {new}")
        for entry in matches:
            entry.coverage_status = new
            if reason is not None:
                entry.reason = reason

    # -- queries ------------------------------------------------------------------
    def structure(self) -> str:
        if self.paper_structure is not None:
            if self.paper_structure not in PAPER_STRUCTURES:
                raise LedgerError(f"unknown paper_structure {self.paper_structure!r}")
            return self.paper_structure
        return infer_paper_structure(e.paper_path for e in self.entries)

    def summary(self) -> dict[str, Any]:
        return summarize(self.entries)

    def by_paper(self) -> dict[str, dict[str, Any]]:
        """Nested aggregation: every paper prefix (e.g. 'P1', 'P1/S-A') gets its own summary."""
        groups: dict[str, list[ObjectiveEntry]] = {}
        for entry in self.entries:
            if not entry.paper_path:
                groups.setdefault("", []).append(entry)
                continue
            for depth in range(1, len(entry.paper_path) + 1):
                groups.setdefault("/".join(entry.paper_path[:depth]), []).append(entry)
        return {key: summarize(groups[key]) for key in sorted(groups)}

    def by_subject(self) -> dict[str, dict[str, Any]]:
        groups: dict[str, list[ObjectiveEntry]] = {}
        for entry in self.entries:
            groups.setdefault(entry.subject, []).append(entry)
        return {key: summarize(groups[key]) for key in sorted(groups)}

    def ledger_digest(self) -> str:
        return canonical_digest({
            "exam_id": self.exam_id, "class_level": self.class_level, "edition": self.edition,
            "profile": self.profile, "medium": self.medium,
            "entries": sorted(
                ([e.objective_id, list(e.paper_path), e.source_mode, e.coverage_status, e.provenance_digest]
                 for e in self.entries), key=lambda row: json.dumps(row, ensure_ascii=False),
            ),
        })

    # -- serialization ------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "schema_version": self.schema_version,
            "exam_id": self.exam_id,
            "class_level": self.class_level,
            "edition": self.edition,
            "profile": self.profile,
            "medium": self.medium,
            "paper_structure": self.structure(),
            "objectives": [e.to_dict() for e in self.entries],
            "summary": self.summary(),
            "ledger_digest": self.ledger_digest(),
        }
        if self.extra:
            data["extra"] = dict(self.extra)
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ObjectiveLedger:
        if not isinstance(data, Mapping):
            raise LedgerError("ledger must be a JSON object")
        version = data.get("schema_version", LEDGER_SCHEMA_VERSION)
        if type(version) is not int or version > LEDGER_SCHEMA_VERSION or version < 1:
            raise LedgerError(f"unsupported ledger schema_version {version!r}")
        exam_id = str(data.get("exam_id") or data.get("exam") or "").strip()
        if not exam_id:
            raise LedgerError("ledger without exam_id")
        raw_entries = data.get("objectives", data.get("entries", []))
        if not isinstance(raw_entries, list):
            raise LedgerError("ledger objectives must be a list")
        structure = data.get("paper_structure")
        ledger = cls(
            exam_id=exam_id,
            class_level=_opt(data.get("class_level", data.get("class"))),
            edition=_opt(data.get("edition")),
            profile=_opt(data.get("profile")),
            medium=_opt(data.get("medium")),
            paper_structure=_opt(structure),
            schema_version=LEDGER_SCHEMA_VERSION,
        )
        known = {"schema_version", "exam_id", "exam", "class_level", "class", "edition", "profile", "medium",
                 "paper_structure", "objectives", "entries", "summary", "ledger_digest", "extra"}
        ledger.extra = dict(data.get("extra") or {})
        ledger.extra.update({k: v for k, v in data.items() if k not in known})
        for raw in raw_entries:
            ledger.add(ObjectiveEntry.from_dict(raw))
        return ledger

    def save(self, path: Path | str) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".tmp")
        tmp.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        replace_with_retry(tmp, target)
        return target

    @classmethod
    def load(cls, path: Path | str) -> ObjectiveLedger:
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise LedgerError(f"{path}: cannot read ledger ({exc})") from exc
        return cls.from_dict(data)


def _opt(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None
