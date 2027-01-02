"""Layer 1 generalized exact math & MCQ truth verifier (local-first, zero AI).

Deterministically verifies computable MCQ families across Marathi and English:
- ``number_reading``  (e.g. '५२३११ या संख्येचे योग्य वाचन काय आहे?')
- ``place_value``     (e.g. '4527 मध्ये 5 ची स्थानिक किंमत किती?')
- ``face_value``      (e.g. '4527 मध्ये 5 ची दर्शनी किंमत किती?')
- ``expanded_form``   (e.g. '4204 ची विस्तारित मांडणी कोणती?')

Returns structured per-slide truth records for both ``educational_qa.py`` (blocking findings
in ``vlp review``) and the Advance Editor API (per-slide Truth Badges).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from vlp.audio.marathi_numbers import _HUNDREDS, _UNDER_100, number_words

_DEV_TO_ASCII = str.maketrans("०१२३४५६७८९", "0123456789")
_DIGIT_RUN_RE = re.compile(r"[0-9०-९]+(?:,[0-9०-९]{2,3})+|[0-9०-९]+")
_CLEAN_PUNCT_RE = re.compile(r"[^\w\u0900-\u097F\s+]")

# Reuse canonical Marathi words from vlp.audio.marathi_numbers
_MR_UNITS: dict[str, int] = {w: i for i, w in enumerate(_UNDER_100)}
_MR_UNITS["शंभर"] = 100
_MR_HUNDREDS: dict[str, int] = {w: m * 100 for m, w in _HUNDREDS.items()}
_MR_SCALES: dict[str, int] = {"हजार": 1000, "लाख": 100_000, "लक्ष": 100_000, "कोटी": 10_000_000}

# Minimal English number-word tables for future English-medium series
_EN_UNITS: dict[str, int] = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
    "seventy": 70, "eighty": 80, "ninety": 90,
}
_EN_SCALES: dict[str, int] = {"thousand": 1000, "lakh": 100_000, "million": 1_000_000, "crore": 10_000_000}


@dataclass(frozen=True)
class MathCheckError:
    code: str
    message: str
    expected: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "expected": self.expected}


def _extract_ints(text: str) -> list[int]:
    out: list[int] = []
    for m in _DIGIT_RUN_RE.finditer(text or ""):
        raw = m.group(0).translate(_DEV_TO_ASCII).replace(",", "")
        try:
            out.append(int(raw))
        except ValueError:
            continue
    return out


def parse_marathi_number_words(text: str) -> int | None:
    """Parse canonical Marathi number words into an int; reject malformed duplicate place words."""
    cleaned = _CLEAN_PUNCT_RE.sub(" ", (text or "").translate(_DEV_TO_ASCII)).strip()
    tokens = [t for t in cleaned.split() if t and t != "+"]
    if not tokens:
        return None
    total = 0
    current = 0
    seen_hundred = False
    used_scales: set[int] = set()
    matched_any = False

    for tok in tokens:
        if tok in _MR_SCALES:
            scale = _MR_SCALES[tok]
            if scale in used_scales:
                return None
            used_scales.add(scale)
            mult = current if current > 0 else 1
            total += mult * scale
            current = 0
            seen_hundred = False
            matched_any = True
        elif tok in _MR_HUNDREDS:
            if seen_hundred:
                return None  # Reject malformed phrasing like 'तीनशे एकशे अकरा'
            current += _MR_HUNDREDS[tok]
            seen_hundred = True
            matched_any = True
        elif tok in _MR_UNITS:
            val = _MR_UNITS[tok]
            if val == 100 and seen_hundred:
                return None
            if val == 100:
                seen_hundred = True
            current += val
            matched_any = True
        else:
            # Ignore non-numeric filler tokens only if we haven't started malformed mid-number
            return None
    return (total + current) if matched_any else None


def parse_english_number_words(text: str) -> int | None:
    """Parse standard English number words into an int."""
    cleaned = _CLEAN_PUNCT_RE.sub(" ", (text or "").lower().replace("-", " ")).strip()
    tokens = [t for t in cleaned.split() if t and t not in ("and", "+")]
    if not tokens:
        return None
    total = 0
    current = 0
    matched_any = False
    for tok in tokens:
        if tok in _EN_SCALES:
            mult = current if current > 0 else 1
            total += mult * _EN_SCALES[tok]
            current = 0
            matched_any = True
        elif tok == "hundred":
            current = (current if current > 0 else 1) * 100
            matched_any = True
        elif tok in _EN_UNITS:
            current += _EN_UNITS[tok]
            matched_any = True
        else:
            return None
    return (total + current) if matched_any else None


def parse_number_words(text: str) -> int | None:
    """Try Marathi then English number-word parsing."""
    val = parse_marathi_number_words(text)
    if val is not None:
        return val
    return parse_english_number_words(text)


def normalize_numerals(item: dict[str, Any], language: str) -> bool:
    """Normalize display fields only. Script identification exercises need both alphabets."""
    if language not in {"en", "mr"} or re.search("संख्याचिन्ह|आंतरराष्ट्रीय|देवनागरी|numeral script", str(item.get("q")), re.I):
        return False
    table = str.maketrans("0123456789", "०१२३४५६७८९") if language == "mr" else _DEV_TO_ASCII

    def convert(value: Any) -> Any:
        if isinstance(value, str):
            return value.translate(table)
        if isinstance(value, list):
            return [convert(v) for v in value]
        if isinstance(value, dict):
            return {k: convert(v) for k, v in value.items()}
        return value

    update = {k: convert(item[k]) for k in ("q", "options", "why_right", "why_wrong", "method") if k in item}
    if any(item[k] != v for k, v in update.items()):
        item.update(update)
        return True
    return False


def _valid_expanded_form(option_text: str, target: int) -> bool:
    """True when '+'-separated digits sum to target and each non-zero term is one place-value component."""
    if "+" not in option_text:
        return False
    previous = len(str(target))
    total = 0
    for term in option_text.split("+"):
        match = re.fullmatch(r"\s*(\d+)(?:\s*[×xX*]\s*(\d+))?\s*", term)
        if not match or len(term) > 100:
            return False
        digits, factor = match.groups()
        value = int(digits)
        if factor:
            if len(digits) != 1 or not re.fullmatch("10*", str(int(factor))):
                return False
            exponent = len(str(int(factor))) - 1
            value *= int(factor)
        elif value:
            if not re.fullmatch("[1-9]0*", str(value)):
                return False
            exponent = len(str(value)) - 1
        else:
            continue
        if exponent >= previous:
            return False
        previous = exponent
        total += value
    return total == target


def _expected_place_values(number: int, digit: int) -> set[int]:
    digits = str(abs(number))
    out: set[int] = set()
    for idx, ch in enumerate(digits):
        if int(ch) == digit:
            out.add(digit * (10 ** (len(digits) - 1 - idx)))
    return out


def _format_expected_reading(n: int, language: str) -> str:
    if (language or "").strip().lower().startswith("mr"):
        return f"{number_words(n)} ({n})"
    return str(n)


def verify_mcq_math(slide: Mapping[str, Any], *, language: str = "mr") -> tuple[list[str], list[MathCheckError], str | None]:
    """Run all applicable exact math checks on one MCQ slide.

    Returns ``(checks_passed, errors, expected_hint)``.
    """
    q = str(slide.get("q") or "").strip()
    options_raw = slide.get("options")
    options = [str(x).strip() for x in options_raw] if isinstance(options_raw, list) else []
    ans = slide.get("answer")
    if not q or not options or not isinstance(ans, int) or isinstance(ans, bool) or not (1 <= ans <= len(options)):
        return [], [], None

    q_low = q.lower()
    ans_text = options[ans - 1]
    sid = str(slide.get("id") or "?")
    nums_in_q = _extract_ints(q)
    checks: list[str] = []
    errors: list[MathCheckError] = []
    expected_hint: str | None = None

    # 1. Number reading / spelling ("वाचन", "अक्षरात", "in words", "read as")
    if nums_in_q and any(kw in q_low for kw in ("वाचन", "अक्षरात", "in words", "read as", "written in words")):
        target = nums_in_q[0]
        if target >= 10:
            expected_str = _format_expected_reading(target, language)
            expected_hint = expected_str
            parsed_options = [parse_number_words(opt) for opt in options]
            ans_val = parsed_options[ans - 1]
            if ans_val != target:
                got_label = str(ans_val) if ans_val is not None else "invalid phrasing"
                errors.append(MathCheckError(
                    "mcq_number_reading_mismatch",
                    f"MCQ {sid}: marked option ({ans}) '{ans_text}' reads as {got_label}, "
                    f"but the question asks for {target} (expected: {expected_str}).",
                    expected=expected_str,
                ))
            if target not in parsed_options:
                errors.append(MathCheckError(
                    "mcq_no_matching_option",
                    f"MCQ {sid}: none of the {len(options)} options correctly reads {target} "
                    f"(expected: {expected_str}).",
                    expected=expected_str,
                ))
            if not errors:
                checks.append("number_reading")

    # 2. Place value ("स्थानिक किंमत", "place value")
    if len(nums_in_q) >= 2 and any(kw in q_low for kw in ("स्थानिक किंमत", "place value")):
        # Handle both '4527 मध्ये 5 ची स्थानिक किंमत' (N, D) and 'place value of 5 in 4527' (D, N)
        a, b = nums_in_q[0], nums_in_q[1]
        if a >= 10 and 0 <= b <= 9:
            number, digit = a, b
        elif b >= 10 and 0 <= a <= 9:
            number, digit = b, a
        else:
            number, digit = -1, -1
        if number >= 10:
            expected_set = _expected_place_values(number, digit)
            if expected_set:
                expected_hint = ", ".join(str(v) for v in sorted(expected_set))
                ans_nums = _extract_ints(ans_text)
                if len(ans_nums) == 1 and ans_nums[0] not in expected_set:
                    errors.append(MathCheckError(
                        "mcq_place_value_mismatch",
                        f"MCQ {sid}: marked option ({ans}) '{ans_text}' is not a valid place value of "
                        f"digit {digit} in {number} (expected: {expected_hint}).",
                        expected=expected_hint,
                    ))
                elif len(ans_nums) == 1:
                    checks.append("place_value")

    # 3. Face value ("दर्शनी किंमत", "face value")
    if len(nums_in_q) >= 2 and any(kw in q_low for kw in ("दर्शनी किंमत", "face value")):
        a, b = nums_in_q[0], nums_in_q[1]
        digit = b if (a >= 10 and 0 <= b <= 9) else (a if (b >= 10 and 0 <= a <= 9) else -1)
        if 0 <= digit <= 9:
            expected_hint = str(digit)
            ans_nums = _extract_ints(ans_text)
            if len(ans_nums) == 1 and ans_nums[0] != digit:
                errors.append(MathCheckError(
                    "mcq_face_value_mismatch",
                    f"MCQ {sid}: marked option ({ans}) '{ans_text}' != face value {digit}.",
                    expected=str(digit),
                ))
            elif len(ans_nums) == 1:
                checks.append("face_value")

    # 4. Expanded form ("विस्तारित मांडणी", "expanded form")
    if nums_in_q and any(kw in q_low for kw in ("विस्तारित", "expanded form")):
        target = nums_in_q[0]
        if target >= 10 and "+" in ans_text:
            if not _valid_expanded_form(ans_text, target):
                errors.append(MathCheckError(
                    "mcq_expanded_form_mismatch",
                    f"MCQ {sid}: marked option ({ans}) '{ans_text}' is not a valid expanded form of {target}.",
                    expected=str(target),
                ))
            else:
                checks.append("expanded_form")

    return checks, errors, expected_hint


def verify_slide_truth(slide: Mapping[str, Any], *, language: str = "mr") -> dict[str, Any]:
    """Build the Advance Editor Truth Badge payload for a single slide."""
    sid = str(slide.get("id") or "?")
    kind = str(slide.get("kind") or "")
    av = slide.get("answer_verification")
    av_status = str(av.get("status") or "") if isinstance(av, Mapping) else ""

    checks: list[str] = []
    errors: list[MathCheckError] = []
    expected_hint: str | None = None
    if kind == "mcq":
        checks, errors, expected_hint = verify_mcq_math(slide, language=language)

    if errors:
        return {
            "slide_id": sid,
            "status": "error_blocked",
            "badge": "red",
            "label": "Error — Blocked",
            "verifier": "math_verifier",
            "checks": checks,
            "errors": [e.to_dict() for e in errors],
            "expected": expected_hint,
        }
    if av_status == "verified_official_key":
        return {
            "slide_id": sid,
            "status": "key_verified",
            "badge": "green",
            "label": "Key-Verified",
            "verifier": "official_key",
            "checks": checks,
            "errors": [],
            "expected": expected_hint,
        }
    if checks:
        return {
            "slide_id": sid,
            "status": "math_verified",
            "badge": "blue",
            "label": "Math-Verified",
            "verifier": "math_verifier",
            "checks": checks,
            "errors": [],
            "expected": expected_hint,
        }
    return {
        "slide_id": sid,
        "status": "needs_review",
        "badge": "yellow",
        "label": "Needs Review",
        "verifier": "none",
        "checks": [],
        "errors": [],
        "expected": None,
    }
