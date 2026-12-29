"""Record measured line geometry and attributable book metadata only."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from vlp import __version__
from vlp.figures.figures import crop_hash, safe_path
from vlp.sources.pdf_lines import Line
from vlp.util import read_json

BOOK_FIELDS = ("book_title", "publisher", "subject", "class", "edition", "source_url")


def metadata(root: Path, path: Path, digest: str) -> dict[str, str | None]:
    values: dict[str, str | None] = dict.fromkeys(BOOK_FIELDS)
    for folder in path.parents:
        for name in ("index.json", "provenance.jsonl"):
            file = folder / name
            if not file.is_file() or file.is_symlink():
                continue
            safe_path(root, file.relative_to(root).as_posix())
            rows = []
            if name == "index.json":
                index = read_json(file)
                if isinstance(index, dict) and isinstance(index.get("documents"), list):
                    rows = index["documents"]
            else:
                for line in file.read_text(encoding="utf8").splitlines():
                    try:
                        rows.append(json.loads(line))
                    except ValueError:
                        continue
            for row in reversed(rows):
                if not isinstance(row, dict) or row.get("sha256") != digest:
                    continue
                relative = row.get("path") or row.get("filename") or row.get("destination")
                if relative and (root if row.get("destination") else folder) / relative != path:
                    continue
                if row.get("decision") == "conflict" or row.get("status") == "conflict":
                    continue
                for key in BOOK_FIELDS:
                    alias = {"book_title": "title", "source_url": "url"}.get(key, key)
                    value = row.get(key) or row.get(alias)
                    if not values[key] and isinstance(value, str) and value.strip():
                        values[key] = value
        if folder == root:
            break
    return values


def line_records(lines: list[Line], pix: Any, trim: tuple[int, int, int, int], record: dict[str, Any]) -> list[dict[str, Any]]:
    """Use the raster's rounded origin, not the fractional requested clip origin."""
    import pymupdf

    scale = record["dpi"] / 72
    width, height = record["final_size"]
    pad = record["padding"]
    result: list[dict[str, Any]] = []
    for line in lines:
        rect = (line.rect * scale - (pix.x, pix.y, pix.x, pix.y)) & pymupdf.Rect(trim)
        if rect.is_empty:
            continue
        box = [(v - trim[i % 2] + pad) / (height if i % 2 else width) for i, v in enumerate(rect)]
        result.append(
            dict(
                id=f"line-{len(result) + 1:02d}",
                text=line.text,
                box=box,
                height_px=rect.height,
                font_size_pt=line.font,
                confidence=line.confidence,
            )
        )
    return result


def complete(record: dict[str, Any], d: dict[str, Any], root: Path, path: Path) -> None:
    record.update(
        created_at=datetime.now(UTC).isoformat(),
        vlp_version=__version__,
        extracted_text="\n".join(line["text"] for line in record["lines"]),
        **{key: d.get(key) for key in ("printed_page", "anchor_from", "anchor_to", "occurrence")},
        **metadata(root, path, record["source_sha256"]),
    )
    record["crop_params_hash"] = crop_hash(d, record)
