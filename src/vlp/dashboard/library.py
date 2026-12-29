"""Read-only resource library joining catalog scopes, local indexes, uploads and Fetch evidence."""

from __future__ import annotations

import re
import time
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any

from vlp.config import Project
from vlp.dashboard.source_jobs import SourceError, SourceStore, public_source, source_mapping
from vlp.sources.fetch import FetchResult, Run
from vlp.sources.ingest import detect_medium, detect_set, detect_year
from vlp.sources.source_catalog import SourceCatalog
from vlp.sources.source_destinations import SUBJECT_KINDS, validate_relative_path
from vlp.sources.sources import index_home
from vlp.util import read_json, sha256_bytes, sha256_file

Row = dict[str, Any]
SCOPE = ("exam", "level", "stage", "paper", "subject", "medium", "exam_year", "academic_year", "set_id", "resource_type")
STATUS = ("verification_status", "classification_status", "indexing_status")
CHANNEL = ("source_authority", "ingestion_method")
VIEWS = {"all", "visual", "missing", "review", "history", *SUBJECT_KINDS}
ACTIVE = {"processing", "queued", "pending", "downloaded"}
DEFAULT_PAGE_SIZE = 10
_INVENTORY_TTL_SECONDS = 15.0
_INVENTORY_CACHE: dict[tuple[Path, int, int], tuple[float, list[Row]]] = {}


def _stat_mtime_ns(path: Path) -> int:
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return 0


@lru_cache(maxsize=1024)
def _digest(path: Path, stamp: int, size: int, inode: int) -> str:
    return sha256_file(path)


def fingerprint(path: Path) -> str:
    info = path.stat()
    return _digest(path, info.st_mtime_ns, info.st_size, info.st_ino)


@lru_cache(maxsize=64)
def _index(path: Path, stamp: int, size: int) -> dict[str, Row]:
    """Retain only display metadata, never the textbook text."""
    result = {}
    for doc in read_json(path)["documents"]:
        pages = doc.get("pages", [])
        visuals = [
            {"page": p["pdf_page"], "kind": a["kind"], "path": a["path"], "sha256": a["sha256"]}
            for p in pages
            for a in p.get("assets", [])
            if a.get("page_id") == p.get("page_id")
        ]
        result[doc["path"]] = {
            "digest": doc.get("sha256"),
            "pages": len(pages),
            "review_pages": doc.get("review_pages", 0),
            "assets": visuals,
        }
    return result


def indexed(root: Path, path: Path, digest: str | None) -> Row:
    try:
        owner = index_home(root, path)
        file = validate_relative_path(root, owner.relative_to(root) / "index.json")
        stat = file.stat()
        doc = _index(file, stat.st_mtime_ns, stat.st_size).get(path.relative_to(owner).as_posix())
        if doc and (digest is None or doc["digest"] == digest):
            return doc
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        pass
    return {}


def _scope(data: Row) -> Row:
    return {key: str(data[key]) for key in SCOPE if data.get(key)}


def _local(root: Path, taken: set[str]) -> list[Row]:
    """Include legacy folders and flat board books even before catalog migration."""
    rows = []
    for file in root.rglob("*"):
        if file.suffix.lower() != ".pdf":
            continue
        rel = file.relative_to(root)
        parts = rel.parts
        if (
            rel.as_posix() in taken
            or len(parts) < 4
            or parts[0] == "inbox"
            or any(p.startswith(".") or p == "web-research" for p in parts)
        ):
            continue
        if parts[0] == "boards" and len(parts) == 6:
            scope = dict(exam=parts[1], level=parts[2], medium=parts[3], subject=parts[4], resource_type="books")
        elif parts[0] != "boards" and len(parts) >= 5:
            pos = 3 if parts[3] in SUBJECT_KINDS else 4
            if parts[pos] not in SUBJECT_KINDS:
                continue
            scope = dict(exam=parts[0], level=parts[1], paper=parts[2], resource_type=parts[pos])
            if pos == 4:
                scope["subject"] = parts[3]
            for component in parts[pos + 1 : -1]:
                key, _, value = component.partition("-")
                if key in ("medium", "year", "set"):
                    scope[{"year": "exam_year", "set": "set_id"}.get(key, key)] = value
            if "exam_year" not in scope and (yr := detect_year(file.stem)):
                scope["exam_year"] = str(yr)
            if "set_id" not in scope and (st := detect_set(file.stem)):
                scope["set_id"] = st
            if "medium" not in scope:
                med = detect_medium(file.stem)
                if not med:
                    hit = re.search(r"(?:^|[\s_-])(marathi|english|hindi|urdu)(?:$|[\s_-])", file.stem.casefold())
                    med = hit.group(1) if hit else None
                if med:
                    scope["medium"] = med
        else:
            continue
        try:
            if not validate_relative_path(root, rel).is_file():
                continue
        except (ValueError, OSError):
            continue
        rows.append(
            dict(
                source_id="local-" + sha256_bytes(rel.as_posix().encode()),
                relative_path=rel.as_posix(),
                sha256=None,
                scopes=[scope],
                original_filename=file.name,
                resource_type=scope["resource_type"],
                ingestion_method="local",
                classification_status="classified",
                verification_status="unverified",
            )
        )
    return rows


