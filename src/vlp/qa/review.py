"""Automated review: structure, answer keys, research citations, glyphs. Produces needs_review items.

needs_review kinds (each blocks approval until a named human signs it off):
  answer_unverified       question cites a past paper but its key/question isn't in sources
  original_question       no official key can exist (model- or person-written question)
  web_fact                a slide cites a web finding (W1, W2, ...)
  web_research_consulted  the lesson used web research but cites none of it explicitly
  figure                 check this placement and reuse terms even after asset verification
  llm_script              the script was written by a language model
  template_script         check supplied records, printed option order and narration
Hard errors (fix the lesson, no sign-off possible): structure errors, an answer that contradicts the
official key, missing glyphs, unknown research ids.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from vlp.delivery import publish
from vlp.figures import figure_quality, figures, verification
from vlp.lessons import lesson as lesson_mod
from vlp.lessons.lesson import Lesson
from vlp.qa.qa import lesson_glyph_problems
from vlp.render.text import FontBook
from vlp.sources.answer_keys import check_slide
from vlp.util import read_json, sha256_file, sha256_json


@dataclass
class ReviewResult:
    errors: list[str] = field(default_factory=list)
    items: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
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


def review(lesson: Lesson, style: dict[str, Any], sources_root: Path, theme: str, project_root: Path, *,
           series: dict[str, Any] | None = None) -> ReviewResult:
    res = ReviewResult()
    res.errors += lesson_mod.validate(lesson, style.get("speech_rules", {}), style["voices"], style, theme=theme)
    if res.errors:
        return res
    res.warnings.extend(figure_quality.describe(w) for w in figure_quality.advisories(lesson, style, theme, sources_root))
    res.items.extend(figure_items(lesson, sources_root, publish.licence(series or {})))
    ev_items, ev_warnings = evidence_items(lesson)
    res.items.extend(ev_items)
    res.warnings.extend(ev_warnings)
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
    if by == "template":
        res.items.append(_item("template_script", "template-script",
                               "check supplied text, printed option order and narration against the sources",
                               lesson.sha256()))
    elif by == "exam_prep":
        qg = (lesson.data.get("meta") or {}).get("quality_gate") or {}
        qg_warnings = qg.get("warnings") if isinstance(qg, dict) else []
        detail = "check generated exam-prep outline, source provenance and MCQ answers against the textbook"
        if isinstance(qg_warnings, list) and qg_warnings:
            detail += f" ({len(qg_warnings)} outline warning(s))"
        res.items.append(_item("exam_prep_script", "exam-prep-script", detail, lesson.sha256()))
    elif by not in ("manual", "human"):
        res.items.append(_item("llm_script", "llm-script", f"script written by {by}; check every fact and answer",
                               lesson.sha256()))
    book = FontBook(style, theme)
    for ch, where in lesson_glyph_problems(lesson, book).items():
        codes = " ".join(f"U+{ord(c):04X}" for c in ch)
        res.errors.append(f"character {ch!r} ({codes}) has no glyph in any bundled font and no drawn "
                          f"fallback; used at {', '.join(where[:3])}")
    return res


def _figure_detail(lesson: Lesson, root: Path, slide: dict[str, Any], content: list[Any]) -> str:
    png = lesson.figure_path(slide)
    digest = sha256_file(png)
    content.append(digest)
    info, side_hash = verification.read_record(png.with_suffix(".provenance.json"))
    record, record_hash = verification.read_record(png.with_suffix(".verification.json"))
    content.extend([side_hash, record_hash])
    if not side_hash:
        return "no provenance, supply the source and reuse terms" + (" (orphan verification)" if record_hash else "")
    if not verification.valid_provenance(info):
        return "malformed provenance, inspect the source and crop again"
    source_type = info.get("source_type", "pdf")
    source = figures.source_path(root, info["source"], source_type)
    source_hash = sha256_file(source) if source.is_file() else None
    content.append(source_hash)
    location = f"PDF page {info['page']}" if source_type == "pdf" else "image source"
    detail = f"{info['source']} {location}"
    if info["png_sha256"] != digest or info["source_sha256"] != source_hash:
        return detail + ", stale provenance (PNG or source changed or missing)"
    if record_hash and not verification.valid_decision(record):
        return detail + ", malformed verification"
    directive = next((d for d in figures.proposals(lesson.path, root) if d["name"] == slide["figure"]), None)
    if not directive:
        if info.get("directive_id") or record_hash:
            return detail + ", stale provenance or verification (directive missing)"
        return detail + ", unverified direct crop"
    content.append(directive)
    evidence = verification.inspect(lesson.path, root, directive)
    if evidence.state != "cropped":
        return detail + ", stale provenance (check directive and extraction settings)"
    if evidence.verification == "verified":
        detail += f", verified by {record['by']}"
        if slide.get("id") != directive["slide"]:
            detail += f" for a different slide ({directive['slide']})"
        return detail
    return detail + ", " + evidence.verification


def figure_items(lesson: Lesson, root: Path, licence: str = "") -> list[dict[str, Any]]:
    items = []
    for number, slide in enumerate(lesson.slides, 1):
        if "figure" not in slide:
            continue
        key = f"id-{slide['id']}" if slide.get("id") else f"index-{number}"
        content = [slide]
        try:
            detail = _figure_detail(lesson, root, slide, content)
        except (ValueError, OSError) as exc:
            detail = f"malformed or inaccessible figure evidence ({exc})"
        text = (
            f"slide {number} ({slide['figure']}): {detail}. "
            "Confirm the crop matches THIS slide and the reuse terms cover this use."
        )
        text += " Attribution is not permission."
        if licence:
            text += f" Licence number: {licence}"
        items.append(_item("figure", f"figure-{key}", text, content))
    return items


def evidence_items(lesson: Lesson) -> tuple[list[dict[str, Any]], list[str]]:
    """Surface passage-evidence drafts, review blockers, and readability warnings in review output."""
    items: list[dict[str, Any]] = []
    warnings: list[str] = []
    for number, slide in enumerate(lesson.slides, 1):
        prov = slide.get("provenance")
        if not isinstance(prov, dict):
            continue
        key = f"id-{slide['id']}" if slide.get("id") else f"index-{number}"
        draft = prov.get("evidence_draft")
        if isinstance(draft, dict):
            raw_ids = draft.get("line_ids")
            line_ids = ", ".join(str(x) for x in raw_ids) if isinstance(raw_ids, list) else ""
            provider = str(draft.get("provider") or "ai")
            model = str(draft.get("model") or "")
            visual = str(draft.get("visual_type") or "")
            via = f"{provider} ({model})" if model else provider
            detail = f"slide {number}: AI-drafted passage evidence via {via}"
            if line_ids:
                detail += f" [{line_ids}]"
            if visual:
                detail += f", visual={visual}"
            detail += ". Confirm the selected lines justify the official answer."
            items.append(_item("evidence_draft", f"evidence-draft-{key}", detail, [slide, draft]))
        ev_review = prov.get("evidence_review")
        if isinstance(ev_review, str) and ev_review.strip():
            items.append(_item("evidence_review", f"evidence-review-{key}", f"slide {number}: {ev_review.strip()}", slide))
        readability = prov.get("evidence_readability")
        if isinstance(readability, str) and readability.strip():
            lowered = readability.lower()
            if "warning" in lowered or "target is" in lowered:
                warnings.append(f"slide {number}: {readability.strip()}")
    return items, warnings
