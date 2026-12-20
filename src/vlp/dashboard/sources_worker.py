"""Child process for indexing one or a batch of dashboard-uploaded PDFs."""

from __future__ import annotations

import argparse
import contextlib
import json
import logging
import sqlite3
import sys
from pathlib import Path
from typing import Any

from filelock import FileLock, Timeout

from vlp.config import Project
from vlp.dashboard.source_jobs import _ID, SourceStore, source_mapping
from vlp.ingest import ALL_KINDS, ingest
from vlp.source_catalog import SourceCatalog
from vlp.source_destinations import legacy_subject_path
from vlp.sources import FOLDERS, build_index
from vlp.util import sha256_file

log = logging.getLogger("vlp.dashboard.sources")


def _relative_source_path(mapping: dict[str, str], kind: str, filename: str) -> str:
    return (Path("sources") / "/".join(mapping[key] for key in ("exam", "class", "paper", "subject"))
            / kind / filename).as_posix()


def _indexed(subject: Path, rel: str, digest: str) -> bool:
    index = subject / "index.json"
    if not index.is_file() or index.is_symlink():
        return False
    try:
        documents = json.loads(index.read_text(encoding="utf-8")).get("documents", [])
    except (OSError, ValueError, TypeError):
        return False
    return any(isinstance(doc, dict) and doc.get("path") == rel and doc.get("sha256") == digest
               for doc in documents)


def _row_overrides(row: dict[str, Any], mapping: dict[str, str]) -> dict[str, Any]:
    raw = row.get("classification_json") or ""
    if raw:
        try:
            cls = json.loads(raw)
        except ValueError:
            cls = {}
        if isinstance(cls, dict) and cls:
            ov: dict[str, Any] = {}
            for key in ("exam", "class", "paper", "subject", "kind", "scope", "medium", "year", "set_id", "version"):
                if cls.get(key) not in (None, ""):
                    ov[key] = cls[key]
            if isinstance(cls.get("subjects"), list) and cls["subjects"]:
                ov["subjects"] = cls["subjects"]
            if "kind" not in ov and row["kind"] in ALL_KINDS:
                ov["kind"] = row["kind"]
            return ov
    return {**mapping, "kind": row["kind"]}


def _cleanup_staged(project_root: Path, source_path: Path) -> None:
    inbox_root = (project_root / "sources" / "inbox" / "dashboard").resolve()
    try:
        if source_path.is_file() and not source_path.is_symlink() and source_path.resolve().is_relative_to(inbox_root):
            source_path.unlink()
            if source_path.parent != inbox_root:
                with contextlib.suppress(OSError):
                    source_path.parent.rmdir()
    except OSError:
        pass


