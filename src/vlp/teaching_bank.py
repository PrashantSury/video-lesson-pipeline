"""Reusable teacher-reviewed teaching content repository (VLP 2.0 Step D1).

Stores teacher-reviewed definitions, rules, examples, common mistakes, solving methods,
explanation patterns, and assessment reasoning scoped by concept_family, language, class_level,
and subject. Prevents cross-scope reuse and invalidates stale consumer revisions/approvals
when a reviewed bank item is updated.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from vlp.manifest import StateStore
from vlp.util import atomic_write_json, now_iso, read_json

BANK_SCHEMA_VERSION = 1

BANK_ITEM_KINDS: tuple[str, ...] = (
    "definition",
    "rule",
    "example",
    "common_mistake",
    "solving_method",
    "explanation_pattern",
    "assessment_reasoning",
)

REUSABLE_REVIEW_STATUSES: frozenset[str] = frozenset({"teacher_reviewed", "teacher_supplied"})
ALL_REVIEW_STATUSES: frozenset[str] = frozenset({"draft", "teacher_supplied", "teacher_reviewed", "deprecated"})

_LANG_ALIASES = {
    "mr": "mr",
    "mar": "mr",
    "marathi": "mr",
    "en": "en",
    "eng": "en",
    "english": "en",
    "hi": "hi",
    "hin": "hi",
    "hindi": "hi",
}


class TeachingBankError(ValueError):
    """Raised when a teaching bank item has invalid kind, scope, or review status."""


def normalize_language(language: str) -> str:
    raw = str(language or "").strip().lower()
    return _LANG_ALIASES.get(raw, raw)


def normalize_scope_token(value: str) -> str:
    return str(value or "").strip().lower().replace("_", "-")


def default_bank_path(sources_root: Path) -> Path:
    return Path(sources_root) / "_teaching_bank" / "bank.json"


def load_bank(bank_path: Path) -> dict[str, Any]:
    if not bank_path.is_file():
        return {"schema_version": BANK_SCHEMA_VERSION, "items": {}}
    try:
        data = read_json(bank_path)
    except (OSError, ValueError):
        return {"schema_version": BANK_SCHEMA_VERSION, "items": {}}
    if not isinstance(data, dict) or not isinstance(data.get("items"), dict):
        return {"schema_version": BANK_SCHEMA_VERSION, "items": {}}
    return data


def save_bank(bank_path: Path, data: dict[str, Any]) -> None:
    payload = {
        "schema_version": BANK_SCHEMA_VERSION,
        "updated_at": now_iso(),
        "items": data.get("items", {}),
    }
    atomic_write_json(bank_path, payload)


def _deterministic_item_id(
    *,
    kind: str,
    concept_family: str,
    language: str,
    class_level: str,
    subject: str,
) -> str:
    key = "|".join([kind, concept_family, language, class_level, subject])
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]
    return f"tb-{kind}-{digest}"


def upsert_bank_item(
    bank_path: Path,
    *,
    kind: str,
    concept_family: str,
    language: str,
    class_level: str,
    subject: str,
    content: Any,
    source_refs: list[dict[str, Any]] | None = None,
    review_status: str = "teacher_reviewed",
    reviewer: str = "teacher",
    item_id: str | None = None,
    project_root: Path | None = None,
) -> dict[str, Any]:
    """Create or update a scoped reusable teaching bank item.

    When an existing item is updated, increments version and invalidates stale consumer
    prepared records and approved states.
    """
    if kind not in BANK_ITEM_KINDS:
        raise TeachingBankError(f"Unsupported bank item kind: {kind!r}")
    if review_status not in ALL_REVIEW_STATUSES:
        raise TeachingBankError(f"Unsupported review_status: {review_status!r}")
    norm_lang = normalize_language(language)
    norm_class = normalize_scope_token(class_level)
    norm_subject = normalize_scope_token(subject)
    norm_family = normalize_scope_token(concept_family)
    if not (norm_lang and norm_class and norm_subject and norm_family):
        raise TeachingBankError("concept_family, language, class_level, and subject are all required")

    bank = load_bank(bank_path)
    items: dict[str, Any] = bank["items"]
    resolved_id = item_id or _deterministic_item_id(
        kind=kind,
        concept_family=norm_family,
        language=norm_lang,
        class_level=norm_class,
        subject=norm_subject,
    )

    existing = items.get(resolved_id)
    invalidated: list[dict[str, Any]] = []
    if isinstance(existing, dict):
        # Guard against changing scope of an existing item
        if (
            existing.get("language") != norm_lang
            or existing.get("class_level") != norm_class
            or existing.get("subject") != norm_subject
            or existing.get("concept_family") != norm_family
        ):
            raise TeachingBankError(f"Cannot mutate scope of existing bank item {resolved_id}")
        new_version = int(existing.get("version") or 1) + 1
        consumers = list(existing.get("consumers") or [])
    else:
        new_version = 1
        consumers = []

    item = {
        "item_id": resolved_id,
        "kind": kind,
        "concept_family": norm_family,
        "language": norm_lang,
        "class_level": norm_class,
        "subject": norm_subject,
        "content": content,
        "source_refs": list(source_refs or []),
        "review_status": review_status,
        "reviewer": str(reviewer or "teacher"),
        "version": new_version,
        "updated_at": now_iso(),
        "consumers": consumers,
    }
    items[resolved_id] = item
    save_bank(bank_path, bank)

    if new_version > 1 and consumers:
        invalidated = invalidate_consumers(
            consumers,
            item_id=resolved_id,
            new_version=new_version,
            project_root=project_root,
        )

    return {"item": item, "invalidated_consumers": invalidated}


def find_reusable_items(
    bank_path: Path,
    *,
    concept_family: str,
    language: str,
    class_level: str,
    subject: str,
    kind: str | None = None,
) -> list[dict[str, Any]]:
    """Return only teacher-reviewed/supplied items whose scope matches exactly.

    Strictly prevents reuse across incompatible classes, languages, subjects, or concept families.
    """
    norm_lang = normalize_language(language)
    norm_class = normalize_scope_token(class_level)
    norm_subject = normalize_scope_token(subject)
    norm_family = normalize_scope_token(concept_family)
    bank = load_bank(bank_path)
    out: list[dict[str, Any]] = []
    for item in bank.get("items", {}).values():
        if not isinstance(item, dict):
            continue
        if item.get("review_status") not in REUSABLE_REVIEW_STATUSES:
            continue
        if (
            item.get("concept_family") != norm_family
            or item.get("language") != norm_lang
            or item.get("class_level") != norm_class
            or item.get("subject") != norm_subject
        ):
            continue
        if kind is not None and item.get("kind") != kind:
            continue
        out.append(dict(item))
    out.sort(key=lambda it: (str(it.get("kind") or ""), str(it.get("item_id") or "")))
    return out


def record_consumer(
    bank_path: Path,
    item_id: str,
    *,
    series_name: str,
    episode_id: str,
    consumed_version: int,
    prepared_path: str = "",
) -> None:
    """Track that a lesson/prepared objective consumed a specific version of a bank item."""
    bank = load_bank(bank_path)
    item = bank.get("items", {}).get(item_id)
    if not isinstance(item, dict):
        return
    consumers: list[dict[str, Any]] = list(item.get("consumers") or [])
    updated = False
    for c in consumers:
        if c.get("series") == series_name and c.get("episode_id") == episode_id:
            c["consumed_version"] = int(consumed_version)
            if prepared_path:
                c["prepared_path"] = prepared_path
            c["recorded_at"] = now_iso()
            updated = True
            break
    if not updated:
        consumers.append({
            "series": series_name,
            "episode_id": episode_id,
            "consumed_version": int(consumed_version),
            "prepared_path": prepared_path,
            "recorded_at": now_iso(),
        })
    item["consumers"] = consumers
    save_bank(bank_path, bank)


def invalidate_consumers(
    consumers: list[dict[str, Any]],
    *,
    item_id: str,
    new_version: int,
    project_root: Path | None = None,
) -> list[dict[str, Any]]:
    """Mark stale consumer prepared records and roll back stale approved states to reviewed."""
    invalidated: list[dict[str, Any]] = []
    for consumer in consumers:
        consumed_ver = int(consumer.get("consumed_version") or 0)
        if consumed_ver >= new_version:
            continue
        series_name = str(consumer.get("series") or "")
        episode_id = str(consumer.get("episode_id") or "")
        prep_path_str = str(consumer.get("prepared_path") or "")
        approval_rolled_back = False
        prepared_marked_stale = False

        if prep_path_str:
            prep_path = Path(prep_path_str)
            if prep_path.is_file():
                try:
                    rec = json.loads(prep_path.read_text(encoding="utf-8"))
                    if isinstance(rec, dict):
                        stale = list(rec.get("stale_bank_items") or [])
                        entry = {
                            "item_id": item_id,
                            "consumed_version": consumed_ver,
                            "latest_version": new_version,
                            "invalidated_at": now_iso(),
                        }
                        stale = [s for s in stale if s.get("item_id") != item_id]
                        stale.append(entry)
                        rec["stale_bank_items"] = stale
                        rec["review_status"] = "needs_review"
                        rec["render_eligible"] = False
                        atomic_write_json(prep_path, rec)
                        prepared_marked_stale = True
                except (OSError, ValueError):
                    pass

        if project_root is not None and series_name and episode_id:
            series_out = Path(project_root) / "output" / series_name
            if (series_out / "state.json").is_file():
                store = StateStore(series_out)
                with store.open() as st:
                    ep = st.episode(episode_id)
                    if ep.state == "approved":
                        ep.rollback(
                            "reviewed",
                            f"reusable teaching bank item {item_id} updated to v{new_version}",
                        )
                        approval_rolled_back = True

        invalidated.append({
            "series": series_name,
            "episode_id": episode_id,
            "item_id": item_id,
            "consumed_version": consumed_ver,
            "latest_version": new_version,
            "prepared_marked_stale": prepared_marked_stale,
            "approval_rolled_back": approval_rolled_back,
        })
    return invalidated
