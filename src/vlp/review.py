"""Automated review: structure, answer keys, research citations, glyphs. Produces needs_review items.

needs_review kinds (each blocks approval until a named human signs it off):
  answer_unverified       question cites a past paper but its key/question isn't in sources
  original_question       no official key can exist (model- or person-written question)
  web_fact                a slide cites a web finding (W1, W2, ...)
  web_research_consulted  the lesson used web research but cites none of it explicitly
  llm_script              the script was written by a language model
Hard errors (fix the lesson, no sign-off possible): structure errors, an answer that contradicts the
official key, missing glyphs, unknown research ids.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from vlp import lesson as lesson_mod
from vlp.answer_keys import check_slide
from vlp.lesson import Lesson
from vlp.qa import lesson_glyph_problems
from vlp.render.text import FontBook
from vlp.util import read_json, sha256_json


@dataclass
class ReviewResult:
    errors: list[str] = field(default_factory=list)
    items: list[dict[str, Any]] = field(default_factory=list)
    verified: list[str] = field(default_factory=list)


def _item(kind: str, ident: str, detail: str, content: Any) -> dict[str, Any]:
    return {"id": ident, "kind": kind, "detail": detail, "fingerprint": sha256_json([kind, detail, content])[:16],
            "signed_off": None}


def _research(lesson: Lesson, root: Path) -> dict[str, Any] | None:
    ref = (lesson.data.get("meta") or {}).get("research")
    if not ref:
        return None
    path = Path(ref)
    path = path if path.is_absolute() else root / path
    js = path.with_suffix(".json")
    return read_json(js) if js.is_file() else {"_missing": str(js)}


def review(lesson: Lesson, style: dict[str, Any], sources_root: Path, theme: str, project_root: Path) -> ReviewResult:
    res = ReviewResult()
    res.errors += lesson_mod.validate(lesson, style.get("speech_rules", {}), style["voices"], style)
    if res.errors:
        return res
    for i, slide in lesson.questions():
        check = check_slide(sources_root, slide)
        sid = f"s{i}"
        if check.status == "match":
            res.verified.append(f"slide {i}: {check.detail}")
        elif check.status == "mismatch":
            res.errors.append(f"slide {i}: answer contradicts the official key ({check.detail}). Keys win: fix the lesson.")
        elif check.status in ("no_key", "no_question"):
            res.items.append(_item("answer_unverified", f"{sid}-answer", f"slide {i}: {check.detail}", slide))
        else:
            res.items.append(_item("original_question", f"{sid}-original",
                                   f"slide {i}: original question, answer ({slide.get('answer')}) not from an official key",
                                   slide))
    research = _research(lesson, project_root)
    web_ids = set((research or {}).get("web_ids", []))
    web = {f"W{n}": w for n, w in enumerate((research or {}).get("web", []), 1)}
    cited = set()
    for i, slide in enumerate(lesson.slides, 1):
        for ref in slide.get("research_refs", []):
            if ref.startswith("W"):
                if ref not in web_ids:
                    res.errors.append(f"slide {i}: research ref {ref} not found in the research note")
                    continue
                cited.add(ref)
                w = web[ref]
                res.items.append(_item("web_fact", f"s{i}-{ref}", f"slide {i} uses {ref}: {w['title']} <{w['url']}>",
                                       slide))
    if research and research.get("_missing"):
        res.errors.append(f"research note sidecar not found: {research['_missing']}")
    elif web_ids and not cited:
        res.items.append(_item("web_research_consulted", "research", "web research was consulted for this lesson; "
                               "check nothing unverified slipped in", sorted(web_ids)))
    by = (lesson.data.get("meta") or {}).get("generated_by", "manual")
    if by not in ("manual", "human"):
        res.items.append(_item("llm_script", "llm-script", f"script written by {by}; check every fact and answer",
                               lesson.sha256()))
    book = FontBook(style, theme)
    for ch, where in lesson_glyph_problems(lesson, book).items():
        res.errors.append(f"character {ch!r} (U+{ord(ch):04X}) has no glyph in any bundled font and no drawn "
                          f"fallback; used at {', '.join(where[:3])}")
    return res