def process(project: Project, source_id: str, *, ocr: bool = False, ocr_lang: str = "eng") -> None:
    store = SourceStore(project.output_dir / "dashboard-sources.sqlite")
    row = store.get(source_id)
    if row is None:
        raise ValueError("unknown source upload")
    try:
        series, mapping = source_mapping(project, row["series"])
        if row["kind"] not in {*ALL_KINDS, "auto"}:
            raise ValueError("invalid source kind")
        if row["source_ref"] != series.sources_ref:
            store.update(source_id, status="failed", error_code="SERIES_CHANGED")
            return
        catalog = SourceCatalog(project.output_dir / "source-catalog.sqlite", series.sources_root, create=True)
        catalog.reconcile()
        lock_path = project.output_dir / "autopilot.db"
        project_lock = FileLock(str(lock_path) + ".lock", timeout=0)
        with project_lock:
            relative = Path(row["relative_path"])
            source_path = project.root / relative
            inbox_root = (project.root / "sources" / "inbox" / "dashboard").resolve()
            fallback_path = (
                legacy_subject_path(series.sources_root, mapping, row["kind"], row["filename"])
                if row["kind"] in FOLDERS
                else series.sources_root / relative
            )
            staged = relative.parts[:3] == ("sources", "inbox", "dashboard")
            current = source_path.parent
            symlink_parent = False
            while current != project.root and current.is_relative_to(inbox_root):
                symlink_parent = symlink_parent or current.is_symlink()
                current = current.parent
            if staged and (
                source_path.is_symlink() or symlink_parent
                or not source_path.resolve().is_relative_to(inbox_root) or not source_path.is_file()
            ):
                raise ValueError("source is outside the dashboard inbox")

            final_path = fallback_path
            if staged and source_path.is_file():
                store.update(source_id, status="processing", error_code=None)
                result = ingest(
                    series.sources_root,
                    inbox=source_path.parent,
                    overrides=_row_overrides(row, mapping),
                    force=False,
                    index=True,
                    ocr=ocr,
                    ocr_lang=ocr_lang,
                    catalog=catalog,
                    ingestion_method="dashboard_upload",
                    source_authority="user_upload",
                    channel_ref=source_id,
                )
                if not result.items:
                    raise ValueError("source was not processed")
                item = result.items[0]
                if item.action in {"duplicate", "moved", "copied"} and item.target is not None:
                    final_path = item.target
                    rel_to_root = final_path.relative_to(series.sources_root).as_posix()
                    logical_path = (
                        _relative_source_path(mapping, row["kind"], row["filename"])
                        if item.detection.scope == "subject"
                        and item.detection.exam == mapping["exam"]
                        and item.detection.klass == mapping["class"]
                        and item.detection.paper == mapping["paper"]
                        and item.detection.subject == mapping["subject"]
                        else f"sources/{rel_to_root}"
                    )
                    store.update(
                        source_id,
                        relative_path=logical_path,
                        proposed_path=rel_to_root,
                        source_id=item.source_id,
                        kind=item.detection.kind or row["kind"],
                    )
                    if item.action == "duplicate":
                        _cleanup_staged(project.root, source_path)
                        is_idx = 1
                        if item.detection.scope == "subject" and item.detection.kind in FOLDERS:
                            subj_dir = final_path.parent.parent
                            is_idx = int(_indexed(subj_dir, f"{item.detection.kind}/{final_path.name}", row["sha256"]))
                        store.update(source_id, status="duplicate", indexed=is_idx, error_code=None)
                        return
                elif item.action == "conflict":
                    store.update(source_id, status="failed", error_code="NAME_CONFLICT")
                    return
                elif item.action == "invalid":
                    _cleanup_staged(project.root, source_path)
                    store.update(source_id, status="failed", error_code="INVALID_PDF")
                    return
                elif item.action == "missing":
                    store.update(source_id, status="failed", error_code="AMBIGUOUS_CLASSIFICATION")
                    return
                else:
                    store.update(source_id, status="failed", error_code="FILING_FAILED")
                    return
                if result.index_errors:
                    log.error("source indexing failed for job %s", source_id)
                    store.update(source_id, status="failed", error_code="INDEX_FAILED")
                    return
                # Clean empty inbox folder if moved out
                if source_path.parent != inbox_root and source_path.parent.is_dir():
                    with contextlib.suppress(OSError):
                        source_path.parent.rmdir()
                subject_scoped = item.detection.scope == "subject" and item.detection.kind in FOLDERS
                if not final_path.is_file() or sha256_file(final_path) != row["sha256"]:
                    store.update(source_id, status="failed", error_code="SOURCE_CHANGED")
                    return
                if subject_scoped:
                    subj_dir = final_path.parent.parent
                    rel_doc = f"{item.detection.kind}/{final_path.name}"
                    if not _indexed(subj_dir, rel_doc, row["sha256"]):
                        store.update(source_id, status="failed", error_code="INDEX_INCOMPLETE")
                        return
                store.update(source_id, status="ready", error_code=None, indexed=1 if subject_scoped else 0)
                return

            # Retry indexing if ingest filed the PDF before a previous indexing failure.
            target_existing = (
                series.sources_root / row["proposed_path"]
                if row.get("proposed_path") and (series.sources_root / row["proposed_path"]).is_file()
                else final_path
            )
            if not target_existing.is_file() or sha256_file(target_existing) != row["sha256"]:
                store.update(source_id, status="failed", error_code="SOURCE_MISSING")
                return
            store.update(source_id, status="processing", error_code=None)
            cls = _row_overrides(row, mapping)
            if cls.get("scope", "subject") == "subject" and target_existing.parent.name in FOLDERS:
                subject_dir = target_existing.parent.parent
                build_index(subject_dir, ocr=ocr, ocr_lang=ocr_lang)
                rel_doc = f"{target_existing.parent.name}/{target_existing.name}"
                if not _indexed(subject_dir, rel_doc, row["sha256"]):
                    store.update(source_id, status="failed", error_code="INDEX_INCOMPLETE")
                    return
                if row.get("source_id"):
                    catalog.update_status(row["source_id"], indexing_status="indexed")
                store.update(source_id, status="ready", error_code=None, indexed=1)
            else:
                store.update(source_id, status="ready", error_code=None, indexed=0)
    except Timeout:
        store.update(source_id, status="failed", error_code="PROJECT_BUSY")
        raise
    except (OSError, sqlite3.Error, RuntimeError, ValueError) as exc:
        log.error("source processing failed for job %s (%s)", source_id, type(exc).__name__)
        store.update(source_id, status="failed", error_code="PROCESSING_FAILED")
        raise


def process_batch(project: Project, batch_id: str, *, ocr: bool = False, ocr_lang: str = "eng") -> None:
    store = SourceStore(project.output_dir / "dashboard-sources.sqlite")
    batch = store.get_batch(batch_id)
    if batch is None:
        raise ValueError("unknown source batch")
    store.update_batch(batch_id, "processing")
    items = store.list_batch(batch_id)
    for item in items:
        cur_batch = store.get_batch(batch_id)
        if cur_batch and cur_batch["status"] in {"cancelling", "cancelled"}:
            store.cancel_batch(batch_id, project.root)
            return
        if item["status"] not in {"uploaded", "queued"}:
            continue
        try:
            process(project, item["id"], ocr=ocr, ocr_lang=ocr_lang)
        except Exception:
            # Individual item failures stay isolated so valid siblings still finish.
            continue
    final_items = store.list_batch(batch_id)
    cur_batch = store.get_batch(batch_id)
    if cur_batch and cur_batch["status"] in {"cancelling", "cancelled"}:
        store.cancel_batch(batch_id, project.root)
        return
    if any(i["status"] == "failed" for i in final_items):
        store.update_batch(batch_id, "partial_failed")
    else:
        store.update_batch(batch_id, "completed")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--job")
    group.add_argument("--batch")
    parser.add_argument("--ocr", action="store_true")
    parser.add_argument("--ocr-lang", default="eng")
    args = parser.parse_args(argv)
    if args.job:
        if not _ID.fullmatch(args.job):
            parser.error("invalid job id")
        process(Project(args.root.resolve()), args.job, ocr=args.ocr, ocr_lang=args.ocr_lang)
    else:
        if not _ID.fullmatch(args.batch):
            parser.error("invalid batch id")
        process_batch(Project(args.root.resolve()), args.batch, ocr=args.ocr, ocr_lang=args.ocr_lang)
    return 0


if __name__ == "__main__":
    sys.exit(main())