def _resource(root: Path, item: Row, *, verify_digest: bool = False) -> Row:
    path = item["relative_path"]
    digest = item["sha256"]
    doc: Row = {}
    state = "missing"
    try:
        file = validate_relative_path(root, path)
        if file.suffix.lower() == ".pdf" and file.is_file():
            if digest is None:
                if verify_digest:
                    digest = fingerprint(file)
                doc = indexed(root, file, digest)
                state = "ready" if doc else "pending"
            elif verify_digest:
                state = "changed" if fingerprint(file) != digest else "pending"
                if state == "pending":
                    doc = indexed(root, file, digest)
                    if item.get("indexing_status") == "failed":
                        state = "failed"
                    elif doc:
                        state = "ready"
            else:
                doc = indexed(root, file, digest)
                if item.get("indexing_status") == "failed":
                    state = "failed"
                elif doc:
                    state = "ready"
                else:
                    state = "pending"
    except (OSError, ValueError):
        state = "unavailable"
    classification = item["classification_status"]
    verification = item["verification_status"]
    if state == "ready" and (
        classification != "classified"
        or verification in {"needs_review", "rejected"}
        or doc.get("review_pages")
        or (item["resource_type"] in {"answer-keys", "practice-answers", "marking-schemes"} and verification != "verified")
    ):
        state = "review"
    channels = [{k: p.get(k) for k in CHANNEL} for p in item.get("provenance") or [item]]
    return dict(
        id=item["source_id"],
        name=item["original_filename"],
        path=path,
        digest=digest,
        scopes=[_scope(s) for s in item["scopes"]],
        channels=channels,
        status=state,
        kind=item["resource_type"],
        version=item.get("version"),
        created=item.get("created_utc", ""),
        verification_status=verification,
        classification_status=classification,
        indexing_status="stale"
        if state in ("changed", "missing")
        else "failed"
        if state == "failed"
        else "indexed"
        if doc
        else "pending",
        pages=doc.get("pages"),
        review_pages=doc.get("review_pages", 0),
        preview=state not in {"changed", "missing", "unavailable"},
        assets=doc.get("assets", []),
    )


def inventory(project: Project, *, verify_digest: bool = False) -> list[Row]:
    root = project.root / "sources"
    catalog_path = project.output_dir / "source-catalog.sqlite"
    store_path = project.output_dir / "dashboard-sources.sqlite"
    cache_key = (project.root.resolve(), _stat_mtime_ns(catalog_path), _stat_mtime_ns(store_path))
    now = time.monotonic()
    if not verify_digest:
        cached = _INVENTORY_CACHE.get(cache_key)
        if cached and (now - cached[0]) < _INVENTORY_TTL_SECONDS:
            return cached[1]
    catalog = SourceCatalog(catalog_path, root, create=False)
    items = catalog.query()
    items.extend(_local(root, {i["relative_path"] for i in items}))
    records = {item["source_id"]: _resource(root, item, verify_digest=verify_digest) for item in items}
    by_digest = {row["digest"]: row for row in records.values() if row["digest"]}
    for job in SourceStore(store_path, create=False).list():
        if job["status"] == "cancelled":
            continue
        info = public_source(job)
        row = records.get(info["source_id"]) or by_digest.get(job["sha256"])
        if row and job["status"] in ("ready", "duplicate"):
            if not any(c["ingestion_method"] == "dashboard_upload" for c in row["channels"]):
                row["channels"].append(dict(ingestion_method="dashboard_upload", source_authority="user_upload"))
            continue
        staged = job["relative_path"].startswith("sources/inbox/dashboard/")
        if not row or staged:
            cls = info["classification"]
            scope = {**cls, "level": cls.get("class"), "resource_type": job["kind"], "exam_year": cls.get("year")}
            for key, value in zip(("exam", "level", "paper", "subject"), job["source_ref"].split("/"), strict=False):
                if not scope.get(key):
                    scope[key] = value
            scopes = [_scope(dict(scope, subject=s)) for s in cls.get("subjects") or [scope.get("subject")]]
            path = job["relative_path"].removeprefix("sources/")
            row = dict(
                id="job-" + job["id"],
                name=job["filename"],
                path=path,
                kind=job["kind"],
                digest=job["sha256"],
                pages=job["pages"],
                created=job["created_utc"],
                scopes=scopes,
                assets=[],
                preview=staged,
                channels=[dict(ingestion_method="dashboard_upload", source_authority="user_upload")],
                verification_status="unverified",
                classification_status="staged",
                indexing_status="pending",
            )
            records[row["id"]] = row
        row.update(
            status=job["status"],
            job=job["id"],
            series=job["series"],
            error=job["error_code"],
            retries=info["retry_count"],
            batch=info["batch_id"],
            proposed=info["proposed_path"],
            editable=staged and job["status"] in ("uploaded", "failed"),
        )
    result = list(records.values())
    if not verify_digest:
        _INVENTORY_CACHE[cache_key] = (now, result)
    return result


