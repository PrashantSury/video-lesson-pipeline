"""VLP 2.0 production adapter: bridges Sprint 14 content intelligence into production Lesson JSON.

Runs sprint14_pipeline.run_objective deterministically (local-only, no network, no paid AI) over the
extracted textbook outline, attaches schema-valid VLP 2.0 metadata (depth_profile, source_mode,
provenance_digest, pedagogy_stage, layout_family, visual_intent), rebalances Marathi exam-prep
lessons into a cohesive 6-part structure (hook, story summary, balanced vocab cards with pauses,
1 worked exam example, 3-4 mixed MCQs, and a single chapter-specific recap with zero audio
repetition), and adds contextual visual specs.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from typing import Any

from vlp.audio.marathi_numbers import spell_digits
from vlp.lessons.depth_profiles import DEFAULT_DEPTH_PROFILE, normalize_depth_profile
from vlp.lessons.exam_outline import Outline, order_generated_options
from vlp.lessons.lesson import PEDAGOGY_STAGES
from vlp.lessons.objective_pipeline import ObjectiveOutcome, run_objective
from vlp.lessons.teaching import classify as classify_slide

log = logging.getLogger(__name__)

PIPELINE_VERSION_V2 = "v2"
MAX_VISIBLE_WORDS = 25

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
_PUNCT_STRIP = ".,;:!?।‘’“”\"'()[]–—-"

_MR_STOPWORDS = frozenset({
    "आहे", "आहेत", "होता", "होती", "होते", "असे", "असते", "आणि", "किंवा", "पण", "परंतु",
    "म्हणून", "त्यामुळे", "तसेच", "मध्ये", "साठी", "पासून", "पर्यंत", "वर", "खाली", "जवळ",
    "माझा", "माझी", "माझे", "माझं", "माझ्या", "आमचा", "आमची", "आमचे", "तुमचा", "तुमची",
    "त्याचा", "त्याची", "त्याचे", "त्यांना", "त्याने", "तिने", "मी", "आम्ही", "तुम्ही", "तो",
    "ती", "ते", "हा", "ही", "हे", "या", "त्या", "फार", "खूप", "अतिशय", "सर्व", "काही",
    "एक", "दोन", "तीन", "चार", "पाच", "इतर", "असा", "अशी", "तशी", "तसा", "तसे",
    "सारखा", "सारखी", "असताना", "झाले", "झाला", "झाली", "गेले", "आले", "आला", "आली",
    "करणे", "होणे", "देणे", "घेणे", "येणे", "जाणे", "म्हणजे", "बद्दल", "विषयी", "मुळे",
    "अगदी", "देखील", "सुद्धा", "मात्र", "तेव्हा", "जेव्हा", "आजचं", "आज", "उद्या", "काल",
    "इतरांच्या", "मानानं", "चालू", "धावून", "बिकटच", "वेगळं",
    "फारच", "पाहिलं", "तुमचं", "गेल्यानंतर", "मदतीला", "सगळ्यांना", "त्याला", "तिला",
    "करून", "असलेला", "येथे", "तिथे", "एकदा", "आता", "नंतर", "पुढे", "मागे", "नाही",
    "दिला", "दिली", "केले", "केला", "केली", "हळूच", "सारखे",
})

_MR_FALLBACK_DISTRACTORS: tuple[str, ...] = (
    "आनंद", "प्रवास", "पुस्तक", "शाळा", "निसर्ग", "विचार", "संवाद", "परिश्रम",
)

_MR_MEANING_FALLBACKS: tuple[str, ...] = (
    "आनंद होणे.", "प्रयत्न करणे.", "वेगाने धावणे.", "शांत बसणे.", "नवीन सुरुवात.",
)

_MR_ORDINAL_WORDS: dict[int, str] = {1: "एक", 2: "दोन", 3: "तीन", 4: "चार"}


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


def _strip_end_punct(text: str) -> str:
    return text.strip().rstrip(".।,;:!?")


def _norm_key(text: str) -> str:
    cleaned = " ".join(str(text).split()).strip().strip(_PUNCT_STRIP)
    return cleaned.casefold()


def _slide_visible_words(slide: dict[str, Any]) -> int:
    """Count visible words on a slide (matches schema v2 / test_exam_lesson visible-word budget)."""
    parts: list[str] = [
        str(slide.get(k) or "")
        for k in ("title", "subtitle", "badge", "heading", "tag", "q")
    ]
    for k in ("body", "points", "options"):
        for item in slide.get(k) or []:
            parts.append(str(item))
    for row in slide.get("rows") or []:
        if isinstance(row, dict):
            if isinstance(row.get("pair"), list):
                parts.extend(str(p) for p in row["pair"])
            elif row.get("t"):
                parts.append(str(row["t"]))
    return sum(len(p.split()) for p in parts if p)


def _trim_to_words(text: str, max_words: int) -> str:
    words = " ".join(str(text).split()).split()
    if len(words) <= max_words:
        return " ".join(words)
    kept = words[:max(1, max_words)]
    while len(kept) > 2 and kept[-1].strip(_PUNCT_STRIP) in {"आणि", "व", "पण", "की", "किंवा", "या", "त्या"}:
        kept.pop()
    out = " ".join(kept).rstrip(",;:-–—")
    if out and out[-1] not in ".!?।":
        out += "."
    return out


def _extract_content_words(texts: list[str], *, exclude: set[str] | None = None) -> list[str]:
    """Extract distinctive Marathi/language content words in encounter order."""
    blocked = set(exclude or set())
    seen: set[str] = set()
    out: list[str] = []
    for text in texts:
        for raw in str(text).split():
            tok = raw.strip(_PUNCT_STRIP)
            if len(tok) < 4:
                continue
            key = tok.casefold()
            if key in _MR_STOPWORDS or key in blocked or key in seen:
                continue
            if _NUMBER_RE.fullmatch(tok):
                continue
            seen.add(key)
            out.append(tok)
    return out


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
    vocab_pairs: list[tuple[str, str]] | None = None,
    chapter_keywords: list[str] | None = None,
) -> dict[str, str]:
    """Generate a concise, chapter-specific callout card (Exam Tip / Common Mistake) for split-pane slides."""
    lang = _lang_bucket(language)
    if section_id in ("common_mistakes", "exam_trap"):
        body = (
            "प्रश्नातील मुख्य शब्द नीट वाचा आणि घाईत पर्याय निवडू नका."
            if lang == "mr"
            else "Read the keywords in the question carefully before picking an option."
        )
        return {"title": _callout_title(lang, "trap"), "body": body, "tone": "red"}

    pairs = vocab_pairs or []
    keywords = chapter_keywords or _extract_content_words(
        [str(b) for b in (slide.get("body") or [])],
        exclude={w.casefold() for w in canonical_title.split()},
    )
    sample_vocab = [w for w, _ in pairs[:2]]
    sample_kw = [k for k in keywords if k not in sample_vocab][:2]

    if poem and section_id in ("story_or_poem", "poem", "poem_notes"):
        if lang == "mr" and sample_kw:
            body = f"‘{canonical_title}’ मध्ये ‘{sample_kw[0]}’ सारखे भावशब्द आणि यमक जोडी नीट लक्षात ठेवा."
        elif lang == "mr":
            body = f"‘{canonical_title}’ कवितेतील भावार्थ, यमक शब्द आणि निसर्गवर्णन परीक्षेत विचारले जाते."
        else:
            body = f"Focus on the central theme, imagery, and key words in '{canonical_title}'."
        return {"title": _callout_title(lang, "tip"), "body": body, "tone": "orange"}

    if lang == "mr":
        if sample_kw and sample_vocab:
            body = (
                f"‘{canonical_title}’ मधील {', '.join(sample_kw[:2])} हे प्रसंग "
                f"आणि ‘{sample_vocab[0]}’, ‘{sample_vocab[-1]}’ सारखे शब्दार्थ पक्के लक्षात ठेवा."
                if len(sample_vocab) >= 2
                else f"‘{canonical_title}’ मधील {', '.join(sample_kw[:2])} हे प्रसंग आणि ‘{sample_vocab[0]}’ हा शब्दार्थ लक्षात ठेवा."
            )
        elif sample_vocab:
            body = f"‘{canonical_title}’ साठी ‘{', '.join(sample_vocab)}’ यांसारखे शब्दार्थ व त्यांचा संदर्भ लक्षात ठेवा."
        elif sample_kw:
            body = f"‘{canonical_title}’ मधील {', '.join(sample_kw[:3])} या मुख्य मुद्यांवर परीक्षेत प्रश्न येतात."
        else:
            body = f"‘{canonical_title}’ चा मुख्य प्रसंग आणि कारण-परिणाम क्रम लक्षात ठेवा."
    else:
        anchors = ", ".join((sample_kw + sample_vocab)[:3])
        body = (
            f"Remember key anchors from '{canonical_title}': {anchors}."
            if anchors
            else f"Focus on the main sequence of events and key terms in '{canonical_title}'."
        )
    return {"title": _callout_title(lang, "tip"), "body": body, "tone": "orange"}


def _rebalance_hook_slide(
    slide: dict[str, Any],
    *,
    canonical_title: str,
    language: str,
    poem: bool,
) -> None:
    """Ensure hook slide opens with a warm 1-line learning preview while staying within 25 visible words."""
    lang = _lang_bucket(language)
    if lang != "mr":
        return
    title = str(slide.get("title") or canonical_title).strip()
    badge = str(slide.get("badge") or "आजचा पाठ").strip()
    subtitle = str(slide.get("subtitle") or "").strip()
    if not subtitle:
        subtitle = "भावार्थ, शब्दार्थ आणि सराव प्रश्न" if not poem else "कवितेचा भावार्थ आणि सराव प्रश्न"
        candidate = {**slide, "subtitle": subtitle}
        if _slide_visible_words(candidate) <= MAX_VISIBLE_WORDS:
            slide["subtitle"] = subtitle
    hook_spoken = (
        "या पाठात आपण मुख्य भावार्थ, शब्दार्थ, सोडवलेले उदाहरण आणि सराव प्रश्न शिकणार आहोत."
        if not poem
        else "या कवितेत आपण मुख्य भावार्थ आणि महत्त्वाचे सराव प्रश्न शिकणार आहोत."
    )
    say: list[Any] = [
        f"@title hook:{_spoken_safe(title, lang)}|0.45",
        f"@badge hook:{_spoken_safe(badge, lang)}|0.35",
        f"hook:{_spoken_safe(hook_spoken, lang)}|0.55",
    ]
    slide["say"] = say


def _consolidate_story_summary_slides(
    slides: list[dict[str, Any]],
    *,
    language: str,
    poem: bool,
) -> list[dict[str, Any]]:
    """Merge disjointed 1-line prose key_points slides into cohesive 3-4 bullet Story Summary slide(s)."""
    if poem:
        return slides

    lang = _lang_bucket(language)
    kp_indices = [
        i for i, s in enumerate(slides)
        if s.get("section_id") == "key_points" and s.get("kind") == "text"
    ]
    if len(kp_indices) < 2:
        return slides
    # Only consolidate when key_points are fragmented into 1-line slides
    if not all(len(slides[i].get("body") or []) <= 1 for i in kp_indices):
        return slides

    full_sentences: list[str] = []
    source_slides = [slides[i] for i in kp_indices]
    for sl in source_slides:
        for line in sl.get("body") or []:
            txt = " ".join(str(line).split()).strip()
            if txt and txt not in full_sentences:
                full_sentences.append(txt)
    if len(full_sentences) < 2:
        return slides

    heading = "मुख्य भावार्थ" if lang == "mr" else ("मुख्य सार" if lang == "hi" else "Story Summary")
    heading_words = len(heading.split())
    budget = MAX_VISIBLE_WORDS - heading_words  # 23 words for Marathi

    # Group into 1 cohesive slide of 3-4 complete bullets (prefer 3 complete uncut sentences over trimming 4)
    if len(full_sentences) >= 6:
        chunks = [full_sentences[:3], full_sentences[3:6]]
    elif len(full_sentences) >= 4 and sum(len(s.split()) for s in full_sentences[:4]) > budget:
        # Pick beginning + middle + ending (3 complete sentences) if they fit uncut
        bme = [full_sentences[0], full_sentences[len(full_sentences) // 2], full_sentences[-1]]
        chunks = [bme] if sum(len(s.split()) for s in bme) <= budget else [full_sentences[:3]]
    else:
        chunks = [full_sentences[:4]]

    new_summary_slides: list[dict[str, Any]] = []
    for chunk_idx, chunk in enumerate(chunks):
        per_bullet_max = max(4, budget // len(chunk))
        display_bullets: list[str] = []
        used_words = 0
        for idx, sent in enumerate(chunk):
            remaining_slots = len(chunk) - idx
            allowed_here = max(4, (budget - used_words) // remaining_slots)
            w_len = len(sent.split())
            disp = sent if w_len <= allowed_here else _trim_to_words(sent, min(allowed_here, per_bullet_max + 1))
            # Final hard cap to guarantee <= 25 visible words
            while used_words + len(disp.split()) > budget - (remaining_slots - 1) and len(disp.split()) > 3:
                disp = _trim_to_words(disp, len(disp.split()) - 1)
            display_bullets.append(disp)
            used_words += len(disp.split())

        say: list[Any] = []
        for b_idx, full_sent in enumerate(chunk, 1):
            say.append(f"@b{b_idx} n:{_spoken_safe(full_sent, lang)}|0.65")
            if b_idx < len(chunk):
                say.append("~0.45")

        base = dict(source_slides[min(chunk_idx, len(source_slides) - 1)])
        base["kind"] = "text"
        base["heading"] = heading if len(chunks) == 1 else f"{heading} ({chunk_idx + 1})"
        base["body"] = display_bullets
        base["say"] = say
        base["section_id"] = "key_points"
        if chunk_idx == 0 and source_slides[0].get("chapter"):
            base["chapter"] = source_slides[0]["chapter"]
        derived_ids = [str(s.get("content_id") or "") for s in source_slides if s.get("content_id")]
        if derived_ids:
            base["derived_from"] = derived_ids
        prov = dict(base.get("provenance") or {})
        if not prov.get("location_precision"):
            prov["location_precision"] = "derived"
        base["provenance"] = prov
        base.setdefault("narration_kind", "copied_slide_text")
        new_summary_slides.append(base)

    # Replace the fragmented key_points span in-place
    first_idx = kp_indices[0]
    kp_set = set(kp_indices)
    rebuilt: list[dict[str, Any]] = []
    inserted = False
    for idx, sl in enumerate(slides):
        if idx in kp_set:
            if not inserted and idx == first_idx:
                rebuilt.extend(new_summary_slides)
                inserted = True
            continue
        rebuilt.append(sl)
    return rebuilt


def _build_vocab_say(rows: list[dict[str, Any]], language: str) -> list[Any]:
    """Build vocab narration with natural pauses (~0.75s) between word cards."""
    lang = _lang_bucket(language)
    connector = "म्हणजे" if lang == "mr" else ("यानी" if lang == "hi" else "means")
    say: list[Any] = []
    for idx, row in enumerate(rows, 1):
        pair = row.get("pair") if isinstance(row, dict) else None
        if isinstance(pair, list) and len(pair) == 2:
            w_sp = _spoken_safe(_strip_end_punct(str(pair[0])), lang)
            m_sp = _spoken_safe(_strip_end_punct(str(pair[1])), lang)
            spoken_pair = f"{w_sp} {connector} {m_sp}."
            say.append(f"@r{idx} ex:{spoken_pair}|0.55")
        else:
            txt = str(row.get("t") or "").strip() if isinstance(row, dict) else str(row)
            say.append(f"@r{idx} ex:{_spoken_safe(txt, lang)}|0.55")
        if idx < len(rows):
            say.append("~0.75")
    return say


def _rebalance_vocab_slides(
    slides: list[dict[str, Any]],
    *,
    language: str,
) -> tuple[list[dict[str, Any]], tuple[str, str] | None, list[tuple[str, str]]]:
    """Repack vocabulary slides into balanced even-count grids (4 or 6 cards) with pauses between cards.

    Returns (updated_slides, reserved_worked_pair, all_vocab_pairs).
    When the chapter has an odd number of vocab pairs >= 5 (e.g. 7), reserves 1 pair for the Worked
    Exam Example slide so the vocab grid stays an even 2-column grid (6 cards = 2x3) without stranding
    a lonely card on a new row or losing any word from the chapter.
    """
    vocab_indices = [
        i for i, s in enumerate(slides)
        if s.get("section_id") == "words_and_meanings" and s.get("kind") == "steps"
    ]
    if not vocab_indices:
        return slides, None, []

    all_pairs: list[tuple[str, str]] = []
    seen_words: set[str] = set()
    for idx in vocab_indices:
        for row in slides[idx].get("rows") or []:
            if isinstance(row, dict) and isinstance(row.get("pair"), list) and len(row["pair"]) == 2:
                w = str(row["pair"][0]).strip()
                m = str(row["pair"][1]).strip()
                wk = _norm_key(w)
                if w and m and wk not in seen_words:
                    seen_words.add(wk)
                    all_pairs.append((w, m))

    if not all_pairs:
        return slides, None, []

    source_vocab_slides = [slides[i] for i in vocab_indices]
    default_heading = "शब्द आणि अर्थ" if _lang_bucket(language) == "mr" else "Words and meanings"
    heading = str(source_vocab_slides[0].get("heading") or default_heading)
    heading_words = len(heading.split())
    budget = MAX_VISIBLE_WORDS - heading_words  # 22 words for "शब्द आणि अर्थ"

    reserved_pair: tuple[str, str] | None = None
    grid_pairs = list(all_pairs)
    if len(grid_pairs) >= 5 and len(grid_pairs) % 2 == 1:
        # Reserve the longest-definition pair for the Worked Example slide so the vocab grid stays balanced even
        longest_idx = max(range(len(grid_pairs)), key=lambda i: len(grid_pairs[i][1].split()))
        reserved_pair = grid_pairs.pop(longest_idx)

    # Pack grid_pairs into balanced even groups (prefer 6 on 1 slide if <= budget, else 4, else 2)
    def _pair_words(pair: tuple[str, str]) -> int:
        return len(pair[0].split()) + len(pair[1].split())

    groups: list[list[tuple[str, str]]] = []
    remaining = list(grid_pairs)
    while remaining:
        if len(remaining) == 6 and sum(_pair_words(p) for p in remaining) <= budget:
            groups.append(remaining)
            break
        if len(remaining) >= 4 and sum(_pair_words(p) for p in remaining[:4]) <= budget:
            # Avoid leaving 1 lonely pair behind
            take = 3 if len(remaining) - 4 == 1 else 4
            groups.append(remaining[:take])
            remaining = remaining[take:]
            continue
        if len(remaining) >= 2 and sum(_pair_words(p) for p in remaining[:2]) <= budget:
            groups.append(remaining[:2])
            remaining = remaining[2:]
            continue
        # Fallback: take as many as fit (at least 1)
        cur: list[tuple[str, str]] = []
        cur_w = 0
        while remaining:
            pw = _pair_words(remaining[0])
            if cur and cur_w + pw > budget:
                break
            cur.append(remaining.pop(0))
            cur_w += pw
        groups.append(cur)

    new_vocab_slides: list[dict[str, Any]] = []
    for g_idx, grp in enumerate(groups):
        base = dict(source_vocab_slides[min(g_idx, len(source_vocab_slides) - 1)])
        rows = [{"pair": [w, m], "color": "blue"} for w, m in grp]
        base["kind"] = "steps"
        base["heading"] = heading
        base["rows"] = rows
        base["say"] = _build_vocab_say(rows, language)
        base["section_id"] = "words_and_meanings"
        if g_idx == 0 and source_vocab_slides[0].get("chapter"):
            base["chapter"] = source_vocab_slides[0]["chapter"]
        elif g_idx > 0:
            base.pop("chapter", None)
            base["id"] = f"{str(source_vocab_slides[0].get('id') or 'vocab')[:32]}-p{g_idx + 1}"
            digest = hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode("utf-8")).hexdigest()[:8]
            base["content_id"] = f"{source_vocab_slides[0].get('content_id') or 'vocab'}:v2-{g_idx + 1}-{digest}"
        new_vocab_slides.append(base)

    first_idx = vocab_indices[0]
    vocab_set = set(vocab_indices)
    rebuilt: list[dict[str, Any]] = []
    inserted = False
    for idx, sl in enumerate(slides):
        if idx in vocab_set:
            if not inserted and idx == first_idx:
                rebuilt.extend(new_vocab_slides)
                inserted = True
            continue
        rebuilt.append(sl)
    return rebuilt, reserved_pair, all_pairs


def _replace_how_its_asked_with_worked_example(
    slides: list[dict[str, Any]],
    *,
    vocab_pairs: list[tuple[str, str]],
    reserved_pair: tuple[str, str] | None,
    canonical_title: str,
    language: str,
) -> tuple[list[dict[str, Any]], str | None]:
    """Replace generic syllabus-dump how_its_asked slide with 1 concrete chapter-grounded worked example."""
    lang = _lang_bucket(language)
    how_indices = [i for i, s in enumerate(slides) if s.get("section_id") == "how_its_asked"]
    if not how_indices:
        return slides, None

    # Keep verified official past-paper examples untouched if present
    if any(slides[i].get("question_ref") for i in how_indices):
        return slides, None

    chosen_pair = reserved_pair or (vocab_pairs[-1] if vocab_pairs else None)
    if chosen_pair is None:
        return slides, None

    word, meaning = chosen_pair
    meaning_clean = _strip_end_punct(meaning)
    worked_word_key = _norm_key(word)

    base = dict(slides[how_indices[0]])
    if lang == "mr":
        heading = "सोडवलेले उदाहरण"
        row1 = _trim_to_words(f"प्रश्न: ‘{word}’ या शब्दाचा अर्थ काय?", 8)
        row2 = "युक्ती: पाठातील संदर्भ आठवून चुकीचे पर्याय वगळा."
        row3 = _trim_to_words(f"उत्तर: {meaning_clean}.", 8)
        say: list[Any] = [
            f"@r1 q:{_spoken_safe(f'परीक्षेत असा प्रश्न येऊ शकतो: {word} या शब्दाचा योग्य अर्थ कोणता?', lang)}|0.55",
            "~0.6",
            f"@r2 ex:{_spoken_safe(f'प्रथम {canonical_title} पाठातील प्रसंग आठवा आणि चुकीचे पर्याय वगळा.', lang)}|0.55",
            "~0.6",
            f"@r3 ans:{_spoken_safe(f'म्हणून योग्य उत्तर आहे {meaning_clean}, कारण पाठात {word} हा शब्द याच अर्थाने आला आहे.', lang)}|0.6",
        ]
    else:
        heading = "Worked Exam Example"
        row1 = _trim_to_words(f"Question: Meaning of '{word}'?", 7)
        row2 = "Method: Recall chapter context and eliminate wrong options."
        row3 = _trim_to_words(f"Answer: {meaning_clean}.", 7)
        say = [
            f"@r1 q:{_spoken_safe(f'Here is how the exam asks it: What is the meaning of {word}?', lang)}|0.55",
            "~0.6",
            f"@r2 ex:{_spoken_safe('Recall how the word appears in the chapter and eliminate unrelated options.', lang)}|0.55",
            "~0.6",
            f"@r3 ans:{_spoken_safe(f'So the right answer is {meaning_clean}.', lang)}|0.6",
        ]

    base["kind"] = "steps"
    base["heading"] = heading
    base.pop("body", None)
    base["rows"] = [
        {"t": row1, "color": "blue"},
        {"t": row2, "color": "orange"},
        {"t": row3, "color": "green"},
    ]
    base["say"] = say
    base["section_id"] = "how_its_asked"
    prov = dict(base.get("provenance") or {})
    if not prov.get("location_precision"):
        prov["location_precision"] = "derived"
    base["provenance"] = prov
    base.setdefault("narration_kind", "copied_slide_text")
    base.pop("teaching_type", None)
    base.pop("layout_family", None)
    classify_slide(base)

    first_idx = how_indices[0]
    how_set = set(how_indices)
    rebuilt: list[dict[str, Any]] = []
    inserted = False
    for idx, sl in enumerate(slides):
        if idx in how_set:
            if not inserted and idx == first_idx:
                rebuilt.append(base)
                inserted = True
            continue
        rebuilt.append(sl)
    return rebuilt, worked_word_key


def _build_comprehension_mcqs(
    *,
    outline: Outline,
    existing_mcq_template: dict[str, Any],
    canonical_title: str,
    language: str,
    max_count: int,
    used_option_sets: set[frozenset[str]],
    start_seq: int,
) -> list[dict[str, Any]]:
    """Deterministically build 1-2 textbook-grounded fill-in-the-blank comprehension MCQs."""
    lang = _lang_bucket(language)
    if lang != "mr" or max_count <= 0:
        return []

    sentences: list[str] = []
    for section in outline.sections:
        if section.id not in ("key_points", "story_or_poem"):
            continue
        for item in section.items:
            for line in item.lines:
                txt = " ".join(str(line).split()).strip()
                if txt and 4 <= len(txt.split()) <= 11 and txt not in sentences:
                    sentences.append(txt)

    if not sentences:
        return []

    title_words = {w.strip(_PUNCT_STRIP).casefold() for w in canonical_title.split()}
    global_pool = _extract_content_words(sentences, exclude=title_words)
    # Also pull distinctive words from vocab if available
    for section in outline.sections:
        if section.id == "words_and_meanings":
            for item in section.items:
                for line in item.lines:
                    word_part = str(line).split(" – ", 1)[0].strip()
                    if (
                        len(word_part.split()) == 1
                        and len(word_part) >= 4
                        and word_part not in global_pool
                        and word_part.casefold() not in _MR_STOPWORDS
                    ):
                        global_pool.append(word_part)

    thinking_seconds = int(existing_mcq_template.get("thinking_seconds") or 6)
    built: list[dict[str, Any]] = []
    used_targets: set[str] = set()

    # Prefer sentences spread across the chapter (e.g., later/middle sentences first so they feel fresh)
    ordered_sentences = list(reversed(sentences)) if len(sentences) >= 3 else list(sentences)

    for sent in ordered_sentences:
        if len(built) >= max_count:
            break
        tokens = sent.split()
        # Pick the best distinctive noun/content word in this sentence to blank out
        target_idx: int | None = None
        target_word = ""
        for t_idx, raw_tok in enumerate(tokens):
            clean_tok = raw_tok.strip(_PUNCT_STRIP)
            if len(clean_tok) < 4:
                continue
            key = clean_tok.casefold()
            if key in _MR_STOPWORDS or key in title_words or key in used_targets:
                continue
            if _NUMBER_RE.fullmatch(clean_tok):
                continue
            target_idx = t_idx
            target_word = clean_tok
            # Prefer a word not at index 0 for natural Marathi sentence flow
            if t_idx > 0:
                break
        if target_idx is None or not target_word:
            continue

        # Mask the target word in the sentence
        masked_tokens = list(tokens)
        orig_tok = masked_tokens[target_idx]
        masked_tokens[target_idx] = orig_tok.replace(target_word, "_____", 1)
        prompt = f"रिकामी जागा भरा: {' '.join(masked_tokens)}"

        sent_keys = {t.strip(_PUNCT_STRIP).casefold() for t in tokens}
        distractors: list[str] = []
        used_opt_keys = {target_word.casefold()}
        pool_all = [*global_pool, *_MR_FALLBACK_DISTRACTORS]
        rot = (len(built) * 2) % max(1, len(pool_all))
        rotated_pool = pool_all[rot:] + pool_all[:rot]
        for cand in rotated_pool:
            ck = cand.casefold()
            if ck in used_opt_keys or ck in sent_keys:
                continue
            used_opt_keys.add(ck)
            distractors.append(cand)
            if len(distractors) == 3:
                break
        if len(distractors) < 3:
            continue

        options, ans_pos = order_generated_options(prompt, [*distractors, target_word], target_word)
        opt_set = frozenset(_norm_key(o) for o in options)
        if opt_set in used_option_sets:
            continue

        ans_num = ans_pos + 1
        why_text = f"पाठातील वाक्यानुसार ‘{target_word}’ हा योग्य शब्द आहे."
        say: list[Any] = [
            f"@q q:{_spoken_safe(prompt.replace('_____', 'रिकामी जागा'), lang)}|0.55",
        ]
        for o_idx, opt in enumerate(options, 1):
            say.append(f"@o{o_idx} n:पर्याय {_MR_ORDINAL_WORDS[o_idx]}: {_spoken_safe(opt, lang)}|0.3")
        say.append({"timer": thinking_seconds})
        say.append(f"@ans ans:बरोबर उत्तर पर्याय {_MR_ORDINAL_WORDS[ans_num]}, {_spoken_safe(target_word, lang)}.|0.5")
        say.append(f"@why ex:{_spoken_safe(why_text, lang)}|0.5")

        digest = hashlib.sha256(f"{prompt}|{'|'.join(options)}".encode()).hexdigest()[:8]
        slide: dict[str, Any] = {
            "id": f"s{start_seq + len(built) + 1:02d}-comp-mcq",
            "kind": "mcq",
            "tag": "पाठ समज प्रश्न",
            "q": prompt,
            "options": options,
            "answer": ans_num,
            "answer_text": [target_word],
            "why": why_text,
            "origin": "source_text",
            "thinking_seconds": thinking_seconds,
            "say": say,
            "section_id": "practice_mcqs",
            "section_title": existing_mcq_template.get("section_title") or "सराव प्रश्न",
            "content_id": f"comp-mcq:{digest}",
            "outline_slide_id": f"comp-mcq-{len(built) + 1}",
            "narration_kind": "copied_slide_text",
            "narration_is_explanation": False,
            "provenance": {
                **dict(existing_mcq_template.get("provenance") or {}),
                "note": "derived from chapter sentence",
                "location_precision": "derived",
                "verification_status": "derived",
            },
        }
        if _slide_visible_words(slide) > MAX_VISIBLE_WORDS:
            continue

        classify_slide(slide)
        used_targets.add(target_word.casefold())
        used_option_sets.add(opt_set)
        built.append(slide)

    return built


def _rebalance_practice_mcqs(
    slides: list[dict[str, Any]],
    *,
    outline: Outline,
    vocab_pairs: list[tuple[str, str]],
    worked_word_key: str | None,
    canonical_title: str,
    language: str,
    poem: bool,
) -> list[dict[str, Any]]:
    """Rebalance practice MCQs to 3-4 mixed questions (vocab + comprehension) with diverse distractors."""
    lang = _lang_bucket(language)
    mcq_indices = [
        i for i, s in enumerate(slides)
        if s.get("section_id") == "practice_mcqs" and s.get("kind") in ("mcq", "practice")
    ]
    if not mcq_indices or lang != "mr":
        return slides

    existing_mcqs = [slides[i] for i in mcq_indices]
    # Keep math/arithmetic MCQs untouched
    if any(str(m.get("origin") or "") == "arithmetic" for m in existing_mcqs):
        return slides

    official_mcqs = [m for m in existing_mcqs if str(m.get("origin") or "") == "answer key"]
    vocab_mcqs = [m for m in existing_mcqs if str(m.get("origin") or "") != "answer key"]

    # Prefer vocab MCQs whose word was NOT already solved in the Worked Example slide
    if worked_word_key:
        non_worked = [
            m for m in vocab_mcqs
            if worked_word_key not in _norm_key(str(m.get("q") or ""))
        ]
        if len(non_worked) >= 2:
            vocab_mcqs = non_worked

    # Target: up to 2 vocab MCQs + 1-2 comprehension MCQs = 3-4 total (up to 5 with official past questions)
    target_vocab = 2 if not poem else min(3, len(vocab_mcqs))
    selected_vocab: list[dict[str, Any]] = []
    used_option_sets: set[frozenset[str]] = {
        frozenset(_norm_key(o) for o in (m.get("options") or []))
        for m in official_mcqs
    }

    # Build a diverse meaning pool for non-identical distractor sets
    all_meanings = [m for _, m in vocab_pairs if m]
    for fallback_m in _MR_MEANING_FALLBACKS:
        if _norm_key(fallback_m) not in {_norm_key(x) for x in all_meanings}:
            all_meanings.append(fallback_m)

    for v_idx, raw_mcq in enumerate(vocab_mcqs):
        if len(selected_vocab) >= target_vocab:
            break
        mcq = dict(raw_mcq)
        opts = [str(o) for o in (mcq.get("options") or [])]
        ans = mcq.get("answer")
        if isinstance(ans, int) and 1 <= ans <= len(opts) and len(opts) == 4:
            correct_text = opts[ans - 1]
            opt_set = frozenset(_norm_key(o) for o in opts)
            # Preserve printed/past-paper options verbatim; only rebuild synthesized options on collision.
            is_printed = bool(mcq.get("question_ref")) or str(mcq.get("origin") or "") == "answer key"
            if not is_printed and opt_set in used_option_sets:
                correct_key = _norm_key(correct_text)
                stride = 2 if v_idx % 2 == 1 else 1
                pool = [m for m in all_meanings if _norm_key(m) != correct_key]
                rebuilt_distractors: list[str] = []
                used_dk = {correct_key}
                start = (v_idx * 3 + 1) % max(1, len(pool))
                for step in range(len(pool)):
                    cand = pool[(start + step * stride) % len(pool)]
                    ck = _norm_key(cand)
                    if ck not in used_dk:
                        used_dk.add(ck)
                        rebuilt_distractors.append(cand)
                    if len(rebuilt_distractors) == 3:
                        break
                if len(rebuilt_distractors) == 3:
                    new_opts, new_pos = order_generated_options(
                        str(mcq.get("q") or ""),
                        [*rebuilt_distractors, correct_text],
                        correct_text,
                    )
                    new_set = frozenset(_norm_key(o) for o in new_opts)
                    if new_set not in used_option_sets:
                        cand_mcq = {**mcq, "options": new_opts, "answer": new_pos + 1, "answer_text": [correct_text]}
                        if _slide_visible_words(cand_mcq) <= MAX_VISIBLE_WORDS:
                            mcq = cand_mcq
                            opts = new_opts
                            ans = new_pos + 1
                            opt_set = new_set

            # Rebuild say cleanly with @why explanation if missing
            why_text = str(mcq.get("why") or "").strip()
            if not why_text:
                why_text = f"पाठातील शब्दार्थानुसार ‘{_strip_end_punct(correct_text)}’ हा अचूक अर्थ आहे."
            thinking_seconds = int(mcq.get("thinking_seconds") or 6)
            say: list[Any] = [f"@q q:{_spoken_safe(str(mcq.get('q') or ''), lang)}|0.55"]
            for o_idx, opt in enumerate(opts, 1):
                say.append(f"@o{o_idx} n:पर्याय {_MR_ORDINAL_WORDS[o_idx]}: {_spoken_safe(opt, lang)}|0.3")
            say.append({"timer": thinking_seconds})
            say.append(f"@ans ans:बरोबर उत्तर पर्याय {_MR_ORDINAL_WORDS[ans]}, {_spoken_safe(correct_text, lang)}.|0.5")
            say.append(f"@why ex:{_spoken_safe(why_text, lang)}|0.5")
            mcq["why"] = why_text
            mcq["say"] = say
            mcq.setdefault("tag", "शब्दार्थ प्रश्न")
            used_option_sets.add(opt_set)
        selected_vocab.append(mcq)

    # Add 1-2 comprehension MCQs for prose lessons
    comp_mcqs: list[dict[str, Any]] = []
    if not poem and existing_mcqs:
        desired_comp = max(0, min(2, 4 - len(official_mcqs) - len(selected_vocab)))
        comp_mcqs = _build_comprehension_mcqs(
            outline=outline,
            existing_mcq_template=existing_mcqs[0],
            canonical_title=canonical_title,
            language=language,
            max_count=desired_comp,
            used_option_sets=used_option_sets,
            start_seq=len(slides),
        )

    final_mcqs = [*official_mcqs[:2], *selected_vocab, *comp_mcqs]
    max_total = 5 if official_mcqs else 4
    final_mcqs = final_mcqs[:max_total]
    if not final_mcqs:
        return slides

    # Preserve chapter marker on the first MCQ slide only
    first_chapter = existing_mcqs[0].get("chapter")
    for idx, m in enumerate(final_mcqs):
        if idx == 0 and first_chapter:
            m["chapter"] = first_chapter
        elif idx > 0:
            m.pop("chapter", None)

    first_idx = mcq_indices[0]
    mcq_set = set(mcq_indices)
    rebuilt: list[dict[str, Any]] = []
    inserted = False
    for idx, sl in enumerate(slides):
        if idx in mcq_set:
            if not inserted and idx == first_idx:
                rebuilt.extend(final_mcqs)
                inserted = True
            continue
        rebuilt.append(sl)
    return rebuilt


def _collapse_recap_slides(slides: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Collapse multiple recap/quick_revision slides into a single recap slide to prevent audio double-play."""
    recap_indices = [
        i for i, s in enumerate(slides)
        if s.get("kind") == "recap" or s.get("section_id") in ("revision", "quick_revision")
    ]
    if len(recap_indices) <= 1:
        return slides

    primary = dict(slides[recap_indices[0]])
    derived_ids: list[str] = []
    for i in recap_indices:
        sl = slides[i]
        for did in sl.get("derived_from") or []:
            if did and did not in derived_ids:
                derived_ids.append(str(did))
        cid = str(sl.get("content_id") or "")
        if cid and cid not in derived_ids:
            derived_ids.append(cid)
    if derived_ids:
        primary["derived_from"] = derived_ids

    keep_idx = recap_indices[0]
    drop_set = set(recap_indices[1:])
    return [primary if i == keep_idx else s for i, s in enumerate(slides) if i not in drop_set]


