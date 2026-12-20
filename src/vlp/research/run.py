"""Research a topic: local sources first, then the web if they don't cover it. Saves a cited note."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from vlp.research.local import LocalHit, book_dirs_checked, load_index, search_all
from vlp.research.providers import WebResult, web_search
from vlp.util import atomic_write_json, atomic_write_text, now_iso

DEFAULTS = {"providers": ["wikipedia", "duckduckgo", "brave"], "min_local_hits": 2, "min_local_score": 0.6,
            "web_results": 5}


def slugify(text: str) -> str:
    slug = re.sub(r"[^\w\u0900-\u097f]+", "-", text.lower(), flags=re.UNICODE).strip("-")
    return slug[:60] or "topic"


@dataclass
class Research:
    topic: str
    query: str
    created: str
    local: list[LocalHit] = field(default_factory=list)
    web: list[WebResult] = field(default_factory=list)
    web_used: bool = False
    notes: list[str] = field(default_factory=list)
    accessed: str = ""

    def to_json(self) -> dict[str, Any]:
        data = asdict(self)
        data["web_ids"] = [f"W{i}" for i in range(1, len(self.web) + 1)]
        data["status"] = "needs_review" if self.web or any(h.needs_review for h in self.local) else "local_only"
        return data


def research_dir(subject_dir: Path) -> Path:
    return subject_dir / "web-research"


def research_paths(subject_dir: Path, topic: str) -> tuple[Path, Path]:
    base = research_dir(subject_dir) / slugify(topic)
    return base.with_suffix(".md"), base.with_suffix(".json")


def run_research(topic: str, subject_dir: Path, *, keywords: list[str] | None = None, lang: str = "en",
                 cfg: dict[str, Any] | None = None, offline: bool = False, force_web: bool = False,
                 provider_registry: dict[str, Any] | None = None) -> tuple[Research, Path]:
    cfg = {**DEFAULTS, **(cfg or {})}
    query = " ".join([topic, *(keywords or [])])
    res = Research(topic=topic, query=query, created=now_iso())
    index = load_index(subject_dir)
    shared, warning = book_dirs_checked(subject_dir)
    if warning:
        res.notes.append(warning)
    if index is None:
        res.notes.append(f"no index at {subject_dir / 'index.json'} (run `vlp sources index`)")
    if index is not None or shared:
        res.local = search_all(subject_dir, index, query, shared=shared)
        for i, hit in enumerate(res.local, 1):
            if hit.needs_review:
                res.notes.append(f"L{i}: uncertain extraction. Check the source page before using this text.")
    covered = (len(res.local) >= cfg["min_local_hits"]
               and bool(res.local) and res.local[0].score >= cfg["min_local_score"])
    if (force_web or not covered) and not offline:
        res.web_used = True
        res.accessed = now_iso()
        res.web, notes = web_search(query, list(cfg["providers"]), lang=lang, limit=int(cfg["web_results"]),
                                    registry=provider_registry)
        res.notes += notes
    elif not covered:
        res.notes.append("local sources do not cover this topic and --offline was given: no web search done")
    md, js = research_paths(subject_dir, topic)
    atomic_write_json(js, res.to_json())
    atomic_write_text(md, render_md(res))
    return res, md


def agent_request(topic: str, subject_dir: Path, keywords: list[str] | None = None) -> Path:
    """For agents with their own web tool: a file describing exactly what to search and how to record it."""
    md, _ = research_paths(subject_dir, topic)
    req = md.with_name(md.stem + ".request.md")
    atomic_write_text(req, f"""# Research request: {topic}

Search the web for: {' '.join([topic, *(keywords or [])])}

Write your findings to `{md.name}` in this folder using the same format `vlp research` uses:
one `### W<n> <title>` block per source with `- URL:`, `- Accessed:` (ISO date with timezone),
`- Provider: agent` and `- Snippet:` lines, quoting only what the source says.
Then run `vlp research --series <series> <episode> --import <path to {md.name}>` so it is recorded
as needs_review, and put `"meta": {{"research": "<that path>"}}` in the lesson. Cite findings per slide with
`"research_refs": ["W1"]`. Never invent answers; an official answer key in answer-keys/ wins over any website.
""")
    return req


def import_agent_md(md: Path, topic: str) -> Research:
    """Parse an agent-written research note into the JSON sidecar (all web facts needs_review)."""
    text = md.read_text(encoding="utf-8")
    res = Research(topic=topic, query=topic, created=now_iso(), web_used=True, accessed=now_iso())
    for block in re.split(r"(?m)^### ", text)[1:]:
        title = block.splitlines()[0].split(" ", 1)[-1].strip()
        url = re.search(r"- URL:\s*(\S+)", block)
        snippet = re.search(r"- Snippet:\s*(.+)", block)
        if url:
            res.web.append(WebResult(title, url.group(1), snippet.group(1).strip() if snippet else "", "agent"))
    atomic_write_json(md.with_suffix(".json"), res.to_json())
    return res


def render_md(res: Research) -> str:
    local_status = "needs_review (uncertain extraction)" if any(h.needs_review for h in res.local) else "local sources only"
    lines = [f"# Research: {res.topic}", "",
             f"- Query: `{res.query}`", f"- Created: {res.created}",
             f"- Status: {'needs_review (contains web findings)' if res.web else local_status}", "",
             "Rules: official answer keys win over everything here. Web findings are leads, not facts:",
             "a human must check each one before an episode that uses it can be approved.", "",
             "## Local sources (your own material)", ""]
    if res.local:
        for i, h in enumerate(res.local, 1):
            page = f" p.{h.page}" if h.page is not None else ""
            lines.append(f"- **L{i}** `{h.path}`{page} ({h.folder}, score {h.score}): {h.snippet}")
    else:
        lines.append("- (no matching local material)")
    lines += ["", "## Web findings (needs_review)", ""]
    if res.web:
        for i, w in enumerate(res.web, 1):
            lines += [f"### W{i} {w.title}", f"- URL: {w.url}", f"- Accessed: {res.accessed}",
                      f"- Provider: {w.provider}", f"- Snippet: {w.snippet}", ""]
    else:
        lines.append("- (web not searched or nothing found)")
    if res.notes:
        lines += ["", "## Notes", ""] + [f"- {n}" for n in res.notes]
    return "\n".join(lines) + "\n"