def _matches(options: list[Row], keys: tuple[str, ...], filters: Row) -> bool:
    return any(all(not filters.get(k) or str(option.get(k, "")) == filters[k] for k in keys) for option in options)


def activity(root: Path, records: list[Row]) -> tuple[list[Row], list[Row]]:
    history = []
    gaps: dict[tuple[Any, ...], Row] = {}
    for file in (root / "inbox").glob("fetch-*/run.json"):
        try:
            run = Run.from_json(read_json(validate_relative_path(root, file.relative_to(root))))
            if not re.fullmatch(r"[\w-]+", run.run_id) or file.parent.name != "fetch-" + run.run_id:
                continue
            remaining = FetchResult(run, run.gaps, False).missing_targets()
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        scope = dict(exam=run.scope.exam, level=run.scope.klass, medium=run.scope.medium)
        counts = Counter(i.status for i in run.items)
        total = len(run.items)
        done = total - counts["pending"] - counts["downloaded"]
        history.append(
            dict(
                id=run.run_id,
                name=run.run_id,
                kind="fetch",
                created=run.created,
                scopes=[scope],
                channels=[dict(ingestion_method="fetch")],
                counts=dict(counts),
                done=done,
                total=total,
                status="pending" if done < total else "failed" if counts["failed"] else "recorded",
                path=file.relative_to(root).as_posix(),
                assets=[],
            )
        )
        for target in remaining:
            if run.scope.fetch_all or target.evidence == "fetch_all":
                continue
            match = _scope(
                dict(
                    scope,
                    paper=target.paper,
                    subject=target.subject,
                    exam_year=target.year,
                    set_id=target.set_id,
                    resource_type=target.kind,
                )
            )
            if any(
                row["status"] not in ("missing", "changed", "uploaded", "unavailable", "queued", "processing")
                and row["classification_status"] == "classified"
                and _matches(row["scopes"], SCOPE, match)
                for row in records
            ):
                continue
            key = tuple(sorted(match.items()))
            gaps[key] = dict(
                id="gap-" + sha256_bytes(str(key).encode()),
                name=target.label(),
                kind=target.kind,
                status="gap",
                created=run.created,
                scopes=[match],
                channels=[dict(ingestion_method="fetch")],
                path=file.relative_to(root).as_posix(),
                assets=[],
            )
    return history, list(gaps.values())


