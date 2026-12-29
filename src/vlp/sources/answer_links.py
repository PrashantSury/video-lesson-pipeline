"""Explicit paper associations and human-reviewed answer releases."""

from __future__ import annotations

import re
import sqlite3
import sys
from argparse import Namespace
from pathlib import Path
from typing import Any

from filelock import FileLock

from vlp.sources import answer_keys
from vlp.sources.source_catalog import SourceCatalog
from vlp.sources.source_destinations import validate_relative_path
from vlp.util import atomic_write_json, now_iso, read_json, sha256_file

PAPERS = {"previous-papers": "answer-keys", "practice-papers": "practice-answers"}
SUPPORT = {"model-solutions", "model-drawings", "marking-schemes"}
FIELDS = ("exam", "level", "paper", "exam_year", "medium", "set_id")
Row = dict[str, Any]


def inspect_pair(catalog: SourceCatalog, paper_id: str, document_id: str, subject: str) -> tuple[Row, Row]:
    """Use one complete scope per file. Never assemble a match across unrelated scopes."""
    rows = []
    for sid in (paper_id, document_id):
        item = catalog.get(sid)
        if not item or item["classification_status"] != "classified" or item["verification_status"] == "rejected":
            raise ValueError(f"Unknown, rejected or unclassified source {sid}")
        path = validate_relative_path(catalog.sources_root, item["relative_path"])
        if not path.is_file() or sha256_file(path) != item["sha256"]:
            raise ValueError(f"Missing or changed source {sid}")
        scopes = [
            s
            for s in item["scopes"]
            if s["resource_type"] == item["resource_type"] and s["scope"] in ("paper", "subject") and s["subject"] == subject
        ]
        if not scopes and not item["subjects"] and sid == document_id:
            scopes = [s for s in item["scopes"] if s["scope"] == "paper" and s["resource_type"] == item["resource_type"]]
        if len(scopes) != 1 or not all(scopes[0][k] for k in FIELDS):
            raise ValueError(f"Missing or ambiguous scope for {sid}")
        rows.append({**item, "matched": scopes[0]})
    paper, doc = rows
    kind = doc["resource_type"]
    expected = PAPERS.get(paper["resource_type"])
    if not expected or kind not in SUPPORT | {expected}:
        raise ValueError("Incompatible paper and answer resource types")
    for field in (*FIELDS, "stage"):
        if paper["matched"][field] != doc["matched"][field]:
            raise ValueError(f"Paper and answer differ in {field}")
    edition = paper["matched"]["version"]
    if edition and edition != doc["matched"]["version"]:
        raise ValueError("Paper version does not match")
    return paper, doc


def reference(paper: Row, subject: str) -> str:
    s = paper["matched"]
    family = "practice" if paper["resource_type"] == "practice-papers" else "exam"
    name = f"{s['exam_year']}-{s['set_id']}-{s['medium']}-{family}"
    ref = "/".join([s["exam"], s["level"], s["paper"], subject, name])
    if not re.fullmatch(r"(?:[\w-]+/){4}[\w-]+", ref):
        raise ValueError("Unsafe answer reference")
    return ref


def eligible(doc: Row) -> bool:
    return (
        doc["resource_type"] in PAPERS.values()
        and doc["matched"]["version"] in ("final", "revised")
        and doc["verification_status"] != "needs_review"
        and all(s["version"] == doc["matched"]["version"] for s in doc["scopes"])
        and any(
            p["observed_sha256"] == doc["sha256"]
            and p["source_authority"] == "exam_authority"
            and p["ingestion_method"] == "fetch"
            for p in doc["provenance"]
        )
    )


def valid_release(root: Path, ref: str, data: Row) -> bool:
    """Fail closed when a catalog association, source bytes or review evidence changes."""
    try:
        event = data["history"][-1]
        catalog = SourceCatalog(root.parent / "output" / "source-catalog.sqlite", root, create=False)
        paper, doc = inspect_pair(catalog, data["paper_id"], event["document_id"], ref.split("/")[3])
        visible = {k: v for k, v in event["answers"].items() if k not in event["disputed"]}
        return bool(
            event["by"].strip()
            and eligible(doc)
            and doc["sha256"] == event["sha256"]
            and doc["matched"]["version"] == event["version"]
            and ref == data["ref"] == reference(paper, ref.split("/")[3])
            and data["answers"] == visible
            and any(
                edge["relationship"] == "answers_for" and edge["to_source_id"] == data["paper_id"]
                for edge in catalog.relationships_for(event["document_id"])
            )
        )
    except (KeyError, IndexError, TypeError, AttributeError, ValueError, OSError, sqlite3.Error):
        return False


