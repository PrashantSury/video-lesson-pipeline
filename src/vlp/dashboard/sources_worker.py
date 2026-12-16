"""Child process for indexing one dashboard-uploaded PDF."""

from __future__ import annotations

import argparse
import json
import logging
import sqlite3
import sys
from pathlib import Path

from filelock import FileLock, Timeout

from vlp.config import Project
from vlp.dashboard.source_jobs import _ID, SourceStore, source_mapping
from vlp.ingest import ingest
from vlp.sources import FOLDERS, build_index
from vlp.util import sha256_file

log = logging.getLogger("vlp.dashboard.sources")


def _relative_source_path(mapping: dict[str, str], kind: str, filename: str) -> str:
    return (Path("sources") / "/".join(mapping[key] for key in ("exam", "class", "paper", "subject"))
            / kind / filename).as_posix()


def _indexed(series, mapping: dict[str, str], kind: str, filename: str, digest: str) -> bool:
    subject = series.sources_root.joinpath(*(mapping[key] for key in ("exam", "class", "paper", "subject")))
    index = subject / "index.json"
    if not index.is_file() or index.is_symlink():
        return False
    try:
        documents = json.loads(index.read_text(encoding="utf-8")).get("documents", [])
    except (OSError, ValueError, TypeError):
        return False
    rel = f"{kind}/{filename}"
    return any(isinstance(doc, dict) and doc.get("path") == rel and doc.get("sha256") == digest
               for doc in documents)


def process(project: Project, source_id: str, *, ocr: bool = False, ocr_lang: str = "eng") -> None:
    store = SourceStore(project.output_dir / "dashboard-sources.sqlite")
    row = store.get(source_id)
    if row is None:
        raise ValueError("unknown source upload")
    try:
        series, mapping = source_mapping(project, row["series"])
        if row["kind"] not in FOLDERS:
            raise ValueError("invalid source kind")
        if row["source_ref"] != series.sources_ref:
            store.update(source_id, status="failed", error_code="SERIES_CHANGED")
            return
        lock_path = project.output_dir / "autopilot.db"
        project_lock = FileLock(str(lock_path) + ".lock", timeout=0)
        with project_lock:
            relative = Path(row["relative_path"])
            source_path = project.root / relative
            inbox_root = (project.root / "sources" / "inbox" / "dashboard").resolve()
            subject = series.sources_root.joinpath(*(mapping[key] for key in ("exam", "class", "paper", "subject")))
            subject_root = series.sources_root.resolve()
            if not subject.resolve().is_relative_to(subject_root):
                raise ValueError("source mapping escapes configured root")
            current = series.sources_root
            unsafe_component = current.is_symlink()
            for part in (*mapping.values(), row["kind"]):
                current = current / part
                unsafe_component = unsafe_component or current.is_symlink()
            if unsafe_component:
                raise ValueError("source mapping contains a symlink")
            final_path = subject / row["kind"] / row["filename"]
            if final_path.is_symlink():
                raise ValueError("source file is a symlink")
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
            if staged and source_path.is_file():
                store.update(source_id, status="processing", error_code=None)
                result = ingest(
                    series.sources_root,
                    inbox=source_path.parent,
                    overrides={**mapping, "kind": row["kind"]},
                    force=False,
                    index=True,
                    ocr=ocr,
                    ocr_lang=ocr_lang,
                )
                if not result.items:
                    raise ValueError("source was not processed")
                item = result.items[0]
                if item.action in {"duplicate", "moved", "copied"} and item.target is not None:
                    final_path = item.target
                    logical_path = _relative_source_path(mapping, row["kind"], row["filename"])
                    store.update(source_id, relative_path=logical_path)
                    if item.action == "duplicate":
                        store.update(source_id, status="duplicate", indexed=int(
                            _indexed(series, mapping, row["kind"], row["filename"], row["sha256"])
                        ))
                        return
                elif item.action == "conflict":
                    store.update(source_id, status="failed", error_code="NAME_CONFLICT")
                    return
                else:
                    store.update(source_id, status="failed", error_code="FILING_FAILED")
                    return
                if result.index_errors:
                    log.error("source indexing failed for job %s", source_id)
                    store.update(source_id, status="failed", error_code="INDEX_FAILED")
                    return
            else:
                # Retry indexing if ingest filed the PDF before a previous indexing failure.
                if not final_path.is_file() or sha256_file(final_path) != row["sha256"]:
                    store.update(source_id, status="failed", error_code="SOURCE_MISSING")
                    return
                store.update(source_id, status="processing", error_code=None)
                build_index(subject, ocr=ocr, ocr_lang=ocr_lang)
                store.update(source_id, relative_path=_relative_source_path(mapping, row["kind"], row["filename"]))
            if not final_path.is_file() or sha256_file(final_path) != row["sha256"]:
                store.update(source_id, status="failed", error_code="SOURCE_CHANGED")
                return
            if not _indexed(series, mapping, row["kind"], row["filename"], row["sha256"]):
                store.update(source_id, status="failed", error_code="INDEX_INCOMPLETE")
                return
            store.update(source_id, status="ready", error_code=None, indexed=1)
    except Timeout:
        store.update(source_id, status="failed", error_code="PROJECT_BUSY")
        raise
    except (OSError, sqlite3.Error, RuntimeError, ValueError) as exc:
        log.error("source processing failed for job %s (%s)", source_id, type(exc).__name__)
        store.update(source_id, status="failed", error_code="PROCESSING_FAILED")
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--job", required=True)
    parser.add_argument("--ocr", action="store_true")
    parser.add_argument("--ocr-lang", default="eng")
    args = parser.parse_args(argv)
    if not _ID.fullmatch(args.job):
        parser.error("invalid job id")
    process(Project(args.root.resolve()), args.job, ocr=args.ocr, ocr_lang=args.ocr_lang)
    return 0


if __name__ == "__main__":
    sys.exit(main())