def _synthesize_recap_slide(
    slide: dict[str, Any],
    all_slides: list[dict[str, Any]],
    *,
    canonical_title: str,
    language: str,
    poem: bool,
) -> str:
    """Replace verbatim bullet repetition on the recap slide with chapter-specific takeaways (zero audio duplication).

    Returns a chapter-specific checklist_body string for the right-pane callout.
    """
    lang = _lang_bucket(language)
    vocab_pairs: list[tuple[str, str]] = []
    mcq_count = 0
    worked_count = 0
    concept_texts: list[str] = []

    for other in all_slides:
        if other is slide:
            continue
        kind = other.get("kind")
        sec = str(other.get("section_id") or "")
        if kind in ("mcq", "practice"):
            mcq_count += 1
        elif kind == "steps":
            has_pair = False
            for r in other.get("rows") or []:
                if isinstance(r, dict) and isinstance(r.get("pair"), list) and len(r["pair"]) == 2:
                    vocab_pairs.append((str(r["pair"][0]).strip(), str(r["pair"][1]).strip()))
                    has_pair = True
            if not has_pair and sec == "how_its_asked":
                worked_count += 1
        elif kind == "text":
            for b in other.get("body") or []:
                concept_texts.append(str(b))

    keywords = _extract_content_words(
        concept_texts,
        exclude={w.strip(_PUNCT_STRIP).casefold() for w in canonical_title.split()},
    )
    points: list[str] = []
    short_title = " ".join(canonical_title.split()[:3])

    if lang == "mr":
        genre = "कविता" if poem else "पाठ"
        if keywords:
            kw_hint = ", ".join(keywords[:2])
            points.append(f"‘{short_title}’: {kw_hint} प्रसंग")
        else:
            points.append(f"‘{short_title}’ {genre}: मुख्य भावार्थ")
        if vocab_pairs:
            sample = ", ".join(w for w, _ in vocab_pairs[:2])
            points.append(f"{len(vocab_pairs)} शब्दार्थ ({sample})")
        elif concept_texts:
            points.append(f"{len(concept_texts)} मुख्य मुद्दे उजळणी")
        if mcq_count and worked_count:
            points.append(f"१ उदाहरण व {mcq_count} सराव प्रश्न")
        elif mcq_count:
            points.append(f"{mcq_count} सराव प्रश्न पुन्हा सोडवा")
        else:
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
        elif concept_texts:
            points.append(f"Review {len(concept_texts)} core ideas")
        if mcq_count:
            points.append(f"Re-try {mcq_count} MCQs")
        points.append("Spot keywords before answering")

    # Deduplicate points and keep <= 3 concise bullets (<= 10 words each, total slide <= 25 words)
    deduped_points: list[str] = []
    seen_pt: set[str] = set()
    for pt in points:
        pk = _norm_key(pt)
        if pk and pk not in seen_pt:
            seen_pt.add(pk)
            deduped_points.append(_trim_to_words(pt, 8).rstrip("."))
        if len(deduped_points) == 3:
            break

    slide["kind"] = "recap"
    slide["points"] = deduped_points
    slide["heading"] = (
        "मुख्य मुद्दे" if lang == "mr"
        else ("मुख्य बिंदु" if lang == "hi" else "Key Takeaways")
    )

    say: list[Any] = []
    spoken_seen: set[str] = set()
    for idx, pt in enumerate(deduped_points, 1):
        spoken_pt = _spoken_safe(pt, lang)
        sk = _norm_key(spoken_pt)
        if sk in spoken_seen:
            continue
        spoken_seen.add(sk)
        say.append(f"@p{idx} n:{spoken_pt}|0.55")
    if slide.get("next"):
        spoken_next = _spoken_safe(str(slide["next"]), lang)
        if _norm_key(spoken_next) not in spoken_seen:
            say.append(f"@next ex:{spoken_next}|0.45")
    slide["say"] = say

    if lang == "mr":
        if vocab_pairs:
            w_sample = ", ".join(w for w, _ in vocab_pairs[:2])
            return f"‘{short_title}’ साठी भावार्थ, ‘{w_sample}’ शब्दार्थ आणि {mcq_count or 3} सराव प्रश्न पुन्हा सोडवा."
        return f"‘{short_title}’ चा मुख्य भावार्थ आणि सराव प्रश्नांची झटपट उजळणी करा."
    return f"Review '{short_title}': core theme, key terms, and {mcq_count or 3} timed MCQs."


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
    """Attach Sprint 14/15 VLP 2.0 intelligence, 6-part Marathi rebalancing, and visual intents."""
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

    # 1. Consolidate fragmented 1-line prose key_points into cohesive Story Summary (3-4 bullets)
    slides = _consolidate_story_summary_slides(slides, language=language, poem=poem)

    # 2. Repack vocabulary into balanced even card grids (4 or 6 cards) + natural pauses between cards
    slides, reserved_pair, all_vocab_pairs = _rebalance_vocab_slides(slides, language=language)

    # 3. Replace generic syllabus how_its_asked slide with 1 concrete chapter-grounded worked example;
    # drop any leftover shared filler slide instead of keeping it.
    slides, worked_word_key = _replace_how_its_asked_with_worked_example(
        slides,
        vocab_pairs=all_vocab_pairs,
        reserved_pair=reserved_pair,
        canonical_title=canonical_title,
        language=language,
    )
    slides = [
        s for s in slides
        if str(s.get("heading") or "").strip() not in (
            "परीक्षेत प्रश्न कसे विचारतात?",
            "Question types in this exam",
        )
    ]

    # 4. Rebalance practice MCQs to 3-4 mixed questions (vocab + comprehension) with diverse distractors
    slides = _rebalance_practice_mcqs(
        slides,
        outline=outline,
        vocab_pairs=all_vocab_pairs,
        worked_word_key=worked_word_key,
        canonical_title=canonical_title,
        language=language,
        poem=poem,
    )

    # 5. Collapse duplicate recap/quick_revision slides into 1 single recap slide (fixes 3:01-3:10 double-play)
    slides = _collapse_recap_slides(slides)

    # Collect chapter-level keywords for grounded callouts
    chapter_keywords = _extract_content_words(
        [
            str(b)
            for s in slides
            if s.get("section_id") == "key_points"
            for b in (s.get("body") or [])
        ],
        exclude={w.strip(_PUNCT_STRIP).casefold() for w in canonical_title.split()},
    )

    # 6. Attach VLP 2.0 pedagogy stages, layout families, visual intents, and single recap synthesis
    for slide in slides:
        kind = str(slide.get("kind") or "text")
        section_id = str(slide.get("section_id") or "")
        rows = slide.get("rows") or []
        has_pairs = kind == "steps" and any(isinstance(r, dict) and r.get("pair") for r in rows)

        if kind == "hook":
            _rebalance_hook_slide(slide, canonical_title=canonical_title, language=language, poem=poem)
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
                    slide,
                    section_id=section_id,
                    canonical_title=canonical_title,
                    language=language,
                    poem=poem,
                    vocab_pairs=all_vocab_pairs,
                    chapter_keywords=chapter_keywords,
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
        elif kind == "recap" or section_id in ("revision", "quick_revision"):
            stage = "recap"
            layout_family = "takeaway_checklist"
            checklist_body = _synthesize_recap_slide(
                slide, slides, canonical_title=canonical_title, language=language, poem=poem,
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
                    slide,
                    section_id=section_id,
                    canonical_title=canonical_title,
                    language=language,
                    poem=poem,
                    vocab_pairs=all_vocab_pairs,
                    chapter_keywords=chapter_keywords,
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

    lesson_data["slides"] = slides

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