def record(catalog: SourceCatalog, args: Namespace) -> None:
    if (args.action != "verify" and (args.answers or args.replaces)) or (args.action != "dispute" and args.dispute):
        raise ValueError("Use --answers and --replaces only with verify, and --dispute only with dispute")
    paper, doc = inspect_pair(catalog, args.paper_id, args.document_id, args.subject)
    ref = reference(paper, args.subject)
    version = doc["matched"]["version"]
    print(f"{doc['relative_path']} -> {paper['relative_path']} ({version or 'unknown'})")
    print(f"Key reference: {ref}")
    relation = "solutions_for" if doc["resource_type"] in SUPPORT else "answers_for"
    if args.action == "link":
        if not args.dry_run:
            catalog.add_relationship(args.document_id, args.paper_id, relation)
        print("Association only. No answers verified.")
        return
    if not eligible(doc):
        raise ValueError("Requires a final or revised answer from the exam authority")
    path = validate_relative_path(catalog.sources_root, answer_keys.key_path(Path(), ref))
    if not args.by or not args.by.strip():
        raise ValueError("Supply the human reviewer's name with --by")
    if args.action == "verify":
        answers = answer_keys.parse_checked(args.answers or "")
        print(f"Review these answers against the PDF: {answers}")
    elif not args.dispute or any(q < 1 for q in args.dispute):
        raise ValueError("Supply disputed question numbers with --dispute")
    if args.dry_run:
        return
    snapshot = path.read_bytes() if path.exists() else None
    if not sys.stdin.isatty() or input("After checking the PDF, type its document ID: ").strip() != args.document_id:
        raise ValueError("Interactive human confirmation required")
    path.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(str(path) + ".lock", timeout=5):
        paper, doc = inspect_pair(catalog, args.paper_id, args.document_id, args.subject)
        if not eligible(doc) or reference(paper, args.subject) != ref or doc["matched"]["version"] != version:
            raise ValueError("Source changed during review")
        if snapshot != (path.read_bytes() if path.exists() else None):
            raise ValueError("Another reviewer changed this key. Review again")
        old = read_json(path) if path.exists() else {}
        if snapshot is not None and (not old.get("history") or old.get("paper_id") != args.paper_id or old.get("ref") != ref):
            raise ValueError("Existing key belongs to another paper or is unmanaged")
        history = old.get("history", [])
        current = history[-1] if history else None
        if args.action == "dispute":
            if not current or current["document_id"] != args.document_id:
                raise ValueError("Disputes must identify the active document")
            answers = current["answers"]
            if any(str(q) not in answers for q in args.dispute):
                raise ValueError("Question missing from this key")
            disputed = sorted(set(current["disputed"]) | {str(q) for q in args.dispute})
        else:
            disputed = []
        event = {
            "document_id": args.document_id,
            "version": version,
            "answers": answers,
            "disputed": disputed,
            "by": args.by.strip(),
            "sha256": doc["sha256"],
        }
        if current and all(current[k] == v for k, v in event.items()):
            print("Already recorded")
            return
        if current and args.action == "verify":
            if args.replaces != current["document_id"] or (version != "revised" and current["document_id"] != args.document_id):
                raise ValueError("Conflicting key. Identify the active ID with --replaces and use a revised release")
            if current["document_id"] != args.document_id and any(h["document_id"] == args.document_id for h in history):
                raise ValueError("Cannot reactivate a superseded release")
        catalog.add_relationship(args.document_id, args.paper_id, relation)
        if current and current["document_id"] != args.document_id:
            catalog.add_relationship(args.document_id, current["document_id"], "supersedes")
        history.append(dict(event, at=now_iso()))
        atomic_write_json(
            path,
            {
                "source": doc["relative_path"],
                "ref": ref,
                "paper_id": args.paper_id,
                "history": history,
                "answers": {k: v for k, v in answers.items() if k not in disputed},
            },
        )
    print(f"Recorded {path}")


def run(root: Path, output: Path, args: Namespace) -> int:
    catalog = SourceCatalog(output / "source-catalog.sqlite", root, create=False)
    if args.action == "list":
        for item in catalog.query():
            if item["resource_type"] in SUPPORT | set(PAPERS) | set(PAPERS.values()):
                print(item["source_id"], item["resource_type"], item["version"] or "-", item["relative_path"])
                for edge in catalog.relationships_for(item["source_id"]):
                    if edge["from_source_id"] == item["source_id"]:
                        print("  ", edge["relationship"], edge["to_source_id"])
        return 0
    if not all((args.paper_id, args.document_id, args.subject)):
        raise ValueError("Supply --paper-id, --document-id and --subject")
    record(catalog, args)
    return 0
