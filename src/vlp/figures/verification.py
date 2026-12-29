"""Independent human decisions bound to the exact evidence shown."""

from __future__ import annotations

import json
import sys
from argparse import Namespace
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from filelock import FileLock

from vlp.config import Series
from vlp.figures import figures
from vlp.lessons.lesson import LessonError
from vlp.util import atomic_write_json, sha256_bytes

RIGHTS = ("licence", "permission", "public-domain", "other")
CONFIRM = ("source_correct", "crop_matches", "reuse_terms_checked")
HASHES = ("png_sha256", "source_sha256", "crop_params_hash", "sidecar_sha256")


def read_record(path: Path) -> tuple[dict[str, Any], str]:
    if path.is_symlink():
        raise LessonError(f"unsafe symlink: {path.name}")
    if not path.exists():
        return {}, ""
    data = path.read_bytes()
    try:
        record = json.loads(data)
    except ValueError:
        record = None
    return (record if isinstance(record, dict) else {}), sha256_bytes(data)


def filled(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def valid_decision(record: dict[str, Any]) -> bool:
    if record.get("schema_version") != 1 or not all(filled(record.get(k)) and len(record[k]) == 64 for k in HASHES):
        return False
    try:
        if datetime.fromisoformat(record["at"]).tzinfo != UTC:
            return False
    except (TypeError, KeyError, ValueError):
        return False
    if record.get("decision") == "rejected":
        return filled(record.get("reason"))
    return (
        record.get("decision") == "verified"
        and filled(record.get("by"))
        and record.get("rights_basis") in RIGHTS
        and filled(record.get("rights_note"))
        and isinstance(record.get("confirmations"), dict)
        and all(record["confirmations"].get(k) is True for k in CONFIRM)
    )


def valid_provenance(info: dict[str, Any]) -> bool:
    lines = info.get("lines")
    warnings = info.get("warnings")
    source_type = info.get("source_type", "pdf")
    if not isinstance(lines, list) or not isinstance(warnings, list) or not all(isinstance(w, str) for w in warnings):
        return False
    if not isinstance(source_type, str) or source_type not in {"pdf", "image"}:
        return False
    for i, line in enumerate(lines, 1):
        if not isinstance(line, dict) or line.get("id") != f"line-{i:02}":
            return False
        box = line.get("box")
        if not isinstance(box, list) or len(box) != 4 or not all(type(v) in (float, int) and 0 <= v <= 1 for v in box):
            return False
        if box[0] >= box[2] or box[1] >= box[3]:
            return False
    return (
        info.get("schema_version") == 1
        and filled(info.get("source"))
        and type(info.get("page")) is int
        and info["page"] > 0
        and all(filled(info.get(k)) and len(info[k]) == 64 for k in HASHES[:3])
    )


@dataclass
class Evidence:
    png: Path
    info: dict[str, Any]
    record: dict[str, Any]
    hashes: dict[str, str]
    record_hash: str
    state: str
    verification: str

    @property
    def decision_path(self) -> Path:
        return self.png.with_suffix(".verification.json")


def inspect(lesson: Path, root: Path, d: dict[str, Any]) -> Evidence:
    png = figures.asset(lesson, d["name"])
    info, side_hash = read_record(png.with_suffix(".provenance.json"))
    record, record_hash = read_record(png.with_suffix(".verification.json"))
    state = figures.status(lesson, root, d)
    hashes = {key: info.get(key, "") for key in HASHES}
    hashes["sidecar_sha256"] = side_hash
    if state == "cropped" and (
        info.get("source") != d["source"].replace("\\", "/")
        or info.get("source_type", "pdf") != d.get("type", "pdf")
        or info.get("page") != d["page"]
        or not valid_provenance(info)
    ):
        state = "stale"
    if not record_hash:
        label = "unverified"
    elif not valid_decision(record):
        label = "malformed verification"
    elif record["decision"] == "rejected":
        label = "rejected"
    elif state != "cropped" or any(record[k] != v for k, v in hashes.items()):
        label = "stale verification"
    else:
        label = "verified"
    return Evidence(png, info, record, hashes, record_hash, state, label)


def decide(series: Series, args: Namespace) -> None:
    lesson = series.lesson_path(args.episode)
    root = series.sources_root
    verify = args.figure_action == "verify"
    if not args.dry_run and (not sys.stdin or not sys.stdin.isatty()):
        raise LessonError("figure decisions require an interactive terminal")

    def current() -> Evidence:
        for d in figures.proposals(lesson, root):
            if d["id"] == args.directive:
                return inspect(lesson, root, d)
        raise LessonError(f"unknown directive {args.directive}")

    evidence = current()
    if evidence.state != "cropped":
        raise LessonError(f"{args.directive}: {evidence.state}, prepare a current crop first")
    if verify and evidence.verification == "rejected":
        try:
            fresh = datetime.fromisoformat(evidence.info["created_at"]) > datetime.fromisoformat(evidence.record["at"])
        except (ValueError, KeyError, TypeError):
            fresh = False
        if not fresh or evidence.hashes["sidecar_sha256"] == evidence.record["sidecar_sha256"]:
            raise LessonError("rejected figure requires a fresh crop before verification")
    if verify and (not args.by.strip() or not args.rights_note.strip()):
        raise LessonError("--by and --rights-note must not be blank")
    if not verify and not args.reason.strip():
        raise LessonError("--reason must not be blank")
    record: dict[str, Any] = dict(
        schema_version=1,
        decision="verified" if verify else "rejected",
        by=args.by.strip() if args.by else None,
        **evidence.hashes,
    )
    if verify:
        record.update(
            rights_basis=args.rights_basis, rights_note=args.rights_note.strip(), confirmations=dict.fromkeys(CONFIRM, True)
        )
    else:
        record.update(reason=args.reason.strip())
    source_type = evidence.info.get("source_type", "pdf")
    location = f"PDF page {evidence.info['page']}" if source_type == "pdf" else "image source"
    print(f"{args.directive}: {evidence.info['source']} {location}\nView: {evidence.png}")
    print(" ".join(f"{k}={v[:12]}" for k, v in evidence.hashes.items()))
    print(
        f"{record['decision']} by {record['by'] or 'unnamed'}: {record.get('rights_basis', '')} "
        + str(record.get("rights_note") or record.get("reason"))
    )
    if verify:
        print("Confirm the source is correct, the crop matches, and you checked the reuse terms.")
    if args.dry_run:
        print("DRY RUN: would write", evidence.decision_path)
        return
    try:
        typed = input(f"Type {args.directive} to confirm {args.figure_action}: ")
    except EOFError:
        typed = ""
    if typed != args.directive:
        raise LessonError("figure decision aborted: directive ID did not match")
    with FileLock(str(figures.safe_path(evidence.png.parent, ".crop.lock")), timeout=30):
        if current() != evidence:
            raise LessonError("figure changed during confirmation, inspect again")
        record["at"] = datetime.now(UTC).isoformat()
        atomic_write_json(evidence.decision_path, record)
    print("Recorded", evidence.decision_path)
