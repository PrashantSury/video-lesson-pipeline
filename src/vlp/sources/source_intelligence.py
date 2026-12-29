"""Deterministic source extraction, classification, objective mapping, and previous-paper answer verification.

Reuses vlp.source_pages (checksum-cached OCR/text extraction), vlp.answer_keys (official answer keys),
and vlp.syllabus (official syllabus catalog). No AI authoring, no new dependencies, and no hardcoded
lesson content for individual objectives.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

from vlp.config import Series
from vlp.sources import answer_keys
from vlp.sources.source_pages import SUBTOPIC_PAGE_TERMS, pdf_page_texts
from vlp.util import atomic_write_json

SCHEMA_VERSION = 5

ITEM_KINDS: tuple[str, ...] = (
    "definition",
    "rule",
    "concept_explanation",
    "example",
    "worked_example",
    "exception",
    "common_mistake",
    "practice_question",
    "previous_paper_question",
    "answer_explanation",
    "illustration",
    "supporting_passage",
)

VERIFICATION_STATUSES: tuple[str, ...] = (
    "available_file",
    "candidate",
    "verified",
    "unverified_no_key",
    "mismatch_missing_question",
    "conflicting",
    "ambiguous_key",
)

# Canonical subject alias table aligned with vlp.subject_strategies and exam_profiles.
_CANONICAL_SUBJECT_ALIASES: dict[str, str] = {
    "marathi": "marathi",
    "mr": "marathi",
    "मराठी": "marathi",
    "marathi_poetry": "marathi",
    "marathi_prose": "marathi",
    "first_language": "marathi",
    "mathematics": "mathematics",
    "maths": "mathematics",
    "math": "mathematics",
    "arithmetic": "mathematics",
    "गणित": "mathematics",
    "iq": "iq",
    "intelligence": "iq",
    "mental_ability": "iq",
    "mental_ability_test": "iq",
    "reasoning": "iq",
    "mat": "iq",
    "बुद्धिमापन": "iq",
    "english": "english",
    "en": "english",
    "second_language": "english",
    "third_language": "english",
    "language": "english",
    "science": "science",
    "general_science": "science",
    "evs": "science",
    "विज्ञान": "science",
}

# Backward-compatible Marathi official syllabus objective IDs.
_MARATHI_CONCEPT_FAMILIES: dict[str, str] = {
    "1.1": "comprehension_passage",
    "1.2": "comprehension_poetry",
    "1.3": "comprehension_dialogue",
    "1.4": "coherent_paragraph",
    "1.5": "comprehension_advertisement",
    "2.1": "synonyms",
    "2.2": "antonyms",
    "2.3": "collective_nouns",
    "2.4": "one_word_substitution",
    "2.5": "figurative_words",
    "2.6": "compound_words",
    "2.7": "word_puzzles",
    "2.8": "homonyms_multiple_meanings",
    "2.9": "letter_rearrangement",
    "2.10": "animal_young_home_sound",
    "2.11": "proverbs",
    "2.12": "idioms",
    "3.1": "alphabet_order",
    "3.2": "dictionary_order",
    "3.3": "parts_of_speech",
    "3.4": "gender",
    "3.5": "number_singular_plural",
    "3.6": "tense",
    "3.7": "punctuation",
    "3.8": "subject_predicate",
    "3.9": "spelling_orthography",
    "3.10": "prefix_suffix",
    "4": "language_general_knowledge",
}

# Reusable, configuration-driven concept-family strategy contracts keyed by canonical subject.
# Never hardcodes class, exam, paper, or series IDs; unsupported subjects/concepts report explicitly.
CONCEPT_FAMILY_STRATEGIES: dict[str, dict[str, Any]] = {
    "marathi": {
        "strategy_id": "marathi",
        "registered_ids": _MARATHI_CONCEPT_FAMILIES,
        "keyword_rules": (
            ("comprehension_passage", ("उतारा", "उताऱ्या", "गद्य", "passage")),
            ("comprehension_poetry", ("कविता", "पद्य", "काव्य", "poem", "poetry")),
            ("comprehension_dialogue", ("संवाद", "dialogue")),
            ("coherent_paragraph", ("परिच्छेद", "सुसंगत", "paragraph")),
            ("comprehension_advertisement", ("जाहिरात", "बातमी", "advertisement")),
            ("synonyms", ("समानार्थी", "पर्यायवाची", "synonym")),
            ("antonyms", ("विरुद्धार्थी", "antonym", "opposite")),
            ("collective_nouns", ("समूहदर्शक", "collective")),
            ("one_word_substitution", ("शब्दसमूहा", "एक शब्द", "one word")),
            ("figurative_words", ("अलंकारिक", "figurative")),
            ("compound_words", ("जोडशब्द", "समास", "compound")),
            ("word_puzzles", ("कोडी", "puzzle")),
            ("homonyms_multiple_meanings", ("भिन्न अर्थ", "अनेकार्थी", "homonym")),
            ("letter_rearrangement", ("अक्षर जुळवून", "अक्षरांपासून", "rearrangement")),
            ("animal_young_home_sound", ("पिलू", "घर", "ध्वनी", "प्राणी")),
            ("proverbs", ("म्हणी", "म्हण", "proverb")),
            ("idioms", ("वाक्प्रचार", "idiom")),
            ("alphabet_order", ("वर्णानुक्रम", "alphabet")),
            ("dictionary_order", ("शब्दकोश", "dictionary")),
            ("parts_of_speech", ("शब्दांच्या जाती", "नाम", "सर्वनाम", "विशेषण", "क्रियापद")),
            ("gender", ("लिंग", "पुल्लिंग", "स्त्रीलिंग", "gender")),
            ("number_singular_plural", ("वचन", "एकवचन", "अनेकवचन")),
            ("tense", ("काळ", "वर्तमानकाळ", "भूतकाळ", "भविष्यकाळ", "tense")),
            ("punctuation", ("विरामचिन्हे", "punctuation")),
            ("subject_predicate", ("उद्देश्य", "विधेय", "वाक्यांचे")),
            ("spelling_orthography", ("शुद्धलेखन", "शुद्ध - अशुद्ध", "अशुद्ध")),
            ("prefix_suffix", ("प्रत्यय", "उपसर्ग", "prefix", "suffix")),
            ("language_general_knowledge", ("भाषाविषयक", "सामान्यज्ञान")),
        ),
    },
    "mathematics": {
        "strategy_id": "mathematics",
        "registered_ids": {},
        "keyword_rules": (
            ("number_system", (
                "number work", "number system", "place value", "roman", "numeral",
                "odd", "even", "prime", "divisibility",
                "संख्याज्ञान", "संख्या", "रोमन", "स्थानिक किंमत", "सम", "विषम", "मूळ",
            )),
            ("number_operations", (
                "addition", "subtraction", "multiplication", "division", "bodmas",
                "simplification", "operation", "arithmetic",
                "बेरीज", "वजाबाकी", "गुणाकार", "भागाकार", "पदावली", "क्रिया",
            )),
            ("fractions", ("fraction", "mixed number", "equivalent fraction", "अपूर्णांक")),
            ("decimals", ("decimal", "दशांश")),
            ("factors_multiples", ("lcm", "hcf", "gcd", "factor", "multiple", "विभाज्य", "विभाजक", "मसावि", "लसावि")),
            ("ratio_proportion_percentage", (
                "ratio", "proportion", "percentage", "profit", "loss", "simple interest",
                "average", "unitary", "speed", "distance",
                "शेकडेवारी", "नफा", "तोटा", "सरळव्याज", "सरासरी", "गुणोत्तर",
            )),
            ("measurement", (
                "measurement", "length", "mass", "weight", "capacity", "time", "calendar",
                "money", "currency", "coin", "मापन", "लांबी", "वस्तुमान", "धारकता", "कालमापन", "नाणी", "नोटा",
            )),
            ("geometry", (
                "geometry", "angle", "triangle", "circle", "quadrilateral", "perimeter",
                "area", "volume", "symmetry", "line",
                "भूमिती", "कोन", "त्रिकोण", "चौकोन", "वर्तुळ", "परिमिती", "क्षेत्रफळ",
            )),
            ("data_handling", ("pictograph", "bar graph", "data", "chart", "graph", "चित्रालेख", "स्तंभालेख")),
            ("algebra_patterns", ("pattern", "equation", "algebra", "expression", "आकृतिबंध", "समीकरण")),
        ),
    },
    "iq": {
        "strategy_id": "iq",
        "registered_ids": {},
        "keyword_rules": (
            ("comprehension_following_instructions", (
                "comprehension", "instruction", "following directions", "आकलन", "सूचनापालन",
            )),
            ("classification_odd_one_out", (
                "classification", "odd one out", "odd man out", "odd figure", "वर्गीकरण", "गटात न बसणारे",
            )),
            ("series_completion", (
                "series", "sequence", "number series", "letter series", "figure series",
                "क्रमसंबंध", "मालिका", "संख्यामालिका", "अक्षरमालिका",
            )),
            ("analogy", ("analogy", "correlation", "relationship", "समसंबंध", "सहसंबंध")),
            ("coding_decoding", ("coding", "decoding", "code language", "सांकेतिक भाषा", "सांकेतिक")),
            ("mirror_water_reflection", ("mirror", "water image", "reflection", "आरशातील", "पाण्यातील", "प्रतिबिंब")),
            ("spatial_figures", (
                "embedded figure", "paper folding", "paper cutting", "pattern completion",
                "figure matching", "geometric figure", "space visualization",
                "लपलेली आकृती", "घडी", "कात्रण", "आकृती पूर्ण",
            )),
            ("logical_puzzles", (
                "calendar", "clock", "venn", "blood relation", "direction", "ranking",
                "seating", "puzzle", "logic", "reasoning",
                "तर्कसंगती", "अनुमान", "दिनदर्शिका", "दिशा", "नातेसंबंध", "रांगेतील",
            )),
            ("rhythmic_arrangement", ("rhythmic", "arrangement", "लयबद्ध")),
        ),
    },
    "english": {
        "strategy_id": "english",
        "registered_ids": {},
        "keyword_rules": (
            ("letters_and_phonics", ("alphabet", "letter", "phonics", "sound", "vowel", "consonant", "alphabetical")),
            ("vocabulary", (
                "vocabulary", "synonym", "antonym", "opposite", "homophone", "word building",
                "word register", "word puzzle", "rhyming", "contraction", "compound word",
                "spelling", "prefix", "suffix",
            )),
            ("grammar_parts_of_speech", (
                "grammar", "noun", "pronoun", "verb", "adjective", "adverb", "preposition",
                "conjunction", "article", "parts of speech", "gender", "singular", "plural",
                "tense", "punctuation", "sentence", "subject", "predicate",
            )),
            ("reading_comprehension", (
                "comprehension", "passage", "prose", "story", "poem", "poetry",
                "dialogue", "notice", "advertisement", "reading",
            )),
            ("language_functions", (
                "greeting", "request", "permission", "conversation", "riddle", "proverb",
                "idiom", "time", "calendar", "creative thinking", "language",
            )),
        ),
    },
    "science": {
        "strategy_id": "science",
        "registered_ids": {},
        "keyword_rules": (
            ("living_world", (
                "living", "plant", "animal", "ecosystem", "habitat", "cell", "nutrition", "body", "health", "food",
            )),
            ("matter_and_materials", (
                "matter", "solid", "liquid", "gas", "acid", "base", "metal", "mixture", "separation", "material",
            )),
            ("force_energy_motion", (
                "force", "motion", "work", "energy", "light", "sound", "electricity", "magnet", "heat",
            )),
            ("earth_and_space", (
                "earth", "solar", "weather", "climate", "water", "air", "soil", "environment", "natural resource",
            )),
        ),
    },
}

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

# Patterns for deterministic item classification on non-paper sources (textbook, notes, syllabus).
_CLASSIFICATION_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("definition", ("व्याख्या", "म्हणजे", "असे म्हणतात", "definition", "means")),
    ("rule", ("नियम", "लक्षात ठेवा", "सूत्र", "rule:", "remember:")),
    ("exception", ("अपवाद", "exception")),
    ("common_mistake", ("चूक", "चुका", "गोंधळ", "काळजी घ्या", "common mistake", "trap")),
    ("worked_example", ("सोडवलेले उदाहरण", "उकल", "रीती", "worked example", "solution:")),
    ("example", ("उदा.", "उदाहरण", "उदाहरणे", "उदाहरणार्थ", "e.g.", "example:")),
    ("illustration", ("आकृती", "चित्र", "तक्ता", "कोष्टक", "figure", "diagram")),
    ("answer_explanation", ("स्पष्टीकरण", "उत्तर स्पष्टीकरण", "explanation:")),
    ("concept_explanation", ("संकल्पना", "माहिती", "परिचय", "concept:")),
)

_OCR_TRAILING_NOISE = re.compile(
    r"(?:\s+(?:ट्ट|ट्र|डं|शड|श्र|डर|की|वि|शं|व्य|टर|>>+|>>>+|व:|र\.|व,|"
    r"[0-9\u0966-\u096F]+%|[0-9\u0966-\u096F]+%?\)|[0-9][\u0966-\u096F]{2,}|र|द))+$"
)
_FOOTER_NOISE = re.compile(
    r"(?:कच्च्या कामासाठी फक्त|0101-[^\s]+|P\.?T\.?O\.?|\b7\.1\.0\b|म\.1\.0\.|€गाठि)",
    re.I,
)
_EMBEDDED_NEXT_Q_RE = re.compile(
    r"(?:\b0101-[^\s]+|कच्च्या कामासाठी फक्त|P\.?T\.?O\.?|म\.1\.0\.|\b7\.1\.0\b|"
    r"\b[0-9\u0966-\u096F]{1,2}\.\s+(?:पुढील|खालील|choose|which|find))",
    re.I,
)
_QUESTION_START = re.compile(
    r"^(?:[^\d\u0966-\u096F(\n]{0,18}?)(?:(?:Q|प्र)\.?\s*)?([0-9\u0966-\u096F]{1,3})\.\s+(.+)$"
)
_OPTION_MARKER = re.compile(
    r"(?:^|\s)(?:"
    r"\(([1-4\u0967-\u096A])\)"  # printed marker: (1)
    r"|([1-4\u0967-\u096A])\)"  # OCR dropped the opening bracket: 2)
    r"|\(\s*[)\u2018\u2019\u201c\u201d\u0027\u0022\]]"  # OCR dropped the digit: ()
    r"|[\u2018\u2019\u201c\u201d]\)"  # OCR mangled the whole marker: \u201c)
    r")\s*"
)
_DEVANAGARI_OPTION_DIGITS = {"१": 1, "२": 2, "३": 3, "४": 4}
_PASSAGE_HEADER = re.compile(
    r"प्रश्[\u200d]?न\s*क्र\.?\s*([0-9\u0966-\u096F]{1,3})\s*(?:ते|to|-)\s*([0-9\u0966-\u096F]{1,3})",
    re.I,
)
_SECTION_RANGE_HINT = re.compile(
    r"(?:प्रथम\s*भाषा|मराठी|Marathi)[^.\n]{0,40}?([0-9\u0966-\u096F]{1,2})\s*(?:ते|to|-)\s*([0-9\u0966-\u096F]{1,3})",
    re.I,
)
_SECTION2_STOP = re.compile(
    r"(?:SECTION\s*[-–]?\s*II|विभाग\s*[-–]?\s*(?:II|2|२)|MATHEMATICS|\$5701|१॥५॥)",
    re.I,
)
_PRINTED_PAGE_RE = re.compile(r"(?:पृष्ठ|page)\s*[:\-]?\s*([0-9\u0966-\u096F]{1,3})", re.I)


def _to_ascii_digits(text: str) -> str:
    return text.translate(_DEVANAGARI_DIGITS)


def file_sha256(path: Path) -> str:
    """Return full SHA-256 hex digest of a file, or empty string if unreadable."""
    try:
        h = hashlib.sha256()
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return ""


def _cache_dir(cache_root: Path) -> Path:
    override = os.environ.get("VLP_SOURCE_INTELLIGENCE_CACHE")
    candidates = [Path(override)] if override else [cache_root / "output" / ".cache" / "source-intelligence"]
    for path in candidates:
        try:
            path.mkdir(parents=True, exist_ok=True)
            return path
        except OSError:
            continue
    return candidates[-1]


def _read_source_pages(path: Path, cache_root: Path, *, ocr_lang: str = "mar") -> tuple[list[str], str]:
    """Read source pages as text, reusing vlp.source_pages.pdf_page_texts for PDFs."""
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return pdf_page_texts(path, cache_root, ocr_lang=ocr_lang), "pdf_page_texts"
    if suffix in (".txt", ".md"):
        try:
            raw = path.read_text(encoding="utf-8")
        except OSError:
            return [], "text_read_error"
        pages = [p.strip() for p in re.split(r"\f|\n---+\n", raw) if p.strip()]
        return (pages or ([raw] if raw.strip() else [])), "plain_text"
    if suffix == ".json":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return [], "json_read_error"
        return [json.dumps(data, ensure_ascii=False)], "json_read"
    return [], "unsupported_format"


def canonical_subject_name(subject: str, *, language: str = "") -> str:
    """Normalize a subject slug or alias into a canonical subject strategy key."""
    norm = subject.strip().lower().replace("-", "_").replace(" ", "_")
    if norm == "language":
        lang = language.strip().lower()[:2]
        if lang == "mr":
            return "marathi"
        if lang == "en":
            return "english"
    return _CANONICAL_SUBJECT_ALIASES.get(norm, norm)


def resolve_concept_family(
    objective_id: str,
    objective_title: str = "",
    *,
    subject: str = "",
    topic: str = "",
    language: str = "",
) -> dict[str, Any]:
    """Resolve canonical concept family for a syllabus objective via reusable subject strategies.

    Returns {concept_family, supported, status, canonical_subject, strategy_id, reason} so
    unsupported subjects and concept families are reported explicitly instead of silently
    falling back to an inappropriate teaching strategy.
    """
    canonical = canonical_subject_name(subject, language=language)
    obj = str(objective_id or "").strip()
    spec = CONCEPT_FAMILY_STRATEGIES.get(canonical)
    if spec is None:
        return {
            "concept_family": f"unsupported_subject:{canonical or 'unknown'}:{obj or 'unknown'}",
            "supported": False,
            "status": "unsupported_subject",
            "canonical_subject": canonical or "unknown",
            "strategy_id": f"scaffold:{canonical or 'unknown'}",
            "reason": (
                f"Subject '{subject or 'unknown'}' is not registered with an implemented "
                f"subject strategy (no silent fallback)."
            ),
        }

    strategy_id = str(spec["strategy_id"])
    registered_ids: dict[str, str] = spec.get("registered_ids") or {}
    if obj and obj in registered_ids:
        return {
            "concept_family": registered_ids[obj],
            "supported": True,
            "status": "supported",
            "canonical_subject": canonical,
            "strategy_id": strategy_id,
            "reason": f"registered_{canonical}_objective",
        }

    for candidate_text in (objective_title.strip().casefold(), topic.strip().casefold()):
        if not candidate_text:
            continue
        for family, keywords in spec.get("keyword_rules") or ():
            if any(kw.casefold() in candidate_text for kw in keywords):
                return {
                    "concept_family": str(family),
                    "supported": True,
                    "status": "supported",
                    "canonical_subject": canonical,
                    "strategy_id": strategy_id,
                    "reason": f"strategy_{canonical}_keyword_match",
                }

    return {
        "concept_family": f"unsupported:{canonical}:{obj or 'unknown'}",
        "supported": False,
        "status": "unsupported_concept_family",
        "canonical_subject": canonical,
        "strategy_id": strategy_id,
        "reason": (
            f"Objective '{obj}' ({objective_title or 'untitled'}) is not registered in the "
            f"{canonical} concept-family strategy."
        ),
    }


def _clean_line(line: str) -> str:
    cleaned = line.strip()
    footer_m = _FOOTER_NOISE.search(cleaned)
    if footer_m:
        cleaned = cleaned[: footer_m.start()].strip()
    cleaned = _OCR_TRAILING_NOISE.sub("", cleaned).strip()
    return cleaned


def _extract_printed_page(text: str) -> int | None:
    m = _PRINTED_PAGE_RE.search(text)
    if m:
        with contextlib.suppress(ValueError):
            return int(_to_ascii_digits(m.group(1)))
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if lines:
        last = lines[-1]
        if "<" in last or ">" in last:
            nums = re.findall(r"[0-9\u0966-\u096F]{1,3}", last)
            if nums:
                with contextlib.suppress(ValueError):
                    val = int(_to_ascii_digits(nums[-1]))
                    if 1 <= val <= 500:
                        return val
    return None


def _marker_number(match: re.Match[str]) -> int | None:
    raw = match.group(1) or match.group(2)
    if raw is None:
        return None
    return _DEVANAGARI_OPTION_DIGITS.get(raw, int(raw) if raw.isdigit() else None)


def _recover_truncated_question_number(
    cand_q: int,
    last_q: int | None,
    seen_q_nums: set[int],
    max_q: int | None,
) -> int | None:
    """Recover a question number whose leading digit OCR dropped (e.g. ``1.`` for ``11.``).

    Only applies when the read number does not advance past the previous question, the immediately following question
    number has not been seen, and that next number ends with the digits actually read.
    Returns the recovered number, or None when no safe recovery exists.
    """
    # A dropped leading digit makes the number go backwards ("11." read as "1."), whether or
    # not that smaller number appeared earlier in the paper.
    if last_q is None or cand_q > last_q:
        return None
    expected = last_q + 1
    if expected in seen_q_nums or expected <= cand_q:
        return None
    if max_q is not None and expected > max_q:
        return None
    if str(expected).endswith(str(cand_q)) and len(str(expected)) > len(str(cand_q)):
        return expected
    return None


def _parse_options_from_block(lines: list[str]) -> tuple[str, list[str]]:
    """Split a question block into (question_stem, printed_options_in_order).

    Preserves exact printed option order (1, 2, 3, 4); never rotates or reorders options.
    Tolerates OCR damage to the printed markers themselves (``2)`` without the opening
    bracket, or ``()`` without the digit) by inferring the missing marker number from the
    neighbouring printed markers; option text is never invented.
    """
    cleaned = [ln for ln in (_clean_line(raw) for raw in lines) if ln]
    markers: list[tuple[int, int, int | None]] = []  # (line_idx, match_idx, number)
    per_line: list[list[re.Match[str]]] = []
    for li, line in enumerate(cleaned):
        found = list(_OPTION_MARKER.finditer(line))
        per_line.append(found)
        for mi, m in enumerate(found):
            markers.append((li, mi, _marker_number(m)))

    resolved: list[int | None] = [num for _, _, num in markers]
    for i, num in enumerate(resolved):
        if num is not None:
            continue
        prev_num = next((resolved[j] for j in range(i - 1, -1, -1) if resolved[j] is not None), None)
        nxt: tuple[int, int] | None = next(
            ((j, n) for j in range(i + 1, len(resolved)) if (n := resolved[j]) is not None), None
        )
        guess: int | None = None
        if prev_num is not None:
            guess = prev_num + 1
        elif nxt is not None:
            guess = nxt[1] - (nxt[0] - i)
        if guess is not None and 1 <= guess <= 4:
            resolved[i] = guess
    number_at = {(li, mi): resolved[k] for k, (li, mi, _) in enumerate(markers)}

    stem_lines: list[str] = []
    option_map: dict[int, str] = {}
    current_opt: int | None = None

    for li, line in enumerate(cleaned):
        matches = [m for mi, m in enumerate(per_line[li]) if number_at.get((li, mi)) is not None]
        numbers = [number_at[(li, mi)] for mi, m in enumerate(per_line[li]) if number_at.get((li, mi)) is not None]
        if not matches:
            if current_opt is None:
                stem_lines.append(line)
            else:
                if _EMBEDDED_NEXT_Q_RE.search(line):
                    break
                option_map[current_opt] = (option_map[current_opt] + " " + line).strip()
            continue
        prefix = line[: matches[0].start()].strip()
        if prefix:
            if current_opt is None:
                stem_lines.append(prefix)
            else:
                if _EMBEDDED_NEXT_Q_RE.search(prefix):
                    break
                option_map[current_opt] = (option_map[current_opt] + " " + prefix).strip()
        for idx, match in enumerate(matches):
            opt_num = int(numbers[idx] or 0)
            start = match.end()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(line)
            raw_opt_slice = line[start:end]
            stop_m = _EMBEDDED_NEXT_Q_RE.search(raw_opt_slice)
            if stop_m:
                raw_opt_slice = raw_opt_slice[: stop_m.start()]
            opt_text = _clean_line(raw_opt_slice)
            if opt_num not in option_map:
                option_map[opt_num] = opt_text
            elif opt_text:
                option_map[opt_num] = (option_map[opt_num] + " " + opt_text).strip()
            current_opt = opt_num

    stem = " ".join(stem_lines).strip()
    if not option_map:
        return stem, []
    ordered_keys = sorted(option_map.keys())
    options = [option_map[k] for k in ordered_keys]
    return stem, options


def _infer_paper_identity(path: Path, first_page: str = "") -> dict[str, Any]:
    """Infer paper year and set from filename (e.g. 0101_4th_MarathiI-P-1_26_A.pdf -> 2026, A)."""
    stem = path.stem
    year: int | None = None
    set_id: str | None = None

    m4 = re.search(r"(?:^|[_\-\s])(20\d{2})(?:[_\-\s]|$)", stem)
    if m4:
        year = int(m4.group(1))
    else:
        m2 = re.search(r"(?:^|[_\-])(\d{2})(?:[_\-]([A-D]))(?:$|[_\-])", stem, re.I)
        if m2:
            year = 2000 + int(m2.group(1))
            set_id = m2.group(2).upper()

    if set_id is None:
        ms = re.search(r"(?:set[_\-\s]?|[_\-])([A-D])$", stem, re.I)
        if ms:
            set_id = ms.group(1).upper()

    if year is None and first_page:
        mp = re.search(r"(20\d{2})", _to_ascii_digits(first_page))
        if mp:
            year = int(mp.group(1))

    return {
        "paper_file": path.name,
        "year": year,
        "set": set_id,
        "paper_id": f"{year}-{set_id}" if year and set_id else stem,
    }


def _find_matching_answer_keys(
    subject_dir: Path,
    sources_ref: str,
    paper_identity: dict[str, Any],
) -> tuple[str | None, list[str]]:
    """Locate official answer key ref(s) matching a paper year/set."""
    key_dir = subject_dir / "answer-keys"
    if not key_dir.is_dir():
        return None, []
    candidates = sorted(
        p.stem for p in key_dir.iterdir()
        if p.is_file() and not p.is_symlink() and p.suffix.lower() == ".json"
    )
    if not candidates:
        return None, []
    year = paper_identity.get("year")
    set_id = paper_identity.get("set")
    exact_target = f"{year}-{set_id}" if year and set_id else None
    if exact_target:
        exact = [c for c in candidates if c.upper() == exact_target.upper()]
        if len(exact) == 1:
            return f"{sources_ref}/{exact[0]}", [f"{sources_ref}/{c}" for c in exact]
        if len(exact) > 1:
            return None, [f"{sources_ref}/{c}" for c in exact]
    if year:
        by_year = [c for c in candidates if str(year) in c]
        if set_id:
            by_set = [c for c in by_year if re.search(rf"(?:^|[-_]){re.escape(set_id)}(?:$|[-_])", c, re.I)]
            if len(by_set) == 1:
                return f"{sources_ref}/{by_set[0]}", [f"{sources_ref}/{c}" for c in by_set]
            if len(by_set) > 1:
                return None, [f"{sources_ref}/{c}" for c in by_set]
        elif len(by_year) == 1:
            return f"{sources_ref}/{by_year[0]}", [f"{sources_ref}/{by_year[0]}"]
        elif len(by_year) > 1:
            return None, [f"{sources_ref}/{c}" for c in by_year]
    return None, []


def verify_question_answer(
    sources_root: Path,
    *,
    key_ref: str | None,
    candidate_key_refs: list[str],
    question_number: int,
    supplied_answer: int | list[int] | None = None,
) -> dict[str, Any]:
    """Verify a previous-paper question against official answer keys via vlp.answer_keys."""
    if key_ref is None and len(candidate_key_refs) > 1:
        return {
            "verification_status": "ambiguous_key",
            "answer": None,
            "question_ref": None,
            "detail": f"Multiple candidate answer keys matched: {', '.join(candidate_key_refs)}",
        }
    if key_ref is None:
        return {
            "verification_status": "unverified_no_key",
            "answer": None,
            "question_ref": None,
            "detail": "No matching official answer key found in answer-keys/.",
        }
    key_data = answer_keys.load_key(sources_root, key_ref)
    if key_data is None:
        return {
            "verification_status": "unverified_no_key",
            "answer": None,
            "question_ref": {"key": key_ref, "q": question_number},
            "detail": f"Answer key '{key_ref}' could not be loaded.",
        }
    accepted_opts = answer_keys.accepted(key_data["answers"], question_number)
    if accepted_opts is None:
        return {
            "verification_status": "mismatch_missing_question",
            "answer": None,
            "question_ref": {"key": key_ref, "q": question_number},
            "detail": f"Q{question_number} is not present in official key '{key_ref}'.",
        }
    official_val: int | list[int] = accepted_opts[0] if len(accepted_opts) == 1 else accepted_opts
    if supplied_answer is not None:
        supplied_list = supplied_answer if isinstance(supplied_answer, list) else [supplied_answer]
        if sorted(set(supplied_list)) != sorted(set(accepted_opts)):
            return {
                "verification_status": "conflicting",
                "answer": official_val,
                "question_ref": {"key": key_ref, "q": question_number},
                "detail": (
                    f"Supplied answer {supplied_answer} conflicts with official key "
                    f"{key_ref} Q{question_number} = {accepted_opts}."
                ),
            }
    return {
        "verification_status": "verified",
        "answer": official_val,
        "question_ref": {"key": key_ref, "q": question_number},
        "detail": f"Q{question_number} = {accepted_opts} verified against official key '{key_ref}'.",
    }


def _extract_paper_items(
    path: Path,
    pages: list[str],
    checksum: str,
    extraction_method: str,
    *,
    source_kind: str,
    subject_dir: Path,
    sources_root: Path,
    sources_ref: str,
) -> list[dict[str, Any]]:
    """Deterministically extract questions and supporting passages from a previous/practice paper."""
    item_kind = "previous_paper_question" if source_kind == "previous-papers" else "practice_question"
    first_page = pages[0] if pages else ""
    paper_id = _infer_paper_identity(path, first_page)
    key_ref, candidate_keys = (
        _find_matching_answer_keys(subject_dir, sources_ref, paper_id)
        if source_kind == "previous-papers"
        else (None, [])
    )

    min_q = 1
    max_q: int | None = None
    m_range = _SECTION_RANGE_HINT.search(first_page)
    if m_range:
        with contextlib.suppress(ValueError):
            lo = int(_to_ascii_digits(m_range.group(1)))
            hi = int(_to_ascii_digits(m_range.group(2)))
            if 1 <= lo <= hi <= 200:
                min_q, max_q = lo, hi

    items: list[dict[str, Any]] = []
    passages: list[dict[str, Any]] = []
    active_passage: dict[str, Any] | None = None
    current_q: dict[str, Any] | None = None
    seen_q_nums: set[int] = set()
    last_q: int | None = None
    stop_section = False

    def flush_question() -> None:
        nonlocal current_q
        if current_q is None:
            return
        q_num = int(current_q["question_number"])
        stem, options = _parse_options_from_block(current_q["lines"])
        if stem and len(options) >= 2 and q_num not in seen_q_nums:
            seen_q_nums.add(q_num)
            if source_kind == "previous-papers":
                ver = verify_question_answer(
                    sources_root,
                    key_ref=key_ref,
                    candidate_key_refs=candidate_keys,
                    question_number=q_num,
                )
            else:
                ver = {
                    "verification_status": "candidate",
                    "answer": None,
                    "question_ref": None,
                    "detail": "Practice paper question (no official previous-paper key).",
                }
            linked_passage = None
            passage_source = None
            for p in passages:
                if p["q_start"] <= q_num <= p["q_end"]:
                    linked_passage = p["text"]
                    passage_source = p["provenance"]
                    break
            items.append({
                "kind": item_kind,
                "text": stem,
                "question": stem,
                "options": options,
                "option_order_preserved": True,
                "answer": ver["answer"],
                "question_ref": ver["question_ref"],
                "paper_identity": paper_id,
                "supporting_passage": linked_passage,
                "supporting_passage_source": passage_source,
                "verification_detail": ver["detail"],
                "provenance": {
                    "source_document": path.name,
                    "file_path": path.as_posix(),
                    "checksum": checksum,
                    "pdf_page": current_q["pdf_page"],
                    "printed_page": current_q["printed_page"],
                    "question_number": q_num,
                    "extraction_method": extraction_method,
                    "verification_status": ver["verification_status"],
                },
            })
        current_q = None

    for page_idx, page_text in enumerate(pages, 1):
        if stop_section:
            break
        if page_idx == 1 and "प्रश्\u200dनपत्रिका सोडविण्यापूर्वी" in page_text:
            continue
        if page_idx > 2 and _SECTION2_STOP.search(page_text):
            flush_question()
            stop_section = True
            break
        printed_page = _extract_printed_page(page_text)
        for raw_line in page_text.splitlines():
            line = _clean_line(raw_line)
            if not line:
                continue
            pm = _PASSAGE_HEADER.search(line)
            if pm:
                flush_question()
                q_s = int(_to_ascii_digits(pm.group(1)))
                q_e = int(_to_ascii_digits(pm.group(2)))
                active_passage = {
                    "q_start": q_s,
                    "q_end": q_e,
                    "lines": [line],
                    "last_pdf_page": page_idx,
                    "pdf_page": page_idx,
                    "printed_page": printed_page,
                }
                continue

            qm = _QUESTION_START.match(line)
            if qm:
                cand_q = int(_to_ascii_digits(qm.group(1)))
                recovered = _recover_truncated_question_number(cand_q, last_q, seen_q_nums, max_q)
                if recovered is not None:
                    cand_q = recovered
                in_range = cand_q >= min_q and (max_q is None or cand_q <= max_q)
                if in_range and (cand_q not in seen_q_nums):
                    if active_passage is not None:
                        p_text = "\n".join(active_passage["lines"]).strip()
                        passage_source = {
                            "source_document": path.name,
                            "file_path": path.as_posix(),
                            "checksum": checksum,
                            "pdf_page": active_passage["pdf_page"],
                            "last_pdf_page": active_passage["last_pdf_page"],
                            "printed_page": active_passage["printed_page"],
                            "question_number": None,
                            "extraction_method": extraction_method,
                            "verification_status": "candidate",
                        }
                        passages.append({
                            "q_start": active_passage["q_start"],
                            "q_end": active_passage["q_end"],
                            "text": p_text,
                            "provenance": passage_source,
                        })
                        items.append({
                            "kind": "supporting_passage",
                            "text": p_text,
                            "question_range": [active_passage["q_start"], active_passage["q_end"]],
                            "provenance": passage_source,
                        })
                        active_passage = None
                    flush_question()
                    last_q = cand_q
                    current_q = {
                        "question_number": cand_q,
                        "lines": [qm.group(2).strip()],
                        "pdf_page": page_idx,
                        "printed_page": printed_page,
                    }
                    continue
                elif max_q is not None and cand_q > max_q and seen_q_nums:
                    flush_question()
                    stop_section = True
                    break

            if active_passage is not None:
                active_passage["lines"].append(line)
                active_passage["last_pdf_page"] = page_idx
            elif current_q is not None:
                current_q["lines"].append(line)

    flush_question()
    return items


def _classify_paragraph(text: str) -> str:
    low = text.lower()
    for kind, markers in _CLASSIFICATION_RULES:
        if any(m in text or m in low for m in markers):
            return kind
    if re.search(r"[\u0900-\u097F]+\s*[×xX\-–—>]\s*[\u0900-\u097F]+", text):
        return "example"
    return "supporting_passage"


def _split_long_block(block: str, limit: int = 600) -> list[str]:
    """Split a source block into line-aligned pieces of about ``limit`` characters.

    Short blocks are returned unchanged (one piece). No text is dropped.
    """
    lines = [ln for ln in (_clean_line(raw) for raw in block.splitlines()) if ln]
    pieces: list[str] = []
    current: list[str] = []
    size = 0
    for ln in lines:
        if current and size + 1 + len(ln) > limit:
            pieces.append(" ".join(current))
            current, size = [], 0
        current.append(ln)
        size += len(ln) + (1 if size else 0)
    if current:
        pieces.append(" ".join(current))
    return pieces or [" ".join(lines)]


def _extract_general_source_items(
    path: Path,
    pages: list[str],
    checksum: str,
    extraction_method: str,
    *,
    source_kind: str,
) -> list[dict[str, Any]]:
    """Extract and classify candidate educational items from textbook, notes, or syllabus sources."""
    items: list[dict[str, Any]] = []
    for page_idx, page_text in enumerate(pages, 1):
        if not page_text.strip():
            continue
        printed_page = _extract_printed_page(page_text)
        blocks = [b.strip() for b in re.split(r"\n\s*\n", page_text) if b.strip()]
        if not blocks:
            blocks = [page_text.strip()]
        for block in blocks:
            flat = " ".join(_clean_line(ln) for ln in block.splitlines() if _clean_line(ln))
            if len(flat) < 12:
                continue
            # Keep every line of a long block: split (never truncate) so later lines on the
            # same page, e.g. the lower syllabus rows, stay searchable for objective mapping.
            for piece in _split_long_block(block):
                kind = _classify_paragraph(piece)
                items.append({
                    "kind": kind,
                    "source_kind": source_kind,
                    "text": piece,
                    "provenance": {
                        "source_document": path.name,
                        "file_path": path.as_posix(),
                        "checksum": checksum,
                        "pdf_page": page_idx,
                        "printed_page": printed_page,
                        "question_number": None,
                        "extraction_method": extraction_method,
                        "verification_status": "candidate",
                    },
                })
    return items


def extract_source_file(
    path: Path,
    *,
    source_kind: str,
    cache_root: Path,
    subject_dir: Path,
    sources_root: Path,
    sources_ref: str,
    ocr_lang: str = "mar",
    force: bool = False,
) -> dict[str, Any]:
    """Extract & classify educational items from one source file with SHA-256 checksum cache invalidation."""
    checksum = file_sha256(path)
    if not checksum:
        return {
            "source_document": path.name,
            "file_path": path.as_posix(),
            "source_kind": source_kind,
            "checksum": "",
            "cache_hit": False,
            "items": [],
        }

    key_digest = ""
    if source_kind == "previous-papers":
        key_dir = subject_dir / "answer-keys"
        if key_dir.is_dir():
            parts = [
                f"{p.name}:{file_sha256(p)[:12]}"
                for p in sorted(key_dir.iterdir())
                if p.is_file() and p.suffix.lower() == ".json"
            ]
            if parts:
                key_digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:12]

    cache_key = f"{checksum[:20]}-{source_kind}-{ocr_lang}-s{SCHEMA_VERSION}" + (f"-k{key_digest}" if key_digest else "")
    cache_path = _cache_dir(cache_root) / f"{cache_key}.json"

    if not force and cache_path.is_file():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if (
                isinstance(cached, dict)
                and cached.get("checksum") == checksum
                and cached.get("schema_version") == SCHEMA_VERSION
                and cached.get("file_path") == path.as_posix()
            ):
                cached["cache_hit"] = True
                return cached
        except (OSError, ValueError):
            pass

    pages, method = _read_source_pages(path, cache_root, ocr_lang=ocr_lang)
    if source_kind in ("previous-papers", "practice-papers"):
        items = _extract_paper_items(
            path,
            pages,
            checksum,
            method,
            source_kind=source_kind,
            subject_dir=subject_dir,
            sources_root=sources_root,
            sources_ref=sources_ref,
        )
    else:
        items = _extract_general_source_items(
            path,
            pages,
            checksum,
            method,
            source_kind=source_kind,
        )

    record = {
        "schema_version": SCHEMA_VERSION,
        "source_document": path.name,
        "file_path": path.as_posix(),
        "source_kind": source_kind,
        "checksum": checksum,
        "page_count": len(pages),
        "extraction_method": method,
        "cache_hit": False,
        "items": items,
    }
    with contextlib.suppress(OSError):
        atomic_write_json(cache_path, record)
    return record


# Ordinary words that appear inside official sub-topic titles but are common across unrelated
# textbook pages and questions (e.g. "अर्थ", "तयार", "क्रम"). Matching on them alone attaches
# unrelated candidate pages, so title tokens are only added when they are distinctive.
_GENERIC_TITLE_TOKENS: frozenset[str] = frozenset({
    "त्यावर",
    "सुसंगत",
    "वाक्यांचा",
    "एकाच",
    "शब्दाचे",
    "भिन्न",
    "अर्थ",
    "शोधणे",
    "अक्षर",
    "जुळवून",
    "तयार",
    "करणे",
    "पिलू",
    "दर्शक",
    "ध्वनी",
    "शब्दांचा",
    "क्रम",
    "लावणे",
    "शब्दांच्या",
    "जाती",
    "वाक्यांचे",
    "शुद्ध",
    "घटित",
    "भाषाविषयक",
    "सामान्यज्ञान",
})


def _objective_terms(row: dict[str, Any], *, canonical_subject: str = "") -> tuple[str, ...]:
    obj_id = str(row.get("id") or "").strip()
    terms: list[str] = list(SUBTOPIC_PAGE_TERMS.get(obj_id, ())) if canonical_subject in ("", "marathi") else []
    title = str(row.get("objective") or "").strip()
    if title:
        for tok in re.findall(r"[\u0900-\u097F]{4,}|[A-Za-z]{3,}", title):
            if tok in _GENERIC_TITLE_TOKENS:
                continue
            if tok.casefold() in ("with", "from", "that", "this", "based", "questions", "question", "using", "into", "about"):
                continue
            if tok not in ("आधारित", "प्रश्न", "शब्द", "वाक्य", "ओळखा", "वापर") and tok not in terms:
                terms.append(tok)
    return tuple(terms)


# Syllabus objectives whose questions are answered from a printed passage, poem, dialogue,
# paragraph, or advertisement rather than from the question stem alone.
_COMPREHENSION_TITLE_MARKERS: tuple[str, ...] = (
    "उतारा",
    "कविता",
    "संवाद",
    "परिच्छेद",
    "जाहिरात",
    "passage",
    "poem",
)


def map_item_to_objectives(
    item: dict[str, Any],
    syllabus_rows: list[dict[str, Any]],
    *,
    canonical_subject: str = "",
) -> list[dict[str, Any]]:
    """Map one extracted item to matching syllabus objective(s) by deterministic content matching.

    Keyword/pattern match produces mapping_status='candidate' (never 'verified' on keyword alone).
    """
    passage = str(item.get("supporting_passage") or "")
    if passage and item.get("kind") in ("previous_paper_question", "practice_question"):
        # A question printed under a passage/poem/dialogue instruction belongs to that
        # comprehension objective, even when its own stem names a grammar concept.
        header = " ".join(passage.splitlines()[:2]) + " "
        header_matches: list[dict[str, Any]] = []
        for row in syllabus_rows:
            obj_id = str(row.get("id") or "").strip()
            title = str(row.get("objective") or "")
            if not any(marker in title for marker in _COMPREHENSION_TITLE_MARKERS):
                continue
            header_cf = header.casefold()
            hit_terms = [
                t for t in _objective_terms(row, canonical_subject=canonical_subject)
                if (t.casefold() in header_cf if t.isascii() else t in header)
            ]
            if hit_terms:
                header_matches.append({
                    "objective_id": obj_id,
                    "matched_terms": hit_terms,
                    "score": sum(len(t) for t in hit_terms),
                    "mapping_status": "candidate",
                    "mapping_basis": "supporting_passage_instruction",
                })
        if header_matches:
            header_matches.sort(key=lambda m: (-int(m["score"]), str(m["objective_id"])))
            return header_matches
    searchable_parts = [str(item.get("text") or "")]
    if passage:
        searchable_parts.append(passage)
    searchable = " ".join(" ".join(searchable_parts).split()) + " "
    if not searchable.strip():
        return []

    matches: list[dict[str, Any]] = []
    for row in syllabus_rows:
        obj_id = str(row.get("id") or "").strip()
        if not obj_id:
            continue
        terms = _objective_terms(row, canonical_subject=canonical_subject)
        searchable_cf = searchable.casefold()
        hit_terms = [t for t in terms if (t.casefold() in searchable_cf if t.isascii() else t in searchable)]
        if hit_terms:
            score = sum(len(t) for t in hit_terms)
            matches.append({
                "objective_id": obj_id,
                "matched_terms": hit_terms,
                "score": score,
                "mapping_status": "candidate",
            })
    matches.sort(key=lambda m: (-int(m["score"]), str(m["objective_id"])))
    return matches


def discover_subject_source_files(series: Series) -> dict[str, list[Path]]:
    """Discover all local source files for a series, grouped by source kind."""
    root = series.sources_root
    subject = series.subject_dir
    discovered: dict[str, list[Path]] = {
        "syllabus": [],
        "textbook": [],
        "previous-papers": [],
        "answer-keys": [],
        "practice-papers": [],
        "notes": [],
        "teaching-material": [],
    }

    def list_dir(folder: Path, suffixes: tuple[str, ...]) -> list[Path]:
        if not folder.is_dir() or folder.is_symlink():
            return []
        return sorted(
            p for p in folder.iterdir()
            if p.is_file() and not p.is_symlink() and p.suffix.lower() in suffixes and p.name.lower() != "readme.md"
        )

    discovered["syllabus"] = list_dir(subject / "syllabus", (".pdf", ".txt", ".md", ".json", ".yaml"))
    discovered["previous-papers"] = list_dir(subject / "previous-papers", (".pdf", ".txt", ".md"))
    discovered["answer-keys"] = list_dir(subject / "answer-keys", (".json",))
    discovered["practice-papers"] = list_dir(subject / "practice-papers", (".pdf", ".txt", ".md"))
    discovered["notes"] = list_dir(subject / "notes", (".pdf", ".txt", ".md", ".json", ".yaml"))
    tm_files: list[Path] = []
    for folder_name in ("teaching-material", "rule-banks", "approved-material"):
        for p in list_dir(subject / folder_name, (".pdf", ".txt", ".md", ".json", ".yaml")):
            if p not in tm_files:
                tm_files.append(p)
    discovered["teaching-material"] = tm_files

    books: list[Path] = []
    try:
        from vlp.dashboard.series_setup import series_books

        for book in series_books(series):
            for name in book.get("files") or []:
                candidate = root / str(book["folder"]) / str(name)
                if candidate.is_file() and candidate not in books:
                    books.append(candidate)
    except Exception:
        pass
    for p in list_dir(subject / "books", (".pdf", ".txt", ".md")):
        if p not in books:
            books.append(p)
    discovered["textbook"] = books
    return discovered


def compute_source_fingerprint(checksums: dict[str, str]) -> str:
    """Deterministic SHA-256 fingerprint across all discovered source file checksums."""
    canonical = "|".join(f"{k}={checksums[k]}" for k in sorted(checksums))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def current_series_source_checksums(series: Series) -> dict[str, str]:
    """Compute live SHA-256 checksums for all discovered source files of a series (no OCR)."""
    files_by_kind = discover_subject_source_files(series)
    checksums: dict[str, str] = {}
    for kind in ("syllabus", "textbook", "previous-papers", "practice-papers", "notes", "teaching-material", "answer-keys"):
        for path in files_by_kind.get(kind, []):
            checksums[path.as_posix()] = file_sha256(path)
    return checksums


def collect_objective_evidence(
    series: Series,
    syllabus_rows: list[dict[str, Any]],
    objective_id: str,
    *,
    ocr_lang: str = "mar",
    force: bool = False,
) -> dict[str, Any]:
    """Extract, classify, and map all local source evidence relevant to one syllabus objective."""
    files_by_kind = discover_subject_source_files(series)
    raw_src_val = series.data.get("sources")
    raw_src: dict[str, Any] = raw_src_val if isinstance(raw_src_val, dict) else {}
    canonical_subj = canonical_subject_name(str(raw_src.get("subject") or ""), language=series.language)
    sources_searched: list[dict[str, Any]] = []
    extracted_items: list[dict[str, Any]] = []
    mapped_questions: list[dict[str, Any]] = []
    checksums: dict[str, str] = {}

    for kind in ("syllabus", "textbook", "previous-papers", "practice-papers", "notes", "teaching-material"):
        for path in files_by_kind.get(kind, []):
            rec = extract_source_file(
                path,
                source_kind=kind,
                cache_root=series.project.root,
                subject_dir=series.subject_dir,
                sources_root=series.sources_root,
                sources_ref=series.sources_ref,
                ocr_lang=ocr_lang,
                force=force,
            )
            checksums[path.as_posix()] = str(rec.get("checksum") or "")
            sources_searched.append({
                "kind": kind,
                "file": path.name,
                "file_path": path.as_posix(),
                "checksum": rec.get("checksum") or "",
                "cache_hit": bool(rec.get("cache_hit")),
                "page_count": int(rec.get("page_count") or 0),
                "availability": "available_file",
            })
            for item in rec.get("items") or []:
                mappings = map_item_to_objectives(item, syllabus_rows, canonical_subject=canonical_subj)
                if not mappings:
                    continue
                is_q = item.get("kind") in ("previous_paper_question", "practice_question")
                matched = (
                    mappings[0]["objective_id"] == objective_id
                    if is_q
                    else any(m["objective_id"] == objective_id for m in mappings)
                )
                if not matched:
                    continue
                match_info = next(m for m in mappings if m["objective_id"] == objective_id)
                enriched = dict(item)
                enriched["objective_mapping"] = match_info
                if is_q:
                    mapped_questions.append(enriched)
                else:
                    extracted_items.append(enriched)

    for key_file in files_by_kind.get("answer-keys", []):
        cs = file_sha256(key_file)
        checksums[key_file.as_posix()] = cs
        sources_searched.append({
            "kind": "answer-keys",
            "file": key_file.name,
            "file_path": key_file.as_posix(),
            "checksum": cs,
            "cache_hit": False,
            "page_count": 0,
            "availability": "available_file",
        })

    return {
        "objective_id": objective_id,
        "sources_searched": sources_searched,
        "checksums": checksums,
        "source_fingerprint": compute_source_fingerprint(checksums),
        "extracted_items": extracted_items,
        "mapped_questions": mapped_questions,
        "files_by_kind": {k: [p.as_posix() for p in v] for k, v in files_by_kind.items()},
    }
