"""Episode planning: order the series queue by syllabus weight and how often a topic appears in
previous papers (from the sources index), register episodes as `planned`, and research topics the
user's sources don't cover."""

from __future__ import annotations

import sys
from typing import Any

from vlp.config import Series
from vlp.research.local import book_dirs_checked, load_index, search_all, tokens


def paper_frequency(index: dict[str, Any] | None, words: list[str]) -> int:
    if not index:
        return 0
    want = {t for w in words for t in tokens(w)}
    count = 0
    for doc in index.get("documents", []):
        if doc.get("folder") != "previous-papers":
            continue
        for page in doc.get("pages", []):
            count += sum(1 for t in tokens(page.get("text", "")) if t in want)
    return count


def plan(series: Series) -> list[dict[str, Any]]:
    index = load_index(series.subject_dir)
    shared, warning = book_dirs_checked(series.subject_dir)
    if warning:
        from vlp.sources.boards import say

        say(warning, sys.stderr)  # cp1252-safe
    rows = []
    for pos, ep in enumerate(series.data["episodes"]):
        words = [ep.get("topic", ""), *ep.get("keywords", [])]
        hits = search_all(series.subject_dir, index, " ".join(words), shared=shared)
        rows.append({"id": ep["id"], "topic": ep.get("topic", ""), "weight": float(ep.get("weight", 0)),
                     "paper_mentions": paper_frequency(index, words), "local_hits": len(hits), "pos": pos,
                     "fixed": ep.get("order") is not None, "order": ep.get("order")})
    if series.data.get("order", "auto") == "auto":
        rows.sort(key=lambda r: (r["order"] if r["fixed"] else 1e9, -r["weight"], -r["paper_mentions"], r["pos"]))
    return rows
