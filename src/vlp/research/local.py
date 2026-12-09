"""Search the user's own sources (syllabus, books, previous papers, answer keys, notes)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from vlp.util import read_json

WORD = re.compile(r"[\w\u0900-\u097f]+", re.UNICODE)
FOLDER_WEIGHT = {"answer-keys": 3.0, "syllabus": 2.0, "previous-papers": 2.0, "books": 1.5,
                 "practice-papers": 1.2, "notes": 1.0}


@dataclass
class LocalHit:
    path: str
    folder: str
    page: int | None
    score: float
    snippet: str


def tokens(text: str) -> list[str]:
    return [t.lower() for t in WORD.findall(text) if len(t) > 1]


def search_index(index: dict[str, Any], query: str, limit: int = 8) -> list[LocalHit]:
    q = set(tokens(query))
    if not q:
        return []
    hits: list[LocalHit] = []
    for doc in index.get("documents", []):
        weight = FOLDER_WEIGHT.get(doc.get("folder", ""), 1.0)
        for page in doc.get("pages", []):
            text = page.get("text", "")
            words = tokens(text)
            if not words:
                continue
            matched = q & set(words)
            if not matched:
                continue
            score = weight * (len(matched) / len(q)) * (1 + min(5, sum(words.count(w) for w in matched)) / 10)
            hits.append(LocalHit(doc["path"], doc.get("folder", ""), page.get("page"), round(score, 3),
                                 _snippet(text, matched)))
    hits.sort(key=lambda h: -h.score)
    return hits[:limit]


def _snippet(text: str, matched: set[str], width: int = 220) -> str:
    low = text.lower()
    pos = min((low.find(w) for w in matched if low.find(w) >= 0), default=0)
    start = max(0, pos - width // 3)
    return " ".join(text[start:start + width].split())


def load_index(subject_dir: Path) -> dict[str, Any] | None:
    path = subject_dir / "index.json"
    return read_json(path) if path.is_file() else None
