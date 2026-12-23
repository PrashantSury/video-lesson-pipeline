"""VLP 2.0 production adapter: bridges Sprint 14 content intelligence into production Lesson JSON.

Runs sprint14_pipeline.run_objective deterministically (local-only, no network, no paid AI) over the
extracted textbook outline, attaches schema-valid VLP 2.0 metadata (depth_profile, source_mode,
provenance_digest, pedagogy_stage, layout_family, visual_intent), adds contextual visual specs
(callout boxes, vocabulary card grids, worked-step diagrams), and replaces verbatim recap repetition
with synthesized key takeaways and an exam checklist.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from typing import Any

from vlp.depth_profiles import DEFAULT_DEPTH_PROFILE, normalize_depth_profile
from vlp.exam_outline import Outline
from vlp.lesson import PEDAGOGY_STAGES
from vlp.marathi_numbers import spell_digits
from vlp.sprint14_pipeline import ObjectiveOutcome, run_objective

log = logging.getLogger(__name__)

PIPELINE_VERSION_V2 = "v2"

_STAGE_LABELS: dict[str, dict[str, str]] = {
    "mr": {
        "hook": "सुरुवात",
        "concept": "मुख्य संकल्पना",
        "vocab": "शब्दार्थ कार्ड्स",
        "guided_application": "सोडवलेले उदाहरण",
        "misconception": "सावधान! चूक टाळा",
        "practice": "सराव प्रश्न",
        "recap": "मुख्य मुद्दे",
    },
    "en": {
        "hook": "Intro",
        "concept": "Core Concept",
        "vocab": "Vocabulary Cards",
        "guided_application": "Worked Example",
        "misconception": "Exam Trap",
        "practice": "Practice Quiz",
        "recap": "Key Takeaways",
    },
    "hi": {
        "hook": "परिचय",
        "concept": "मुख्य अवधारणा",
        "vocab": "शब्दार्थ कार्ड्स",
        "guided_application": "हल किया उदाहरण",
        "misconception": "सावधान! गलती से बचें",
        "practice": "अभ्यास प्रश्न",
        "recap": "मुख्य बिंदु",
    },
}

_CALLOUT_TITLES: dict[str, dict[str, str]] = {
    "mr": {
        "tip": "परीक्षेसाठी लक्षात ठेवा",
        "trap": "चूक टाळा",
        "checklist": "झटपट उजळणी",
    },
    "en": {
        "tip": "Exam Tip",
        "trap": "Common Mistake",
        "checklist": "Quick Checklist",
    },
    "hi": {
        "tip": "परीक्षा के लिए याद रखें",
        "trap": "गलती से बचें",
        "checklist": "त्वरित पुनरावृत्ति",
    },
}

_NUMBER_RE = re.compile(r"[0-9०-९]+")
_FRACTION_RE = re.compile(r"([0-9]+)\s*/\s*([0-9]+)")
_DEV_TO_ASCII = str.maketrans("०१२३४५६७८९", "0123456789")


def _lang_bucket(language: str) -> str:
    low = (language or "mr").strip().casefold()
    if low in ("mr", "marathi"):
        return "mr"
    if low in ("hi", "hindi"):
        return "hi"
    return "en"


def _stage_label(language: str, key: str) -> str:
    bucket = _lang_bucket(language)
    return _STAGE_LABELS[bucket].get(key, _STAGE_LABELS["en"].get(key, key))


def _callout_title(language: str, key: str) -> str:
    bucket = _lang_bucket(language)
    return _CALLOUT_TITLES[bucket].get(key, _CALLOUT_TITLES["en"].get(key, "Tip"))


def _spoken_safe(text: str, language: str) -> str:
    clean = " ".join(str(text).split()).strip()
    if _lang_bucket(language) == "mr":
        return spell_digits(clean)
    return clean


def _build_textbook_units(outline: Outline, subject: str) -> list[dict[str, Any]]:
    """Project extracted outline sections into Sprint 14 source_units."""
    units: list[dict[str, Any]] = []
    subj_low = subject.strip().casefold()
    is_math = any(k in subj_low for k in ("math", "गणित", "arith"))
    is_sci = any(k in subj_low for k in ("sci", "विज्ञान", "evs", "परिसर"))
    is_iq = any(k in subj_low for k in ("iq", "intel", "reason", "बुद्धिमत्ता"))

    unit_idx = 0
    for section in outline.sections:
        for item in section.items:
            for line in item.lines:
                txt = " ".join(str(line).split()).strip()
                if not txt:
                    continue
                unit_idx += 1
                if outline.poem and section.id in ("story_or_poem", "poem", "introduction"):
                    kind = "line"
                elif is_math or is_sci:
                    kind = "step" if section.id in ("worked_examples", "examples") else "concept"
                elif is_iq:
                    kind = "rule"
                else:
                    kind = "sentence"
                units.append({
                    "unit_id": f"u{unit_idx}",
                    "kind": kind,
                    "title": item.heading or section.id,
                    "text": txt,
                    "page_ref": str(getattr(item.source, "page", None) or getattr(item.source, "pdf_page", None) or "1"),
                })
                if len(units) >= 24:
                    return units
    if not units:
        units.append({
            "unit_id": "u1",
            "kind": "line" if outline.poem else ("concept" if is_math else "sentence"),
            "title": str(getattr(outline, "chapter_title", None) or getattr(outline, "title", None) or "chapter"),
            "text": str(getattr(outline, "chapter_title", None) or getattr(outline, "title", None) or "chapter content"),
            "page_ref": "1",
        })
    return units


def _run_sprint14(
    *,
    exam: str,
    class_: str,
    subject: str,
    language: str,
    canonical_title: str,
    pdf_checksum: str,
    outline: Outline,
    depth_profile: str,
    lesson_data: dict[str, Any],
) -> ObjectiveOutcome | None:
    """Execute Sprint 14 B1->B2/B3->B4 deterministically; return None only on unexpected failure."""
    units = _build_textbook_units(outline, subject)
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", f"{exam}-{class_}-{subject}".strip()).strip("-").upper() or "OBJ"
    objective = {
        "objective_id": f"{slug}-{pdf_checksum[:8]}",
        "exam_id": exam or "exam",
        "class_level": class_ or "4",
        "paper": "paper-1",
        "subject": subject or "Marathi",
        "medium": language or "mr",
        "topic_title": canonical_title or str(
            getattr(outline, "chapter_title", None) or getattr(outline, "title", None) or "Lesson"
        ),
    }
    syllabus = {
        "source_id": f"syl-{exam or 'default'}",
        "verified": True,
        "units": [{"unit_id": "sy-1", "title": canonical_title, "text": canonical_title}],
    }
    textbook_evidence = {
        "source_id": f"tb-{pdf_checksum[:12]}",
        "verified": True,
        "units": units,
    }
    try:
        return run_objective(
            objective,
            syllabus=syllabus,
            textbook=textbook_evidence,
            depth_profile=depth_profile,
            lesson=lesson_data,
        )
    except Exception as exc:  # pragma: no cover - defensive fallback
        log.warning("Sprint 14 run_objective fallback (%s): %s", type(exc).__name__, exc)
        return None


def _compute_provenance_digest(
    *,
    pdf_checksum: str,
    canonical_title: str,
    subject: str,
    language: str,
    depth_profile: str,
    source_mode: str,
    strategy_id: str,
) -> str:
    payload = {
        "pipeline_version": PIPELINE_VERSION_V2,
        "pdf_checksum": pdf_checksum,
        "canonical_title": canonical_title,
        "subject": subject,
        "language": language,
        "depth_profile": depth_profile,
        "source_mode": source_mode,
        "strategy_id": strategy_id,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _infer_diagram_spec(
    slide: dict[str, Any],
    *,
    subject: str,
    language: str,
) -> dict[str, Any] | None:
    """Build a Pillow-renderable diagram_spec when a slide carries numeric, fractional, or flow structure."""
    subj_low = subject.strip().casefold()
    is_math_or_iq = any(k in subj_low for k in ("math", "गणित", "iq", "intel", "reason", "बुद्धिमत्ता"))
    is_sci = any(k in subj_low for k in ("sci", "विज्ञान", "evs", "परिसर"))

    raw_texts: list[str] = [str(slide.get("heading") or "")]
    for row in slide.get("rows") or []:
        if isinstance(row, dict):
            raw_texts.append(str(row.get("t") or ""))
    for line in slide.get("body") or []:
        raw_texts.append(str(line))
    joined = " ".join(raw_texts)
    ascii_joined = joined.translate(_DEV_TO_ASCII)

    if is_math_or_iq:
        frac = _FRACTION_RE.search(ascii_joined)
        if frac:
            num, den = int(frac.group(1)), int(frac.group(2))
            if 1 <= num < den <= 12:
                return {
                    "kind": "fraction_bar",
                    "title": slide.get("heading") or ("अपूर्णांक" if _lang_bucket(language) == "mr" else "Fraction"),
                    "numerator": num,
                    "denominator": den,
                }

        nums = [int(n) for n in _NUMBER_RE.findall(ascii_joined) if n.isdigit()]
        large = [n for n in nums if 100 <= n <= 99999]
        if large:
            return {
                "kind": "place_value",
                "title": "स्थानिक किंमत" if _lang_bucket(language) == "mr" else "Place Value",
                "number": large[0],
                "language": _lang_bucket(language),
            }

        small = [n for n in nums if 0 <= n <= 100]
        if len(small) >= 2:
            lo = max(0, min(small[:3]) - 2)
            hi = max(lo + 5, max(small[:3]) + 2)
            return {
                "kind": "number_line",
                "title": "संख्यारेषा" if _lang_bucket(language) == "mr" else "Number Line",
                "min": lo,
                "max": hi,
                "highlight": sorted(set(small[:3])),
            }

    rows = slide.get("rows") or []
    if (is_sci or is_math_or_iq) and len(rows) >= 2 and not any(isinstance(r, dict) and r.get("pair") for r in rows):
        nodes = [str(r.get("t", "")).strip()[:28] for r in rows[:4] if isinstance(r, dict) and r.get("t")]
        if len(nodes) >= 2:
            return {
                "kind": "concept_flow",
                "title": "क्रमवार पायऱ्या" if _lang_bucket(language) == "mr" else "Step Flow",
                "nodes": nodes,
            }

    return None


def _build_callout_for_slide(
    slide: dict[str, Any],
    *,
    section_id: str,
    canonical_title: str,
    language: str,
    poem: bool,
) -> dict[str, str]:
    """Generate a concise, grounded callout card (Exam Tip / Common Mistake) for split-pane slides."""
    lang = _lang_bucket(language)
    if section_id in ("common_mistakes", "exam_trap"):
        body = (
            "प्रश्नातील मुख्य शब्द नीट वाचा आणि घाईत पर्याय निवडू नका."
            if lang == "mr"
            else "Read the keywords in the question carefully before picking an option."
        )
        return {"title": _callout_title(lang, "trap"), "body": body, "tone": "red"}

    if poem and section_id in ("story_or_poem", "poem"):
        body = (
            f"‘{canonical_title}’ कवितेतील भावार्थ, यमक शब्द आणि निसर्गवर्णन परीक्षेत विचारले जाते."
            if lang == "mr"
            else f"Focus on the central theme, imagery, and key words in '{canonical_title}'."
        )
        return {"title": _callout_title(lang, "tip"), "body": body, "tone": "orange"}

    body = (
        f"‘{canonical_title}’ पाठातील महत्त्वाच्या घटना, पात्रे आणि कठीण शब्द लक्षात ठेवा."
        if lang == "mr"
        else f"Remember the key ideas, facts, and terms from '{canonical_title}' for MCQ questions."
    )
    return {"title": _callout_title(lang, "tip"), "body": body, "tone": "orange"}


def _synthesize_recap_slide(
    slide: dict[str, Any],
    all_slides: list[dict[str, Any]],
    *,
    canonical_title: str,
    language: str,
    poem: bool,
) -> None:
    """Replace verbatim bullet repetition on the recap slide with synthesized takeaways + exam checklist."""
    lang = _lang_bucket(language)
    vocab_pairs: list[tuple[str, str]] = []
    mcq_count = 0
    concept_count = 0

    for other in all_slides:
        if other is slide:
            continue
        kind = other.get("kind")
        if kind in ("mcq", "practice"):
            mcq_count += 1
        elif kind == "steps":
            for r in other.get("rows") or []:
                if isinstance(r, dict) and isinstance(r.get("pair"), list) and len(r["pair"]) == 2:
                    vocab_pairs.append((str(r["pair"][0]).strip(), str(r["pair"][1]).strip()))
        elif kind == "text":
            concept_count += 1

    points: list[str] = []
    short_title = " ".join(canonical_title.split()[:3])
    if lang == "mr":
        genre = "कविता" if poem else "पाठ"
        points.append(f"‘{short_title}’ {genre}: मुख्य भावार्थ")
        if vocab_pairs:
            sample = ", ".join(w for w, _ in vocab_pairs[:2])
            points.append(f"{len(vocab_pairs)} शब्दार्थ ({sample})")
        elif concept_count:
            points.append(f"{concept_count} मुख्य संकल्पना उजळणी")
        if mcq_count:
            points.append(f"{mcq_count} सराव प्रश्न पुन्हा सोडवा")
        points.append("मुख्य शब्द पाहून पर्याय निवडा")
    elif lang == "hi":
        points.append(f"‘{short_title}’: मुख्य भावार्थ")
        if vocab_pairs:
            sample = ", ".join(w for w, _ in vocab_pairs[:2])
            points.append(f"{len(vocab_pairs)} शब्दार्थ ({sample})")
        if mcq_count:
            points.append(f"{mcq_count} अभ्यास प्रश्न दोहराएँ")
        points.append("मुख्य शब्द पढ़कर उत्तर चुनें")
    else:
        points.append(f"Theme of '{short_title}'")
        if vocab_pairs:
            sample = ", ".join(w for w, _ in vocab_pairs[:2])
            points.append(f"{len(vocab_pairs)} terms ({sample})")
        elif concept_count:
            points.append(f"Review {concept_count} core ideas")
        if mcq_count:
            points.append(f"Re-try {mcq_count} MCQs")
        points.append("Spot keywords before answering")

    points = points[:3]
    slide["points"] = points
    slide["heading"] = (
        "मुख्य मुद्दे" if lang == "mr"
        else ("मुख्य बिंदु" if lang == "hi" else "Key Takeaways")
    )

    say: list[str] = []
    for idx, pt in enumerate(points, 1):
        say.append(f"@p{idx} n:{_spoken_safe(pt, lang)}|0.45")
    if slide.get("next"):
        say.append(f"@next ex:{_spoken_safe(str(slide['next']), lang)}|0.4")
    slide["say"] = say


def enrich_exam_lesson_v2(
    lesson_data: dict[str, Any],
    *,
    exam: str,
    class_: str,
    subject: str,
    language: str,
    outline: Outline,
    canonical_title: str,
    pdf_checksum: str,
    depth_profile: str | None = None,
) -> dict[str, Any]:
    """Attach Sprint 14/15 VLP 2.0 intelligence and visual intents to a built exam-prep lesson dict."""
    depth = normalize_depth_profile(depth_profile or DEFAULT_DEPTH_PROFILE)
    outcome = _run_sprint14(
        exam=exam,
        class_=class_,
        subject=subject,
        language=language,
        canonical_title=canonical_title,
        pdf_checksum=pdf_checksum,
        outline=outline,
        depth_profile=depth,
        lesson_data=lesson_data,
    )

    source_mode = "textbook"
    strategy_id = "default"
    provenance_digest = ""
    if outcome is not None:
        if outcome.source_mode in ("textbook", "syllabus", "combined", "textbookless_iq"):
            source_mode = outcome.source_mode
        if outcome.plan is not None and outcome.plan.strategy_id:
            strategy_id = outcome.plan.strategy_id
        if outcome.plan is not None and outcome.plan.provenance_digest:
            provenance_digest = outcome.plan.provenance_digest
    if not provenance_digest or len(provenance_digest) != 64:
        provenance_digest = _compute_provenance_digest(
            pdf_checksum=pdf_checksum,
            canonical_title=canonical_title,
            subject=subject,
            language=language,
            depth_profile=depth,
            source_mode=source_mode,
            strategy_id=strategy_id,
        )

    lesson_data["depth_profile"] = depth
    lesson_data["source_mode"] = source_mode
    lesson_data["provenance_digest"] = provenance_digest

    slides: list[dict[str, Any]] = list(lesson_data.get("slides") or [])
    poem = bool(outline.poem)

    for slide in slides:
        kind = str(slide.get("kind") or "text")
        section_id = str(slide.get("section_id") or "")
        rows = slide.get("rows") or []
        has_pairs = kind == "steps" and any(isinstance(r, dict) and r.get("pair") for r in rows)

        if kind == "hook":
            stage = "hook"
            layout_family = "hook_banner"
            intent: dict[str, Any] = {
                "purpose": "hook_banner",
                "stage_label": _stage_label(language, "hook"),
                "accent": "orange",
            }
        elif has_pairs or section_id == "words_and_meanings":
            stage = "concept"
            layout_family = "vocab_card_grid"
            intent = {
                "purpose": "vocab_card_grid",
                "stage_label": _stage_label(language, "vocab"),
                "accent": "blue",
            }
        elif section_id in ("common_mistakes", "exam_trap"):
            stage = "misconception"
            layout_family = "split_callout"
            intent = {
                "purpose": "exam_trap_callout",
                "stage_label": _stage_label(language, "misconception"),
                "accent": "red",
                "callout": _build_callout_for_slide(
                    slide, section_id=section_id, canonical_title=canonical_title, language=language, poem=poem,
                ),
            }
        elif kind == "steps":
            stage = "guided_application"
            layout_family = "worked_steps"
            intent = {
                "purpose": "worked_steps",
                "stage_label": _stage_label(language, "guided_application"),
                "accent": "green",
            }
            diag = _infer_diagram_spec(slide, subject=subject, language=language)
            if diag is not None:
                intent["diagram_spec"] = diag
        elif kind in ("mcq", "practice"):
            stage = "practice"
            layout_family = "mcq_quiz"
            intent = {
                "purpose": "mcq_quiz",
                "stage_label": _stage_label(language, "practice"),
                "accent": "blue",
            }
        elif kind == "recap" or section_id == "revision":
            stage = "recap"
            layout_family = "takeaway_checklist"
            _synthesize_recap_slide(
                slide, slides, canonical_title=canonical_title, language=language, poem=poem,
            )
            checklist_body = (
                "पाठाचा भावार्थ + शब्दार्थ + सराव प्रश्न — हे तीन टप्पे पक्के असले की पैकीच्या पैकी गुण!"
                if _lang_bucket(language) == "mr"
                else "Core theme + key terms + timed MCQ practice = full exam confidence."
            )
            intent = {
                "purpose": "takeaway_checklist",
                "stage_label": _stage_label(language, "recap"),
                "accent": "green",
                "callout": {
                    "title": _callout_title(language, "checklist"),
                    "body": checklist_body,
                    "tone": "green",
                },
            }
        else:
            stage = "concept"
            layout_family = "split_callout"
            intent = {
                "purpose": "split_callout",
                "stage_label": _stage_label(language, "concept"),
                "accent": "orange",
                "callout": _build_callout_for_slide(
                    slide, section_id=section_id, canonical_title=canonical_title, language=language, poem=poem,
                ),
            }
            diag = _infer_diagram_spec(slide, subject=subject, language=language)
            if diag is not None:
                intent["diagram_spec"] = diag

        if stage not in PEDAGOGY_STAGES:
            stage = "concept"
        intent["layout_family"] = layout_family
        slide["pedagogy_stage"] = stage
        slide["visual_intent"] = intent
        slide["depth_profile"] = depth
        slide["source_mode"] = source_mode
        slide["provenance_digest"] = provenance_digest

    meta = lesson_data.setdefault("meta", {})
    if isinstance(meta, dict):
        meta["pipeline_version"] = PIPELINE_VERSION_V2
        meta["v2_strategy_id"] = strategy_id
        meta["v2_depth_profile"] = depth
        meta["v2_source_mode"] = source_mode
        if outcome is not None:
            meta["v2_pedagogy_beats"] = outcome.teaching_beats
            if outcome.g1a is not None:
                meta["v2_g1a_status"] = outcome.g1a.status

    return lesson_data
