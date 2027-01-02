"""Sprint 10.8 (+ Sprint 14 G1a/G1b): Combined technical + educational QA gate with explicit blocking severities.

Technical QA checks playable media (duration, silence, loudness, captions, thumbnail).
This module joins those signals with educational integrity checks so playable media cannot
silently ship clipped Marathi text, wrong/disputed answers, truncated poems, stale syllabus
evidence, unverified assets, or unresolved interrupted jobs.

Sprint 14 adds two VLP 2.0 hard gates (see docs/vlp-2.0/phase-a/02-teacher-quality-rubric.md):
- ``G1a`` script/scene semantic integrity: numbers spoken in narration (Arabic or Devanagari
  digits, Marathi or English number words) must agree with the numbers displayed on the same
  slide. Regression case: ref2.mp4 at 01:35 says ``४४९१`` while the screen shows ``५४९१``.
- ``G1b`` actual audio integrity: stays ``NOT_TESTED`` until a real transcript/listening check of
  the rendered audio exists. Script checks never turn G1b into a pass.

Severity policy:
- ``blocking``: release is **blocked** (``release_allowed=False``) until fixed and re-verified.
- ``review``:   requires human inspection before approval/upload (never auto-cleared).
- ``info``:     informational note only.

This module is strictly read-only and never approves, signs off, or uploads any episode.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

# ---------------------------------------------------------------------------------------------
# Sprint 14: Hard Gate G1a (script/scene numeric consistency) and G1b (actual audio status)
# ---------------------------------------------------------------------------------------------

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
# Digit runs: Arabic or Devanagari, optional Indian/Western comma grouping, optional decimal part.
_DIGIT_RUN = re.compile(
    r"(?<![0-9०-९])"
    r"(?P<num>[0-9०-९]+(?:,[0-9०-९]{2,3})+(?:\.[0-9०-९]+)?|[0-9०-९]+(?:\.[0-9०-९]+)?|[0-9०-९]+(?:,[0-9०-९]+)+)"
    r"(?:(?:st|nd|rd|th)\b|(?P<mr_ord>ला|ली|ले|वा|वी|वे|व्या)(?![\w\u0900-\u0963\u0970-\u097F]))?"
)
# A leading minus counts only when it is not a range dash between two numbers ("45 - 5", "3-5").
_NEGATIVE_DIGIT = re.compile(r"(?:(?<![0-9०-९\s])|(?<=\s))[-−](?=[0-9०-९])")
# Marathi "एक"/"एका" and English "one" often mean "a/an"; a bare 1 is only compared on slides that show 1.
_AMBIGUOUS_ONE = frozenset({"एक", "एका", "एकच", "one"})


def _is_word_char(ch: str) -> bool:
    """Letters, digits, combining marks (Devanagari matras/virama) and joiners stay inside a token."""
    if ch in ("\u200c", "\u200d"):
        return True
    cat = unicodedata.category(ch)
    return cat[0] in "LMN" or cat == "Nd"


_BREAK = "\x00"  # sentence/list punctuation: separates spoken numbers ("तीनशे, चाळीस" = 300, 40)


_BREAK = "\x00"  # sentence/list punctuation: separates spoken numbers ("तीनशे, चाळीस" = 300, 40)


def _tokens(text: str) -> list[tuple[str, int]]:
    """Word tokens with start offsets, without breaking Devanagari clusters (\\w splits on matras).

    Commas between digits (grouping) are ignored; other commas, dandas and sentence punctuation
    become a break marker so neighbouring numbers are not merged into one compound.
    """
    out: list[tuple[str, int]] = []
    cur: list[str] = []
    start = 0
    text = unicodedata.normalize("NFC", text)

    def flush() -> None:
        if cur:
            out.append(("".join(cur).replace("\u200c", "").replace("\u200d", ""), start))
            cur.clear()

    for idx, ch in enumerate(text):
        if _is_word_char(ch) and not ch.isdigit():
            if not cur:
                start = idx
            cur.append(ch)
            continue
        flush()
        if ch == "," and 0 < idx < len(text) - 1 and text[idx - 1].isdigit() and text[idx + 1].isdigit():
            continue
        sentence_break = ch in "+,;:!?।|\n" or (ch == "." and not (
            0 < idx < len(text) - 1 and text[idx - 1].isdigit() and text[idx + 1].isdigit()))
        if sentence_break and out and out[-1][0] != _BREAK:
            out.append((_BREAK, idx))
    flush()
    return out


def normalize_number(raw: str) -> str:
    """Canonical decimal string: Devanagari -> ASCII, grouping commas removed, leading zeros trimmed."""
    text = raw.translate(_DEVANAGARI_DIGITS).replace(",", "")
    try:
        value = Decimal(text)
    except InvalidOperation:
        return text
    normalized = format(value.normalize(), "f")
    if "." in normalized:
        normalized = normalized.rstrip("0").rstrip(".")
    return normalized or "0"


def extract_digit_numbers(text: str) -> list[str]:
    """All digit literals (Arabic/Devanagari, grouped, decimal, ordinal suffixes) as canonical strings."""
    return [normalize_number(m.group("num")) for m in _DIGIT_RUN.finditer(unicodedata.normalize("NFC", text))]


def _marathi_vocabulary() -> tuple[dict[str, int], dict[str, int]]:
    from vlp.audio.marathi_numbers import _HUNDREDS, _UNDER_100

    units = {word: value for value, word in enumerate(_UNDER_100)}
    units.update({"छ्यानऊ": 96, "शहाणव": 96, "शून्या": 0})
    hundreds = {word: mult * 100 for mult, word in _HUNDREDS.items()}
    hundreds.update({"शंभर": 100, "नवशे": 900})
    return units, hundreds


_MR_UNITS, _MR_HUNDREDS = _marathi_vocabulary()
_MR_SCALES: dict[str, int] = {"शे": 100, "हजार": 1000, "लाख": 100_000, "लक्ष": 100_000, "कोटी": 10_000_000}
_MR_NEGATIVE = frozenset({"उणे", "ऋण"})

_EN_SMALL: dict[str, int] = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
_EN_TENS: dict[str, int] = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}
_EN_SCALES: dict[str, int] = {
    "hundred": 100, "thousand": 1000, "lakh": 100_000, "lakhs": 100_000, "million": 1_000_000,
    "crore": 10_000_000, "crores": 10_000_000,
}
_DISPLAY_SCALE_VALUES = {**_MR_SCALES, **_EN_SCALES}
_DISPLAY_SCALE_AFTER_DIGITS = re.compile(
    r"\s*(?P<scale>"
    + "|".join(re.escape(scale) for scale in sorted(_DISPLAY_SCALE_VALUES, key=len, reverse=True))
    + r")(?![\w\u0900-\u0963\u0970-\u097F])",
    re.IGNORECASE,
)
_EN_NEGATIVE = frozenset({"minus", "negative"})
_EN_ORDINALS: dict[str, int] = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
    "ninth": 9, "tenth": 10,
}


def _parse_marathi(tokens: list[str], start: int) -> tuple[int, int] | None:
    """Parse one Marathi cardinal starting at tokens[start]; return (value, next_index) or None."""
    i = start
    total = 0
    group = 0
    consumed = False
    last_kind = ""
    while i < len(tokens):
        tok = tokens[i]
        if tok in _MR_UNITS:
            if last_kind == "unit":
                break  # "दोन तीन" is a list, not a compound
            group += _MR_UNITS[tok]
            last_kind = "unit"
        elif tok in _MR_HUNDREDS:
            if last_kind in ("unit", "hundred") and group:
                break
            group += _MR_HUNDREDS[tok]
            last_kind = "hundred"
        elif tok in _MR_SCALES:
            if tok == "लक्ष" and group == 0:
                # Standalone "लक्ष" in Marathi means "attention/focus" (e.g. "भान – लक्ष", "लक्ष द्या"),
                # not 100,000, unless preceded by a numeric multiplier like "एक लक्ष".
                break
            scale = _MR_SCALES[tok]
            if scale == 100:
                group = (group if group else 1) * 100
                last_kind = "hundred"
            else:
                total += (group if group else 1) * scale
                group = 0
                last_kind = "scale"
        else:
            break
        consumed = True
        i += 1
    if not consumed:
        return None
    return total + group, i


def _parse_english(tokens: list[str], start: int) -> tuple[int, int] | None:
    i = start
    total = 0
    group = 0
    consumed = False
    while i < len(tokens):
        tok = tokens[i]
        if tok == "and" and consumed and i + 1 < len(tokens) and (
            tokens[i + 1] in _EN_SMALL or tokens[i + 1] in _EN_TENS
        ):
            i += 1
            continue
        if tok in _EN_SMALL:
            value = _EN_SMALL[tok]
            tens_plus_unit = group % 100 >= 20 and group % 10 == 0 and value < 10
            after_hundreds = group % 100 == 0 and group > 0
            if consumed and group % 100 != 0 and not tens_plus_unit and not after_hundreds:
                break
            group += value
        elif tok in _EN_TENS:
            if consumed and group % 100 != 0:
                break
            group += _EN_TENS[tok]
        elif tok in _EN_SCALES:
            scale = _EN_SCALES[tok]
            if scale == 100:
                group = (group if group else 1) * 100
            else:
                total += (group if group else 1) * scale
                group = 0
        else:
            break
        consumed = True
        i += 1
    if not consumed:
        return None
    return total + group, i


@dataclass(frozen=True)
class SpokenNumber:
    value: str
    start: int
    phrase: str
    ambiguous_one: bool = False


def find_spoken_numbers(text: str) -> list[SpokenNumber]:
    """Numbers in spoken text (digit literals, Marathi words, English words) in order of appearance."""
    normalized = unicodedata.normalize("NFC", text)
    found: list[SpokenNumber] = []
    for m in _DIGIT_RUN.finditer(normalized):
        value = normalize_number(m.group("num"))
        begin = m.start("num")
        prefix = normalized[:begin]
        if _NEGATIVE_DIGIT.search(prefix[-1:] + "0") and prefix[-1:] in ("-", "−"):
            before = prefix[:-1]
            if not before or not (before[-1].isdigit() or (len(before) >= 2 and before[-1].isspace() and before[-2].isdigit())):
                value = "-" + value if value != "0" else value
                begin -= 1
        found.append(SpokenNumber(value, begin, m.group(0)))
    words_only = _DIGIT_RUN.sub(lambda m: " " * len(m.group(0)), normalized)
    positioned = _tokens(words_only)
    tokens = [t for t, _ in positioned]
    lowered = [t.casefold() for t in tokens]
    i = 0
    while i < len(lowered):
        tok = lowered[i]
        negative = False
        j = i
        if (tok in _MR_NEGATIVE or tok in _EN_NEGATIVE) and i + 1 < len(lowered):
            negative = True
            j = i + 1
        if j >= len(tokens):
            break
        parsed = _parse_marathi(tokens, j) or _parse_english(lowered, j)
        if parsed is None:
            i += 1
            continue
        number, nxt = parsed
        phrase_tokens = tokens[i:nxt]
        ambiguous = number == 1 and not negative and len(phrase_tokens) == 1 and phrase_tokens[0].casefold() in _AMBIGUOUS_ONE
        found.append(SpokenNumber(str(-number if negative and number else number), positioned[i][1],
                                  " ".join(phrase_tokens), ambiguous))
        i = max(nxt, i + 1)
    found.sort(key=lambda n: n.start)
    return found


def parse_spoken_numbers(text: str) -> list[str]:
    """Numbers written as digits, Marathi words or English words in spoken text, canonical strings, in order.

    Examples: "चार हजार चारशे एक्याण्णव" -> ["4491"]; "five thousand four hundred ninety-one" -> ["5491"];
    "उणे पाच" -> ["-5"]; "५४९१" -> ["5491"].
    """
    return [n.value for n in find_spoken_numbers(text)]


def parse_marathi_spoken_numbers(text: str) -> list[int]:
    """Integer values of numbers spoken in Marathi (words or digits)."""
    return [int(Decimal(v)) for v in parse_spoken_numbers(text) if "." not in v]


def parse_english_spoken_numbers(text: str) -> list[int]:
    """Integer values of numbers spoken in English (words or digits)."""
    return [int(Decimal(v)) for v in parse_spoken_numbers(text) if "." not in v]


@dataclass(frozen=True)
class NumericFinding:
    """Hard Gate G1a finding: a spoken number that is not displayed on the same slide."""

    slide_index: int
    slide_id: str
    spoken_value: str
    displayed_values: tuple[str, ...]
    severity: str  # "blocking"
    message: str
    gate: str = "G1a"

    def to_dict(self) -> dict[str, Any]:
        return {
            "gate": self.gate,
            "slide_index": self.slide_index,
            "slide_id": self.slide_id,
            "spoken_value": self.spoken_value,
            "displayed_values": list(self.displayed_values),
            "severity": self.severity,
            "message": self.message,
        }


@dataclass(frozen=True)
class GateResult:
    gate: str
    status: str  # PASS | FAIL | NOT_TESTED
    reason: str
    findings: tuple[NumericFinding, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {"gate": self.gate, "status": self.status, "reason": self.reason,
                "findings": [f.to_dict() for f in self.findings]}


def _displayed_strings(slide: dict[str, Any]) -> list[str]:
    from vlp.lessons.lesson import _NON_RENDERED_SLIDE_KEYS

    skip = set(_NON_RENDERED_SLIDE_KEYS) | {"figure", "figure_marks", "figure_mark_mode", "figure_layout"}
    out: list[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, str):
            out.append(value)
        elif isinstance(value, bool):
            return
        elif isinstance(value, (int, float)):
            out.append(str(value))
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, dict):
            for key, item in value.items():
                if key not in skip:
                    walk(item)

    for key, value in slide.items():
        if key not in skip:
            walk(value)
    return out


def displayed_numbers(slide: dict[str, Any]) -> list[str]:
    """Canonical numbers shown on screen, including digit-plus-place-unit expressions."""
    nums: list[str] = []
    for text in _displayed_strings(slide):
        nums.extend(extract_digit_numbers(text))
        normalized = unicodedata.normalize("NFC", text)
        for match in _DIGIT_RUN.finditer(normalized):
            scale_match = _DISPLAY_SCALE_AFTER_DIGITS.match(normalized, match.end())
            if scale_match is None:
                continue
            base = Decimal(normalize_number(match.group("num")))
            scale = _DISPLAY_SCALE_VALUES[scale_match.group("scale").casefold()]
            nums.append(normalize_number(format(base * scale, "f")))
        nums.extend(parse_spoken_numbers(_DIGIT_RUN.sub(" ", text)))
    return nums


def _narration_texts(slide: dict[str, Any], default_lang: str) -> list[str]:
    from vlp.lessons.lesson import Speech, parse_say

    say = slide.get("say")
    if not isinstance(say, list):
        return []
    try:
        items = parse_say(say, default_lang)
    except Exception:  # malformed say is reported by lesson validation, not by G1a
        return [str(x) for x in say if isinstance(x, str)]
    return [item.text for item in items if isinstance(item, Speech)]


def spoken_numbers(slide: dict[str, Any], default_lang: str = "mr") -> list[SpokenNumber]:
    nums: list[SpokenNumber] = []
    for text in _narration_texts(slide, default_lang):
        nums.extend(find_spoken_numbers(text))
    return nums


def _components(slide: dict[str, Any]) -> set[str]:
    """Place-value parts legitimately spoken while the full number is displayed (३००, ४०, ५ for ३४५)."""
    comps: set[str] = set()
    for text in _displayed_strings(slide):
        for m in _DIGIT_RUN.finditer(text):
            digits = normalize_number(m.group("num"))
            if not digits.isdigit():
                continue
            for pos, d in enumerate(reversed(digits)):
                if d != "0":
                    comps.add(str(int(d) * 10**pos))
    return comps


def _digit_length(value: str) -> int:
    return len(value.lstrip("-").replace(".", ""))


def _near_displayed(value: str, shown: list[str]) -> bool:
    """Boundary slips such as spoken 9 vs displayed 10 or 99 vs 100 (off by at most 2, different length)."""
    try:
        spoken = Decimal(value)
    except InvalidOperation:
        return False
    for other in shown:
        try:
            displayed = Decimal(other)
        except InvalidOperation:
            continue
        if spoken != displayed and abs(spoken - displayed) <= 2:
            return True
    return False


def check_g1a_numeric_consistency(lesson_data: dict[str, Any]) -> GateResult:
    """Hard Gate G1a: numbers spoken in narration must agree with numbers displayed on the same slide.

    A slide is compared only when it displays at least one number. A spoken number passes when it equals
    a displayed number or a place-value part of one. Otherwise it is a blocking mismatch when it has the
    same digit length as a displayed number (the ref2.mp4 4491-vs-5491 slip), or when the slide links its
    narration to displayed values through ``semantic_cues`` (then every spoken content number must be
    displayed). Bare "एक"/"one" (often "a/an") is only compared on slides that display 1.
    """
    default_lang = str(lesson_data.get("language", "mr"))
    slides = lesson_data.get("slides") or []
    findings: list[NumericFinding] = []
    compared = 0
    for idx, slide in enumerate(slides, 1):
        if not isinstance(slide, dict):
            continue
        shown = displayed_numbers(slide)
        if not shown:
            continue
        spoken = spoken_numbers(slide, default_lang)
        if not spoken:
            continue
        compared += 1
        allowed = set(shown) | _components(slide)
        allowed |= {v.lstrip("-") for v in allowed}
        options = slide.get("options")
        if slide.get("kind") in ("mcq", "practice") and isinstance(options, list):
            allowed |= {str(n) for n in range(1, len(options) + 1)}  # spoken option labels ("पर्याय दोन")
        linked = bool(slide.get("semantic_cues"))
        shown_lengths = {_digit_length(v) for v in shown}
        bad: list[str] = []
        for num in spoken:
            value = num.value
            if value in allowed or value.lstrip("-") in allowed:
                continue
            if num.ambiguous_one and "1" not in shown:
                continue
            if (linked or _digit_length(value) in shown_lengths or _near_displayed(value, shown)) and value not in bad:
                bad.append(value)
        shown_sorted = tuple(sorted(set(shown), key=lambda v: (len(v), v)))
        for value in bad:
            sid = str(slide.get("id") or f"slide-{idx}")
            findings.append(NumericFinding(
                slide_index=idx, slide_id=sid, spoken_value=value, displayed_values=shown_sorted,
                severity="blocking",
                message=(f"Slide {idx} ({sid}): narration says {value} but the slide displays "
                         f"{', '.join(shown_sorted)} (Hard Gate G1a)."),
            ))
    if findings:
        return GateResult("G1a", "FAIL", f"{len(findings)} spoken/displayed number mismatch(es).", tuple(findings))
    if compared == 0:
        return GateResult("G1a", "NOT_TESTED", "No slide had both displayed numbers and spoken numbers to compare.")
    return GateResult("G1a", "PASS", f"Spoken numbers agree with displayed numbers on {compared} slide(s).")


def check_numeric_consistency(lesson_data: dict[str, Any]) -> list[NumericFinding]:
    """G1a findings only (empty list when consistent or nothing comparable)."""
    return list(check_g1a_numeric_consistency(lesson_data).findings)


def check_g1b_actual_audio(
    *,
    audio_transcript: str | None = None,
    script_text: str | None = None,
    audio_path: str | None = None,
    listening_verified: bool = False,
) -> GateResult:
    """Hard Gate G1b: actual rendered-audio verification status.

    Without a real transcript of the rendered audio the result is always ``NOT_TESTED``.
    With a transcript, numbers in the transcript are compared with the approved script numbers;
    a human listening confirmation is recorded in the reason but never inferred.
    """
    if audio_transcript is None or not str(audio_transcript).strip():
        where = f" ({audio_path})" if audio_path else ""
        return GateResult("G1b", "NOT_TESTED",
                          f"Actual rendered audio transcription is absent{where}; script checks cannot verify audio.")
    if script_text is None or not str(script_text).strip():
        return GateResult("G1b", "NOT_TESTED", "Transcript supplied but no approved script to compare against.")
    heard_values = parse_spoken_numbers(audio_transcript)
    expected_values = parse_spoken_numbers(script_text)
    if not heard_values and not expected_values and not listening_verified:
        return GateResult("G1b", "NOT_TESTED", "No numbers to compare; teacher listening review required.")
    heard = Counter(heard_values)
    expected = Counter(expected_values)
    if heard == expected and heard_values != expected_values:
        return GateResult("G1b", "FAIL", "Audio transcript changes the order of script numbers.")
    if heard != expected:
        missing = sorted((expected - heard).elements())
        extra = sorted((heard - expected).elements())
        findings = tuple(
            NumericFinding(0, "audio", value, tuple(sorted(expected.elements())), "blocking",
                           f"Audio transcript {'is missing' if value in missing else 'adds'} number {value} (Hard Gate G1b).",
                           gate="G1b")
            for value in missing + extra
        )
        return GateResult("G1b", "FAIL", "Transcribed audio numbers differ from the approved script.", findings)
    note = "listening verified" if listening_verified else "numeric agreement only; teacher listening still required"
    return GateResult("G1b", "PASS", f"Transcribed audio numbers match the approved script ({note}).")


def check_provenance_consistency(
    recorded: dict[str, Any] | None,
    current: dict[str, Any] | None,
    *,
    keys: tuple[str, ...] | None = None,
) -> GateResult:
    """B4 helper: compare recorded provenance fingerprints with freshly computed ones.

    Missing records are ``NOT_TESTED``; any differing or missing key is ``FAIL``.
    """
    if not recorded or not current:
        return GateResult("provenance", "NOT_TESTED", "Recorded or current provenance fingerprints are missing.")
    check_keys = keys or tuple(sorted(set(recorded) | set(current)))
    diffs = [k for k in check_keys if recorded.get(k) != current.get(k)]
    if diffs:
        return GateResult("provenance", "FAIL", "Provenance mismatch for: " + ", ".join(diffs) + ".")
    return GateResult("provenance", "PASS", f"{len(check_keys)} provenance fingerprint(s) match.")


@dataclass(frozen=True)
class Finding:
    code: str
    severity: str  # "blocking" | "review" | "info"
    message: str


@dataclass
class EducationalQAReport:
    release_allowed: bool
    blocking: list[Finding] = field(default_factory=list)
    review: list[Finding] = field(default_factory=list)
    info: list[Finding] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "release_allowed": self.release_allowed,
            "blocking_count": len(self.blocking),
            "review_count": len(self.review),
            "blocking": [f.__dict__ for f in self.blocking],
            "review": [f.__dict__ for f in self.review],
            "info": [f.__dict__ for f in self.info],
        }


def evaluate_educational_qa(
    *,
    qa_pass: bool = True,
    layout: dict[str, Any] | None = None,
    answer_conflicts: list[str] | None = None,
    disputed_or_missing_answers: list[str] | None = None,
    poem_issues: list[dict[str, Any]] | None = None,
    blocked_projected_assets: list[str] | None = None,
    stale_syllabus: bool = False,
    ocr_low_confidence_pages: list[int] | None = None,
    duration_exception: str | None = None,
    interrupted_jobs: list[str] | None = None,
    lesson: dict[str, Any] | None = None,
    numeric_mismatches: list[str] | None = None,
    audio_transcript: str | None = None,
    provenance_recorded: dict[str, Any] | None = None,
    provenance_current: dict[str, Any] | None = None,
) -> EducationalQAReport:
    """Combine technical and educational checks into one deterministic release gate.

    Sprint 14 (optional, keyword-only): ``lesson`` runs Hard Gate G1a on the lesson JSON;
    ``numeric_mismatches`` adds pre-computed G1a messages; when ``lesson`` is given, G1b is always
    reported (``NOT_TESTED`` info unless a real ``audio_transcript`` is supplied); provenance
    fingerprints are compared when either mapping is supplied.
    """
    """Combine technical and educational checks into one deterministic release gate."""
    blocking: list[Finding] = []
    review: list[Finding] = []
    info: list[Finding] = []

    if not qa_pass:
        blocking.append(Finding("qa_failed", "blocking", "Technical QA did not pass."))

    lay = layout or {}
    if lay.get("overflow"):
        blocking.append(
            Finding("layout_overflow", "blocking", f"Text clipped/overflowed on {len(lay['overflow'])} element(s).")
        )
    if lay.get("missing_glyphs"):
        blocking.append(
            Finding("missing_glyphs", "blocking", f"Missing glyphs detected: {len(lay['missing_glyphs'])} item(s).")
        )

    for conflict in answer_conflicts or []:
        blocking.append(Finding("answer_key_conflict", "blocking", f"Contradicts official answer key: {conflict}"))

    for asset in blocked_projected_assets or []:
        blocking.append(
            Finding("unverified_or_blocked_asset", "blocking", f"Asset blocked or unverified: {asset}")
        )

    if stale_syllabus:
        blocking.append(
            Finding("stale_syllabus_evidence", "blocking", "Syllabus or linked evidence changed; regenerate first.")
        )

    for item in disputed_or_missing_answers or []:
        review.append(Finding("disputed_or_missing_answer", "review", f"Answer withheld pending review: {item}"))

    for entry in poem_issues or []:
        sid = entry.get("slide_id") or entry.get("slide_index")
        review.append(Finding("poem_stanza_issue", "review", f"Check poem stanza on slide {sid}."))

    if ocr_low_confidence_pages:
        review.append(
            Finding(
                "ocr_low_confidence",
                "review",
                f"OCR confidence below threshold on page(s): {', '.join(str(p) for p in ocr_low_confidence_pages)}.",
            )
        )

    if interrupted_jobs:
        blocking.append(
            Finding(
                "interrupted_job_recovery",
                "blocking",
                f"Unresolved interrupted/uncertain job(s): {', '.join(interrupted_jobs)}.",
            )
        )

    if duration_exception:
        info.append(Finding("duration_exception", "info", f"Duration exception noted: {duration_exception}."))

    for mismatch_msg in numeric_mismatches or []:
        blocking.append(Finding("g1a_numeric_mismatch", "blocking", mismatch_msg))
    if lesson is not None:
        for st_finding in check_lesson_structure_and_explanations(lesson):
            if st_finding.severity == "review":
                review.append(st_finding)
            else:
                blocking.append(st_finding)
        g1a = check_g1a_numeric_consistency(lesson)
        for finding in g1a.findings:
            blocking.append(Finding("g1a_numeric_mismatch", "blocking", finding.message))
        script = " ".join(t for sl in lesson.get("slides") or [] if isinstance(sl, dict)
                         for t in _narration_texts(sl, str(lesson.get("language", "mr"))))
        g1b = check_g1b_actual_audio(audio_transcript=audio_transcript, script_text=script or None)
        if g1b.status == "FAIL":
            blocking.append(Finding("g1b_audio_mismatch", "blocking", f"G1b FAIL: {g1b.reason}"))
        else:
            info.append(Finding(f"g1b_actual_audio_{g1b.status.lower()}", "info", f"G1b {g1b.status}: {g1b.reason}"))
    elif audio_transcript is not None:
        info.append(Finding("g1b_actual_audio_not_tested", "info",
                            "G1b NOT_TESTED: transcript supplied without the lesson script to compare against."))
    if provenance_recorded is not None or provenance_current is not None:
        prov = check_provenance_consistency(provenance_recorded, provenance_current)
        if prov.status == "FAIL":
            blocking.append(Finding("provenance_mismatch", "blocking", prov.reason))
        elif prov.status == "NOT_TESTED":
            review.append(Finding("provenance_not_tested", "review", prov.reason))

    return EducationalQAReport(
        release_allowed=not blocking,
        blocking=blocking,
        review=review,
        info=info,
    )

FILLER_HEADINGS: frozenset[str] = frozenset({
    "परीक्षेत प्रश्न कसे विचारतात?",
    "Question types in this exam",
})


_OCR_NOISE_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\d\s*%\s*\d+\s*>\s*\d+\s*:\s*\d+\)"), "corrupt numeric footer"),
    (re.compile(r"\ufffd"), "replacement character U+FFFD"),
    (re.compile(r"(?:^|\s)कः(?:\s|$)"), "stray OCR marker 'कः'"),
    (re.compile(r"\?\s+क(?:\s|$)"), "stray OCR option prefix 'क' after '?'"),
    (re.compile(r"अर्थारा"), "OCR typo 'अर्थारा' (expected 'अर्थाचा')"),
    (re.compile(r"\b0101-[^\s]+"), "PDF footer leak '0101-...'"),
    (re.compile(r"म\.1\.0\."), "PDF footer leak 'म.1.0.'"),
    (re.compile(r"\s+\d{1,2}\.\s+(?:पुढील|खालील)"), "embedded next-question leak inside slide text"),
    (re.compile(r"(?:[0-9][\u0966-\u096F]|[\u0966-\u096F][0-9])"), "mixed ASCII/Devanagari OCR digits"),
    (re.compile(r"[\u0966-\u096F0-9]+%\)"), "stray OCR percentage-bracket noise"),
    (re.compile(r"\?\s+[\u0966-\u096F0-9]{2,}\s*$", re.MULTILINE), "trailing OCR number after question mark"),
)
MAX_MCQ_OPTION_CHARS = 110
_ENGLISH_UI_LEAK_RE = re.compile(
    r"\b(?:Answer\s*:\s*Option|Why\s+Option\s*\(\d+\)\s*Is\s+Wrong|Solving\s+Method"
    r"|Common\s+Mistake|Independent\s+Practice|Quick\s+Revision)\b",
    re.I,
)
_BARE_WRONG_FILLERS: frozenset[str] = frozenset({
    "चुकीचे आहे", "चुकीचे आहे.", "चुकीचा आहे", "चुकीचा आहे.",
    "हे चुकीचे आहे", "हे चुकीचे आहे.", "अयोग्य आहे", "अयोग्य आहे.",
    "wrong", "incorrect", "this is wrong", "this is incorrect",
})
_CONTRADICTORY_RIGHT_HINTS: tuple[str, ...] = (
    "चुकीचा आहे",
    "चुकीचे आहे",
    "चुकीची आहे",
    "अयोग्य आहे",
    "is incorrect",
    "is wrong",
)
_FILLER_EXAMPLE_PHRASES: tuple[str, ...] = (
    "छोटा लेख वाचून विचारलेल्या प्रश्नांची उत्तरे शोधणे",
    "उतारे वाचून घटनांचा क्रम लावणे",
)
_AVOIDANCE_PREFIX_HINTS: tuple[str, ...] = (
    "टाळा",
    "करू नका",
    "वाचू नका",
    "निवडू नका",
    "लिहू नका",
    "नको",
    "avoid",
    "don't",
    "do not",
    "never",
)
_PASSAGE_REQUIRED_FAMILIES: frozenset[str] = frozenset({
    "comprehension_passage",
    "comprehension_poetry",
    "comprehension_dialogue",
    "comprehension_advertisement",
})


def _is_comprehension_lesson(meta: Mapping[str, Any], lesson: Mapping[str, Any]) -> bool:
    family = str(meta.get("concept_family") or "").strip().lower()
    if family in _PASSAGE_REQUIRED_FAMILIES:
        return True
    title = str(lesson.get("title") or meta.get("objective_title") or "").strip().lower()
    return any(tok in title for tok in ("उतारा", "कविता", "संवाद", "जाहिरात", "passage comprehension"))


_ANSWER_PREFIX_RE = re.compile(
    r"^\s*(?:योग्य\s+उत्तर|बरोबर\s+उत्तर|उत्तर(?:\s+[\d०-९]+)?|correct\s+answer|answer(?:\s+\d+)?)\s*[:：\-–—]\s*",
    re.IGNORECASE,
)


def _clean_answer_phrase(raw: str) -> str:
    """Strip answer labels and trailing punctuation to isolate a substantive answer phrase."""
    text = _ANSWER_PREFIX_RE.sub("", raw.strip())
    text = re.sub(r"^(?:पर्याय|option)\s*[\(\[]?[१२३४1234a-dA-D][\)\]]?\s*", "", text, flags=re.IGNORECASE)
    text = text.strip(" \t\n\r.।!?,;:\"'“”‘’()[]")
    return re.sub(r"\s+", " ", text)


def check_semantic_answer_leakage(lesson: Mapping[str, Any]) -> list[Finding]:
    """Detect premature answer exposure before the thinking timer on practice/MCQ slides."""
    findings: list[Finding] = []
    for sl in lesson.get("slides") or []:
        if not isinstance(sl, Mapping):
            continue
        stage = str(sl.get("stage") or sl.get("section_id") or "")
        kind = str(sl.get("kind") or "")
        sid = str(sl.get("id") or "?")
        say_raw = sl.get("say")
        say_items = say_raw if isinstance(say_raw, list) else []
        pre_timer_parts: list[str] = []
        has_timer = False
        for item in say_items:
            if isinstance(item, Mapping) and "timer" in item:
                has_timer = True
                break
            if isinstance(item, str):
                cleaned = re.sub(r"^@\S+\s+", "", item).split("|", 1)[0]
                cleaned = re.sub(r"^[a-z_]+:", "", cleaned).strip()
                if cleaned:
                    pre_timer_parts.append(cleaned)
        if not has_timer:
            continue
        pre_timer_text = re.sub(r"\s+", " ", " ".join(pre_timer_parts)).casefold()
        if not pre_timer_text:
            continue

        # 1. Non-MCQ independent practice with separate reveal_body
        if stage == "practice" and kind != "mcq":
            reveal_raw = sl.get("reveal_body")
            if not isinstance(reveal_raw, list):
                continue
            body_raw = sl.get("body") or sl.get("points") or []
            body_text = " ".join(str(x) for x in body_raw if isinstance(x, str)).casefold()
            for line in reveal_raw:
                if not isinstance(line, str) or not _ANSWER_PREFIX_RE.match(line):
                    continue
                phrase = _clean_answer_phrase(line)
                # Ignore very short tokens or phrases that are literally part of the question/options list.
                if len(phrase) < 6 or phrase.casefold() in body_text:
                    continue
                if phrase.casefold() in pre_timer_text:
                    findings.append(Finding(
                        "premature_answer_exposure",
                        "review",
                        f"Practice slide {sid} speaks its answer '{phrase[:80]}' before the thinking timer.",
                    ))
                    break

        # 2. Explicit answer_reveal narration before the timer on MCQs
        if kind == "mcq":
            ans_cue_text = re.compile(
                r"(?:बरोबर\s+उत्तर|योग्य\s+उत्तर|correct\s+answer\s+is)\s+(?:पर्याय|option)?",
                re.IGNORECASE,
            )
            if ans_cue_text.search(pre_timer_text):
                findings.append(Finding(
                    "premature_answer_exposure",
                    "review",
                    f"MCQ slide {sid} announces the correct answer before the thinking timer.",
                ))
    return findings


def duplicate_teaching_stages(lesson: Mapping[str, Any], other: Mapping[str, Any]) -> list[str]:
    """Compare actual teaching text, excluding headings, style and shared lead-ins."""
    from difflib import SequenceMatcher

    def stages(data: Mapping[str, Any]) -> dict[str, str]:
        result = {}
        for slide in data.get("slides") or []:
            if not isinstance(slide, Mapping):
                continue
            stage = str(slide.get("stage"))
            if stage in {"concept", "examples", "common_mistake"}:
                body = slide.get("body") or slide.get("points") or []
                text = " ".join(map(str, body)) if isinstance(body, list) else str(body)
                result[stage] = " ".join(text.casefold().split())
        return result

    previous = stages(other)
    return [stage for stage, text in stages(lesson).items() if len(text) >= 30
            and SequenceMatcher(None, text, previous.get(stage, ""), autojunk=False).ratio() >= 0.9]


_REAL_DIAGRAM_KINDS = frozenset({
    "figure_group",
    "geometry_figure",
    "number_line",
    "place_value",
    "fraction_bar",
    "iq_pattern_grid",
    "iq_mirror_water",
    "iq_venn",
    "advertisement_card",
    "diff_table",
    "corner_grid",
})


def check_mandatory_diagram_coverage(lesson: Mapping[str, Any]) -> list[Finding]:
    """Require at least one real domain diagram (not generic concept_flow) for diagram-dependent topics."""
    raw_meta = lesson.get("meta")
    meta = raw_meta if isinstance(raw_meta, Mapping) else {}
    raw_vap = meta.get("visual_asset_plan")
    vap = raw_vap if isinstance(raw_vap, Mapping) else {}
    concept_family = str(vap.get("concept_family") or meta.get("concept_family") or "").strip().lower()
    title = str(lesson.get("title") or "").strip()
    needs_figure_diagram = (
        concept_family in {"geometry", "geometry_figures"}
        or (concept_family == "classification_odd_one_out" and any(k in title for k in ("आकृत", "figure", "shape")))
    )
    if not needs_figure_diagram:
        return []
    slides = [s for s in (lesson.get("slides") or []) if isinstance(s, Mapping)]
    for sl in slides:
        raw_plan = sl.get("visual_asset_plan")
        plan = raw_plan if isinstance(raw_plan, Mapping) else {}
        if plan.get("selected_source") == "textbook_crop":
            return []
        raw_intent = sl.get("visual_intent")
        intent = raw_intent if isinstance(raw_intent, Mapping) else {}
        raw_diag = intent.get("diagram_spec")
        diag = raw_diag if isinstance(raw_diag, Mapping) else {}
        raw_r = plan.get("render_spec")
        rspec = raw_r if isinstance(raw_r, Mapping) else {}
        if str(diag.get("kind") or "").lower() in _REAL_DIAGRAM_KINDS:
            return []
        if str(rspec.get("kind") or "").lower() in _REAL_DIAGRAM_KINDS:
            return []
    return [
        Finding(
            code="missing_required_diagram",
            severity="blocking",
            message=(
                f"Diagram-dependent objective '{title or concept_family}' has no renderable figure diagram "
                "(generic concept_flow does not satisfy figure/geometry visual coverage)."
            ),
        )
    ]


def check_strategy_plan_executed(lesson: Mapping[str, Any]) -> list[Finding]:
    """Verify syllabus lessons actually executed their subject strategy into a PedagogyPlan."""
    raw_meta = lesson.get("meta")
    meta = raw_meta if isinstance(raw_meta, Mapping) else {}
    if meta.get("lesson_mode") != "syllabus_concept":
        return []
    strategy_id = str(meta.get("strategy_id") or "").strip()
    if not strategy_id or strategy_id == "not_implemented":
        return []
    raw_plan = meta.get("pedagogy_plan")
    plan = raw_plan if isinstance(raw_plan, Mapping) else {}
    if not plan.get("executed") or int(plan.get("beat_count") or 0) <= 0:
        return [
            Finding(
                code="strategy_plan_not_executed",
                severity="review",
                message=(
                    f"Lesson records strategy_id='{strategy_id}' but meta.pedagogy_plan was not executed "
                    "with teaching beats."
                ),
            )
        ]
    return []


def check_lesson_structure_and_explanations(lesson: Mapping[str, Any]) -> list[Finding]:
    """Validate Task 4 educational rules: no filler slide, no MISSING explanations, full MCQ option explanations,
    plus Step 2 checks for OCR noise, self-contradictory MCQ rationales, filler examples, and missing passages."""
    from vlp.sources.reading_evidence import (
        CONCEPT_FAMILY_SOURCE_KIND,
        SOURCE_KIND_SPECS,
        looks_like_advertisement,
        looks_like_dialogue,
        looks_like_poem,
        negative,
        unexplained_negative,
    )

    findings: list[Finding] = []
    slides = [s for s in (lesson.get("slides") or []) if isinstance(s, Mapping)]
    raw_meta = lesson.get("meta")
    meta: Mapping[str, Any] = raw_meta if isinstance(raw_meta, Mapping) else {}

    for peer, repeated in (meta.get("duplicate_teaching") or {}).items():
        findings.append(Finding("duplicate_teaching", "review", f"Similar to {peer}: {', '.join(repeated)}"))
    policy = meta.get("delivery_policy")
    if isinstance(policy, Mapping):
        required = policy.get("required_qa_checks")
        stages = {str(s.get(key)) for s in slides for key in ("stage", "section_id")}
        pause = policy.get("thinking_pause_sec")
        satisfied = {
            "worked_example": "examples" in stages,
            "common_mistake": "common_mistake" in stages,
            "mcq_walkthrough": any(s.get("kind") == "mcq" for s in slides),
            "thinking_pause": isinstance(pause, (float, int)) and not isinstance(pause, bool) and pause > 0,
            "visual_anchor": any(
                isinstance(plan := s.get("visual_asset_plan"), Mapping)
                and plan.get("selected_source") in ("code_diagram", "textbook_crop")
                for s in slides
            ),
        }
        if isinstance(required, (list, tuple)):
            for check, passed in satisfied.items():
                if check in required and not passed:
                    findings.append(Finding(
                        f"missing_{check}", "review",
                        f"Teaching style calls for a {check.replace('_', ' ')}. Check the lesson before approval.",
                    ))

    for sl in slides:
        sid = str(sl.get("id") or "?")
        heading = str(sl.get("heading") or sl.get("title") or "").strip()
        if heading in FILLER_HEADINGS:
            findings.append(Finding(
                "filler_slide_present",
                "blocking",
                f"Slide {sid} uses the banned shared filler heading '{heading}'.",
            ))
        for key in ("explanation", "why", "why_right", "method", "common_mistake"):
            val = sl.get(key)
            if isinstance(val, str) and val.strip().upper() == "MISSING":
                findings.append(Finding(
                    "missing_explanation",
                    "blocking",
                    f"Slide {sid} has MISSING required field '{key}'. Do not render until supplied by teacher template.",
                ))
        why_wrong = sl.get("why_wrong")
        if isinstance(why_wrong, Mapping):
            seen_ww: dict[str, list[str]] = {}
            for opt_k, opt_v in why_wrong.items():
                ww_clean = str(opt_v or "").strip()
                if not ww_clean or ww_clean.upper() == "MISSING":
                    findings.append(Finding(
                        "missing_explanation",
                        "blocking",
                        f"Slide {sid} has MISSING why_wrong explanation for option {opt_k}.",
                    ))
                    continue
                if ww_clean.lower() in _BARE_WRONG_FILLERS:
                    findings.append(Finding(
                        "weak_wrong_rationale",
                        "review",
                        f"Slide {sid} option {opt_k} why_wrong is a bare filler with no reason: '{ww_clean}'.",
                    ))
                norm_ww = " ".join(ww_clean.lower().split())
                if len(norm_ww) >= 12:
                    seen_ww.setdefault(norm_ww, []).append(str(opt_k))
            for norm_ww, keys in seen_ww.items():
                if len(keys) >= 2:
                    findings.append(Finding(
                        "weak_wrong_rationale",
                        "review",
                        f"Slide {sid} repeats the identical why_wrong rationale for options {', '.join(keys)}: "
                        f"'{norm_ww[:80]}'.",
                    ))
        for line in sl.get("say") or []:
            if isinstance(line, str) and "MISSING" in line.upper().split():
                findings.append(Finding(
                    "missing_explanation",
                    "blocking",
                    f"Slide {sid} narration contains MISSING placeholder.",
                ))

        # Step 2: OCR artifact detection in displayed text fields and narration.
        text_blobs: list[str] = []
        for tkey in ("heading", "title", "q", "why", "why_right", "method", "source_passage", "explanation"):
            tval = sl.get(tkey)
            if isinstance(tval, str) and tval.strip():
                text_blobs.append(tval)
        for lkey in ("options", "points", "body", "say"):
            lval = sl.get(lkey)
            if isinstance(lval, list):
                text_blobs.extend(str(item) for item in lval if isinstance(item, str) and item.strip())
        text_blobs.extend(str(step.get("text") or "") for step in sl.get("why_steps") or [] if isinstance(step, dict))
        combined_text = " \n ".join(text_blobs)
        # Slice 2: Flag English UI label leaks on Marathi/Hindi slides.
        slide_lang = str(sl.get("language") or lesson.get("language") or "").strip().lower()
        if slide_lang in {"mr", "hi"} and _ENGLISH_UI_LEAK_RE.search(combined_text):
            findings.append(Finding(
                "english_ui_leak",
                "review",
                f"Slide {sid} ({slide_lang}) contains untranslated English UI label text.",
            ))
        for pat, desc in _OCR_NOISE_PATTERNS:
            if pat.search(combined_text):
                findings.append(Finding(
                    "ocr_artifact_detected",
                    "blocking",
                    f"Slide {sid} contains {desc}. Clean source text before rendering.",
                ))

        if str(sl.get("stage") or "") == "source_material":
            declared_kind = str(sl.get("source_kind") or "").strip().lower()
            declared_kind = "passage" if declared_kind == "source_passage" else declared_kind
            expected_kind = CONCEPT_FAMILY_SOURCE_KIND.get(str(meta.get("concept_family") or "").strip().lower())
            src_txt = str(sl.get("source_passage") or "")
            heading_low = str(sl.get("heading") or "").strip().lower()
            if expected_kind and declared_kind and declared_kind != expected_kind:
                findings.append(Finding(
                    "mislabelled_source_kind",
                    "blocking",
                    f"Slide {sid} has source_kind '{declared_kind}' but lesson concept_family expects '{expected_kind}'.",
                ))
            elif declared_kind == "passage":
                if looks_like_poem(src_txt):
                    findings.append(Finding(
                        "mislabelled_source_kind",
                        "blocking",
                        f"Slide {sid} is labelled 'passage' (उतारा) but its text declares a poem (कविता).",
                    ))
                elif looks_like_dialogue(src_txt):
                    findings.append(Finding(
                        "mislabelled_source_kind",
                        "blocking",
                        f"Slide {sid} is labelled 'passage' (उतारा) but its text is a dialogue (संवाद).",
                    ))
                elif looks_like_advertisement(src_txt):
                    findings.append(Finding(
                        "mislabelled_source_kind",
                        "blocking",
                        f"Slide {sid} is labelled 'passage' (उतारा) but its text is an advertisement (जाहिरात).",
                    ))
            if declared_kind in SOURCE_KIND_SPECS and heading_low:
                for other_kind, other_spec in SOURCE_KIND_SPECS.items():
                    if other_kind == declared_kind or other_kind == "source_material":
                        continue
                    if any(tok in heading_low for tok in other_spec["heading_tokens"]):
                        findings.append(Finding(
                            "mislabelled_source_kind",
                            "blocking",
                            f"Slide {sid} heading mentions '{other_kind}' but source_kind is '{declared_kind}'.",
                        ))
                        break

        # Step 2: Instruction-only filler example detection.
        if str(sl.get("stage") or sl.get("section_id") or "") == "examples":
            for item in sl.get("points") or sl.get("body") or []:
                if isinstance(item, str) and any(phrase in item for phrase in _FILLER_EXAMPLE_PHRASES):
                    findings.append(Finding(
                        "filler_example",
                        "blocking",
                        f"Slide {sid} example repeats a generic instruction instead of a concrete example: '{item.strip()}'.",
                    ))
                    break

    if str(meta.get("lesson_mode") or "") == "syllabus_concept":
        stages_present = {str(sl.get("stage") or sl.get("section_id") or "") for sl in slides}
        for req in ("concept", "examples", "common_mistake", "mcq"):
            if req not in stages_present:
                findings.append(Finding(
                    "missing_required_stage",
                    "blocking",
                    f"Syllabus concept lesson is missing required stage '{req}'.",
                ))
        if _is_comprehension_lesson(meta, lesson):
            has_passage = False
            visible: list[str] = []
            readings: dict[str, str] = {}
            previous_was_source = False
            for scene in slides:
                if scene.get("stage") == "source_material" or scene.get("kind") in {"passage", "poem", "dialogue"}:
                    if not previous_was_source:
                        visible.clear()
                    body = scene.get("body") or []
                    lines = [body] if isinstance(body, str) else [str(x) for x in body]
                    visible.extend(lines)
                    readings[str(scene.get("id"))] = " ".join(lines)
                    previous_was_source = True
                    has_passage |= bool(" ".join(visible).strip())
                    continue
                previous_was_source = False
                if scene.get("kind") != "mcq":
                    continue
                name = scene.get("id", "?")
                # Consecutive readings can belong to different questions. Legacy lessons use the preceding block.
                refs = scene.get("source_slide_ids")
                if refs is None:
                    context = visible
                elif isinstance(refs, list) and all(isinstance(ref, str) and ref in readings for ref in refs):
                    context = [readings[ref] for ref in refs]
                else:
                    context = []
                shown = " ".join(" ".join(context).split())
                quotes = [str(step.get("text") or "") for step in scene.get("why_steps") or []
                          if isinstance(step, dict) and step.get("kind") == "evidence"]
                if not quotes or any(not q.strip() or " ".join(q.split()) not in shown for q in quotes):
                    findings.append(Finding(
                        "missing_visible_evidence", "blocking",
                        f"MCQ {name} needs a quoted clue from the preceding reading. Check the source and rebuild.",
                    ))
                if unexplained_negative(str(scene.get("q") or ""), str(scene.get("why_right") or "")):
                    findings.append(Finding(
                        "unexplained_negative_selection", "blocking",
                        f"MCQ {name} must explain the negative selection against the source. Review the reasoning.",
                    ))
            if not has_passage:
                findings.append(Finding(
                    "missing_source_passage",
                    "blocking",
                    "Comprehension lesson does not include a visible source "
                    "passage/poem/dialogue/advertisement for evidence-based solving.",
                ))

        # Flag duplicate placeholder content repeated between examples and practice slides
        # (both exact matches and partial copies like 2 of 3 example items reused in practice).
        example_items = {
            item.strip()
            for sl in slides
            if str(sl.get("stage") or sl.get("section_id") or "") == "examples"
            for item in (sl.get("points") or sl.get("body") or [])
            if isinstance(item, str) and item.strip()
        }
        for sl in slides:
            if str(sl.get("stage") or sl.get("section_id") or "") != "practice" or sl.get("kind") == "mcq":
                continue
            sid = str(sl.get("id") or "?")
            raw_prac = sl.get("points") or sl.get("body") or []
            prac_items = {item.strip() for item in raw_prac if isinstance(item, str) and item.strip()}
            reveal_raw = sl.get("reveal_body")
            if isinstance(reveal_raw, list):
                # A masked prompt and its revealed answer count as one exercise.
                for index, answer in enumerate(reveal_raw):
                    if isinstance(answer, str) and answer.strip() in example_items:
                        if index < len(raw_prac) and isinstance(raw_prac[index], str):
                            prac_items.discard(raw_prac[index].strip())
                        prac_items.add(answer.strip())
            if example_items and prac_items:
                overlap = prac_items & example_items
                if prac_items == example_items:
                    findings.append(Finding(
                        "duplicate_examples_practice",
                        "review",
                        f"Practice slide {sid} repeats the exact items from the examples slide.",
                    ))
                elif overlap:
                    findings.append(Finding(
                        "duplicate_examples_practice",
                        "review",
                        f"Practice slide {sid} reuses {len(overlap)} of {len(prac_items)} items "
                        "from the examples slide instead of unseen practice.",
                    ))
            if isinstance(reveal_raw, list):
                reveal_items = [item.strip() for item in reveal_raw if isinstance(item, str) and item.strip()]
                body_items = [item.strip() for item in raw_prac if isinstance(item, str) and item.strip()]
                if not reveal_items or reveal_items == body_items:
                    findings.append(Finding(
                        "practice_missing_answer_reveal",
                        "review",
                        f"Practice slide {sid} repeats the prompt as its reveal instead of "
                        "showing an answer and explanation.",
                    ))

        # Step 2/A: Never present a raw common mistake verbatim as a recommended revision takeaway.
        mistake_points: set[str] = set()
        for sl in slides:
            if str(sl.get("stage") or sl.get("section_id") or "") == "common_mistake":
                for pt in sl.get("points") or sl.get("body") or []:
                    if isinstance(pt, str) and pt.strip():
                        mistake_points.add(pt.strip())
        if mistake_points:
            for sl in slides:
                if str(sl.get("stage") or sl.get("section_id") or "") in ("revision", "recap") or sl.get("kind") == "recap":
                    for item in sl.get("items") or sl.get("points") or sl.get("body") or []:
                        if isinstance(item, str):
                            item_s = item.strip()
                            if item_s in mistake_points and not any(h in item_s.lower() for h in _AVOIDANCE_PREFIX_HINTS):
                                findings.append(Finding(
                                    "mistake_as_revision_takeaway",
                                    "blocking",
                                    f"Revision slide {sl.get('id') or '?'} repeats common mistake "
                                    f"verbatim without avoidance framing: '{item_s[:100]}'.",
                                ))
        for sl in slides:
            if sl.get("kind") in ("mcq", "practice"):
                sid = str(sl.get("id") or "?")
                raw_opts = sl.get("options")
                opts: list[Any] = raw_opts if isinstance(raw_opts, list) else []
                for o_idx, opt in enumerate(opts, start=1):
                    opt_s = str(opt or "").strip()
                    if len(opt_s) > MAX_MCQ_OPTION_CHARS:
                        findings.append(Finding(
                            "mcq_option_too_long",
                            "blocking",
                            f"MCQ {sid} option {o_idx} is {len(opt_s)} chars (max {MAX_MCQ_OPTION_CHARS}); "
                            "shorten or clean leaked OCR text before rendering.",
                        ))
                ans = sl.get("answer")
                if not str(sl.get("method") or "").strip():
                    findings.append(Finding("missing_explanation", "blocking", f"MCQ {sid} missing 'method'."))
                why_right_text = str(sl.get("why_right") or "").strip()
                if not why_right_text:
                    findings.append(Finding("missing_explanation", "blocking", f"MCQ {sid} missing 'why_right'."))
                else:
                    stem_low = str(sl.get("q") or "").strip().lower()
                    wr_low = why_right_text.lower()
                    is_negative_q = negative(stem_low)
                    if not is_negative_q and any(h in wr_low for h in _CONTRADICTORY_RIGHT_HINTS):
                        findings.append(Finding(
                            "contradictory_rationale",
                            "blocking",
                            f"MCQ {sid} why_right contradicts a positive question stem: '{why_right_text[:120]}'.",
                        ))
                raw_paper_ref = str(sl.get("paper_ref") or "").strip()
                has_paper_ref = bool(raw_paper_ref) and raw_paper_ref.upper() != "MISSING"
                raw_qref = sl.get("question_ref")
                has_qref = (
                    isinstance(raw_qref, Mapping)
                    and bool(str(raw_qref.get("key") or "").strip())
                    and str(raw_qref.get("q") or "").strip() != ""
                )
                if not has_paper_ref and not has_qref:
                    findings.append(Finding(
                        "missing_paper_ref",
                        "blocking",
                        f"MCQ {sid} is missing a paper_ref or question_ref.",
                    ))
                av = sl.get("answer_verification")
                av_status = str(av.get("status") or "") if isinstance(av, Mapping) else ""
                if av_status == "mismatch":
                    findings.append(Finding(
                        "answer_key_mismatch",
                        "blocking",
                        "MCQ " + sid + " answer contradicts official answer key: "
                        + str(av.get("detail") if isinstance(av, Mapping) else ""),
                    ))
                elif av_status in {"needs_review", "machine_validated"} and isinstance(av, Mapping):
                    from vlp.qa.truth_verifier import local_answer_evidence

                    evidence = local_answer_evidence(sl)
                    if not evidence or av.get("local_check") != evidence:
                        findings.append(Finding("unverified_answer", "blocking",
                                                f"MCQ {sid} failed local answer revalidation."))
                    elif has_qref:
                        findings.append(Finding("unkeyed_question", "review",
                                                f"MCQ {sid} was solved locally without an official key."))
                elif av_status not in {"verified_official_key", "human_verified"}:
                    findings.append(Finding(
                        "unverified_answer",
                        "blocking",
                        f"MCQ {sid} answer lacks official answer-key or human verification (status={av_status or 'missing'}).",
                    ))
                raw_ww = sl.get("why_wrong")
                ww: Mapping[Any, Any] = raw_ww if isinstance(raw_ww, Mapping) else {}
                if isinstance(ans, list):
                    ans_set = set(ans)
                elif isinstance(ans, int) and not isinstance(ans, bool):
                    ans_set = {ans}
                else:
                    ans_set = set()
                for idx in range(1, len(opts) + 1):
                    if idx not in ans_set:
                        reason = ww.get(str(idx)) if str(idx) in ww else ww.get(idx)
                        if not str(reason or "").strip() or str(reason).strip().upper() == "MISSING":
                            findings.append(Finding(
                                "missing_explanation",
                                "blocking",
                                f"MCQ {sid} missing why_wrong explanation for option {idx}.",
                            ))
    subject_raw = str(meta.get("subject") or "").strip().lower()
    is_maths_lesson = subject_raw in {"math", "maths", "mathematics", "गणित"}
    for sl in slides:
        if not is_maths_lesson:
            break
        stage_key = str(sl.get("stage") or sl.get("section_id") or "").strip().lower()
        if stage_key != "concept":
            continue
        vap = sl.get("visual_asset_plan")
        selected = str(vap.get("selected_source") or "") if isinstance(vap, Mapping) else ""
        if selected not in {"code_diagram", "textbook_crop"}:
            sid = str(sl.get("id") or "?")
            findings.append(Finding(
                "missing_math_diagram",
                "review",
                f"Maths concept slide {sid} has no diagram or verified crop "
                f"(selected_source={selected or 'none'}).",
            ))
    from vlp.qa.truth_verifier import verify_slide_truth_all_subjects

    lesson_lang = str(lesson.get("language") or "mr")
    lesson_subj = str(meta.get("subject") or "")
    for sl in slides:
        res = verify_slide_truth_all_subjects(
            sl,
            subject=str(sl.get("subject") or lesson_subj),
            language=str(sl.get("language") or lesson_lang),
        )
        for err in res.get("errors") or []:
            findings.append(Finding(str(err["code"]), str(err.get("severity") or "blocking"), str(err["message"])))
    findings.extend(check_semantic_answer_leakage(lesson))
    findings.extend(check_mandatory_diagram_coverage(lesson))
    findings.extend(check_strategy_plan_executed(lesson))
    return findings