def library(project: Project, query: dict[str, list[str]]) -> Row:
    params = {k: v[0] for k, v in query.items()}
    view = params.get("view", "all")
    size = int(params.get("size", str(DEFAULT_PAGE_SIZE)))
    page = int(params.get("page", "1"))
    sort = params.get("sort", "name")
    if not 1 <= size <= 100 or page < 1 or view not in VIEWS or sort not in ("name", "newest", "status", "kind"):
        raise ValueError("Invalid query")
    records = inventory(project)
    history, gaps = activity(project.root / "sources", records)
    counts = Counter(row["status"] for row in records)
    rows = records
    if view == "history":
        rows = history
    elif view == "missing":
        rows = [r for r in records if r["status"] == "missing"] + gaps
    elif view == "visual":
        rows = [r for r in records if r["assets"]]
    elif view == "review":
        rows = [
            r for r in records
            if r["status"] in {"failed", "changed", "uploaded", "review", "unavailable"}
            or r["assets"]
            or r.get("verification_status") in {"needs_review", "rejected"}
            or r.get("classification_status") in {"ambiguous", "conflict"}
            or (
                r.get("kind") in {"answer-keys", "practice-answers", "marking-schemes"}
                and r.get("verification_status") != "verified"
            )
        ]
    elif view != "all":
        rows = [r for r in records if any(s.get("resource_type") == view for s in r["scopes"])]
    facets = {
        k: sorted(
            {
                str(opt[k])
                for row in records + gaps + history
                for opt in (row["scopes"] if k in SCOPE else row["channels"] if k in CHANNEL else [row])
                if opt.get(k)
            }
        )
        for k in (*SCOPE, *STATUS, *CHANNEL)
    }
    q = params.get("q", "").casefold().strip()
    rows = [
        r
        for r in rows
        if _matches(r["scopes"], SCOPE, params)
        and _matches(r["channels"], CHANNEL, params)
        and _matches([r], STATUS, params)
        and q
        in " ".join(
            [r["name"], r["path"], r["id"], r["kind"], r["status"], *(str(v) for s in r["scopes"] for v in s.values())]
        ).casefold()
    ]
    rows.sort(
        key=lambda r: (str(r.get("created") or "") if sort == "newest" else str(r.get(sort) or "").casefold(), r["id"]),
        reverse=sort == "newest",
    )
    page = min(page, max(1, (len(rows) + size - 1) // size))
    result = []
    root = project.root / "sources"
    for row in rows[(page - 1) * size : page * size]:
        verified_row = row
        if row.get("digest") is None and row.get("preview") and not row.get("job") and row.get("kind") != "fetch":
            item = {
                "source_id": row["id"],
                "relative_path": row["path"],
                "sha256": None,
                "scopes": row["scopes"],
                "original_filename": row["name"],
                "resource_type": row["kind"],
                "verification_status": row.get("verification_status", "unverified"),
                "classification_status": row.get("classification_status", "classified"),
                "indexing_status": row.get("indexing_status", "pending"),
                "provenance": row.get("channels"),
            }
            verified_row = _resource(root, item, verify_digest=True)
        result.append({
            **{k: v for k, v in verified_row.items() if k not in {"assets", "digest"}},
            "visuals": len(verified_row["assets"]),
        })
    series = []
    for file in sorted((project.root / "content/series").glob("*.yaml")):
        try:
            source_mapping(project, file.stem)
        except SourceError:
            continue
        series.append(file.stem)
    return dict(
        series=series,
        items=result,
        total=len(rows),
        page=page,
        size=size,
        facets=facets,
        known=len(records),
        ready=counts["ready"],
        missing=counts["missing"] + len(gaps),
        failed=counts["failed"],
        uploads=dict(Counter(row["status"] for row in records if row.get("job"))),
        runs=[{"id":r["id"],"done":r["done"],"total":r["total"]} for r in history if r["status"]=="pending"],
        active=any(r["status"] in ACTIVE for r in records if r.get("job")) or any(r["status"] == "pending" for r in history),
    )


def preview(project: Project, query: dict[str, list[str]]) -> bytes:
    import pymupdf

    sid = query.get("id", [""])[0]
    number = int(query.get("page", ["1"])[0])
    asset = int(query.get("asset", ["0"])[0])
    root = project.root / "sources"
    row = next((r for r in inventory(project) if r["id"] == sid and r["preview"]), None)
    if not row or number < 1 or asset < 0:
        raise ValueError("Unknown resource")
    path = validate_relative_path(root, row["path"])
    if path.suffix.lower() != ".pdf" or (row["digest"] is not None and sha256_file(path) != row["digest"]):
        raise ValueError("Changed source")
    if asset:
        item = row["assets"][asset - 1]
        owner = index_home(root, path)
        rel = Path(item["path"])
        if rel.parts[0] != ".vlp-pages" or rel.suffix != ".png":
            raise ValueError("Invalid asset")
        data = validate_relative_path(owner, rel).read_bytes()
        if sha256_bytes(data) != item["sha256"] or not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("Changed asset")
        return data
    with pymupdf.open(path) as doc:
        if doc.needs_pass or number > doc.page_count:
            raise ValueError("Unknown page")
        p = doc[number - 1]
        zoom = min(2, 1400 / max(1, p.rect.width, p.rect.height))
        return bytes(p.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom)).tobytes("png"))
