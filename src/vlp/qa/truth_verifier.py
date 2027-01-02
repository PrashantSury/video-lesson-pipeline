"""Unified Layer 1 deterministic truth verifier across ALL VLP subjects (zero AI).

Dispatches to:
- Universal MCQ checks (every subject): duplicate options, answer bounds, answer_text
  consistency, and why_wrong targeting the correct answer.
- Mathematics: delegates to ``vlp.qa.math_verifier`` plus simple arithmetic checks.
- Languages (Marathi / English): antonym-identical-pair check and passage quote grounding.
- IQ / Mental Ability: arithmetic number-series continuation check.
- Science / Social Studies: light unit/source consistency check (paired with Layer 2 blind critic).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from vlp.qa.math_verifier import verify_mcq_math

_DEV_TO_ASCII = str.maketrans("०१२३४५६७८९", "0123456789")
_ARITH_RE = re.compile(r"([0-9०-९]+)\s*([+\-−×x*÷/])\s*([0-9०-९]+)")
_SERIES_RE = re.compile(r"([0-9०-९]+(?:\s*,\s*[0-9०-९]+){2,})\s*,\s*\?")
_NORM_SPACE_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class TruthError:
    code: str
    severity: str  # "blocking" | "review"
    message: str
    expected: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
            "expected": self.expected,
        }


def _norm(text: str) -> str:
    return _NORM_SPACE_RE.sub(" ", (text or "").strip()).lower()


def _to_int(raw: str) -> int | None:
    try:
        return int(raw.translate(_DEV_TO_ASCII).replace(",", ""))
    except ValueError:
        return None


def _check_universal_mcq(slide: Mapping[str, Any]) -> tuple[list[str], list[TruthError]]:
    sid = str(slide.get("id") or "?")
    options_raw = slide.get("options")
    if not isinstance(options_raw, list) or not options_raw:
        return [], []
    options = [str(o).strip() for o in options_raw]
    errors: list[TruthError] = []
    checks: list[str] = []

    seen: dict[str, int] = {}
    dup_found = False
    for idx, opt in enumerate(options, 1):
        key = _norm(opt)
        if not key:
            continue
        if key in seen:
            dup_found = True
            errors.append(TruthError(
                "mcq_duplicate_options",
                "blocking",
                f"MCQ {sid}: options ({seen[key]}) and ({idx}) are identical ('{opt}').",
            ))
        else:
            seen[key] = idx
    if not dup_found:
        checks.append("unique_options")

    ans = slide.get("answer")
    if isinstance(ans, int) and not isinstance(ans, bool):
        if not (1 <= ans <= len(options)):
            errors.append(TruthError(
                "mcq_answer_out_of_range",
                "blocking",
                f"MCQ {sid}: answer index {ans} is outside 1..{len(options)}.",
            ))
            return checks, errors
        checks.append("answer_in_range")
        expected_text = options[ans - 1]
        raw_ans_text = slide.get("answer_text")
        if isinstance(raw_ans_text, str) and raw_ans_text.strip() and _norm(raw_ans_text) != _norm(expected_text):
            errors.append(TruthError(
                "mcq_answer_text_mismatch",
                "blocking",
                f"MCQ {sid}: answer_text '{raw_ans_text}' does not match option ({ans}) '{expected_text}'.",
                expected=expected_text,
            ))
        elif isinstance(raw_ans_text, list) and len(raw_ans_text) == 1:
            rec = str(raw_ans_text[0]).strip()
            if rec and _norm(rec) != _norm(expected_text):
                errors.append(TruthError(
                    "mcq_answer_text_mismatch",
                    "blocking",
                    f"MCQ {sid}: answer_text '{rec}' does not match option ({ans}) '{expected_text}'.",
                    expected=expected_text,
                ))
        raw_ww = slide.get("why_wrong")
        if isinstance(raw_ww, Mapping) and (str(ans) in raw_ww or ans in raw_ww):
            reason = str(raw_ww.get(str(ans), raw_ww.get(ans)) or "").strip()
            if reason and reason.upper() != "MISSING":
                errors.append(TruthError(
                    "mcq_why_wrong_targets_answer",
                    "blocking",
                    f"MCQ {sid}: why_wrong includes the marked correct answer option ({ans}).",
                ))
    return checks, errors


def _check_arithmetic_mcq(slide: Mapping[str, Any]) -> tuple[list[str], list[TruthError], str | None]:
    q = str(slide.get("q") or "")
    options_raw = slide.get("options")
    ans = slide.get("answer")
    if not isinstance(options_raw, list) or not isinstance(ans, int) or isinstance(ans, bool):
        return [], [], None
    if not (1 <= ans <= len(options_raw)):
        return [], [], None
    m = _ARITH_RE.search(q)
    if not m or ("=" not in q and "?" not in q):
        return [], [], None
    # Skip if it looks like a multi-operation word problem with more than one operator after match
    tail = q[m.end():]
    if any(op in tail for op in ("+", "×", "÷")) and "=" not in tail:
        return [], [], None
    a, op, b = _to_int(m.group(1)), m.group(2), _to_int(m.group(3))
    if a is None or b is None:
        return [], [], None
    expected_val: int | None = None
    if op == "+":
        expected_val = a + b
    elif op in ("-", "−"):
        expected_val = a - b
    elif op in ("×", "x", "*"):
        expected_val = a * b
    elif op in ("÷", "/") and b != 0 and a % b == 0:
        expected_val = a // b
    if expected_val is None:
        return [], [], None
    ans_text = str(options_raw[ans - 1]).strip()
    ans_num = _to_int(re.sub(r"[^0-9०-९\-]", "", ans_text))
    if ans_num is not None and ans_num != expected_val:
        sid = str(slide.get("id") or "?")
        return [], [TruthError(
            "mcq_arithmetic_mismatch",
            "blocking",
            f"MCQ {sid}: marked option ({ans}) '{ans_text}' != {a} {op} {b} = {expected_val}.",
            expected=str(expected_val),
        )], str(expected_val)
    if ans_num == expected_val:
        return ["arithmetic"], [], str(expected_val)
    return [], [], None


def local_answer_evidence(item: Mapping[str, Any]) -> dict[str, Any] | None:
    """Independently solve a supported complete stem. Never trust a stored badge."""
    from vlp.audio.marathi_numbers import number_words
    from vlp.qa.math_verifier import parse_marathi_number_words

    stem = _norm(str(item.get("q") or "")).translate(_DEV_TO_ASCII)
    raw = item.get("options")
    answer = item.get("answer")
    if not isinstance(raw, list) or len(raw) < 2 or type(answer) is not int:
        return None
    options = [_norm(str(v)).translate(_DEV_TO_ASCII) for v in raw]
    if len(set(options)) != len(options) or not 1 <= answer <= len(options):
        return None
    reading = re.fullmatch(r"([1-9][0-9]{1,5}) या संख्येचे (?:योग्य )?वाचन (?:काय|कोणते) आहे\s*\?", stem)
    if reading:
        target = int(reading[1])
        values = [parse_marathi_number_words(opt) for opt in options]
        if values.count(target) != 1 or options[answer - 1] != number_words(target) or values[answer - 1] != target:
            return None
        return {"rule": "number_reading", "expected": str(target)}
    place = re.fullmatch(
        r"([1-9][0-9]{1,5}) (?:या संख्येत|मध्ये) ([0-9]) (?:या अंकाची|ची) "
        r"(स्थानिक|दर्शनी) किंमत (?:किती|कोणती)\s*\?", stem,
    )
    expanded = re.fullmatch(r"(?:संख्या )?([1-9][0-9]{1,5}) (?:या संख्येची|ची) विस्तारित मांडणी (?:कोणती|काय आहे)\s*\?", stem)
    if expanded:
        from vlp.qa.math_verifier import _valid_expanded_form

        if not all(re.fullmatch(r"\d{1,6}(?:\s*[×xX*]\s*\d{1,6})?(?:\s*\+\s*\d{1,6}(?:\s*[×xX*]\s*\d{1,6})?)+", opt)
                   for opt in options):
            return None
        valid = [_valid_expanded_form(opt, int(expanded[1])) for opt in options]
        if valid.count(True) != 1 or not valid[answer - 1]:
            return None
        return {"rule": "expanded_form", "expected": expanded[1]}
    if not all(re.fullmatch(r"-?[0-9]{1,12}", opt) for opt in options):
        return None
    if len({int(opt) for opt in options}) != len(options):
        return None
    if place:
        digits, digit, kind = place.groups()
        if digits.count(digit) != 1:
            return None
        value = int(digit) * (10 ** digits[::-1].index(digit) if kind == "स्थानिक" else 1)
        if int(options[answer - 1]) != value:
            return None
        return {"rule": "place_value" if kind == "स्थानिक" else "face_value", "expected": str(value)}
    if not re.fullmatch(_ARITH_RE.pattern + r"\s*(?:=\s*\??|\?)", stem):
        return None
    checks, errors, expected = _check_arithmetic_mcq(item)
    if errors or "arithmetic" not in checks:
        return None
    return {"rule": "arithmetic", "expected": expected}


def conflicting_descriptor_reason(option: str, right: str, wrong: str) -> bool:
    """Match explicit opposing claims about the same modifier and referent."""
    if not option.strip():
        return False
    denied = re.search(
        rf"(?:^|\s)['‘]?{re.escape(option.strip())}['’]? (?:हे |हा )?(?:विशेषण |शब्द )?"
        r"(\S+साठी) वापरलेल[ेा] नाही", wrong,
    )
    if not denied:
        return False
    for clause in re.split(r"[.;।!?]", right):
        if (
            re.search(rf"(?:^|[\s'‘]){re.escape(option.strip())}(?:['’\s,]|$)", clause)
            and f"{denied[1]} वापरले आहेत" in clause
        ):
            return True
    return False


def _check_language_slide(slide: Mapping[str, Any]) -> tuple[list[str], list[TruthError]]:
    sid = str(slide.get("id") or "?")
    checks: list[str] = []
    errors: list[TruthError] = []

    q = str(slide.get("q") or "").lower()
    options_raw = slide.get("options")
    ans = slide.get("answer")
    wrong = slide.get("why_wrong")
    if isinstance(options_raw, list) and isinstance(wrong, Mapping):
        for i, option in enumerate(options_raw, 1):
            if conflicting_descriptor_reason(
                str(option), str(slide.get("why_right") or ""), str(wrong.get(str(i), wrong.get(i, ""))),
            ):
                errors.append(TruthError(
                    "contradictory_descriptor", "blocking",
                    f"MCQ {sid}: explanation for option {i} denies the description used in why_right.",
                ))
    if (
        isinstance(options_raw, list)
        and isinstance(ans, int)
        and not isinstance(ans, bool)
        and 1 <= ans <= len(options_raw)
        and any(kw in q for kw in ("विरुद्धार्थी", "antonym", "opposite"))
    ):
        ans_text = _norm(str(options_raw[ans - 1]))
        # Detect patterns like "'दिवस' चा विरुद्धार्थी" or "opposite of hot"
        for m in re.finditer(r"['\"]([^'\"]+)['\"]", q):
            word = _norm(m.group(1))
            if word and ans_text and word == ans_text:
                errors.append(TruthError(
                    "lang_antonym_identical_pair",
                    "blocking",
                    f"MCQ {sid}: marked opposite '{options_raw[ans - 1]}' is identical to the source word '{m.group(1)}'.",
                ))
        if not errors:
            checks.append("antonym_not_identical")

    quote = str(slide.get("evidence_quote") or "").strip()
    passage = str(slide.get("source_excerpt") or slide.get("passage") or "").strip()
    if quote and passage:
        if _norm(quote) not in _norm(passage):
            errors.append(TruthError(
                "lang_quote_not_in_passage",
                "review",
                f"Slide {sid}: evidence_quote was not found verbatim in source_excerpt/passage.",
            ))
        else:
            checks.append("quote_in_passage")

    return checks, errors


def _check_iq_number_series(slide: Mapping[str, Any]) -> tuple[list[str], list[TruthError], str | None]:
    q = str(slide.get("q") or "")
    options_raw = slide.get("options")
    ans = slide.get("answer")
    if not isinstance(options_raw, list) or not isinstance(ans, int) or isinstance(ans, bool):
        return [], [], None
    if not (1 <= ans <= len(options_raw)):
        return [], [], None
    m = _SERIES_RE.search(q)
    if not m:
        return [], [], None
    nums = [_to_int(tok.strip()) for tok in m.group(1).split(",")]
    if any(n is None for n in nums) or len(nums) < 3:
        return [], [], None
    vals = [n for n in nums if n is not None]
    diffs = [vals[i + 1] - vals[i] for i in range(len(vals) - 1)]
    if len(set(diffs)) != 1 or diffs[0] == 0:
        return [], [], None
    expected_val = vals[-1] + diffs[0]
    ans_text = str(options_raw[ans - 1]).strip()
    ans_num = _to_int(re.sub(r"[^0-9०-९\-]", "", ans_text))
    if ans_num is not None and ans_num != expected_val:
        sid = str(slide.get("id") or "?")
        return [], [TruthError(
            "iq_number_series_mismatch",
            "blocking",
            f"MCQ {sid}: marked option ({ans}) '{ans_text}' does not continue arithmetic series (expected {expected_val}).",
            expected=str(expected_val),
        )], str(expected_val)
    if ans_num == expected_val:
        return ["iq_number_series"], [], str(expected_val)
    return [], [], None


_MR_UNIT_VALUES: tuple[tuple[str, int], ...] = (
    ("दहा हजार", 10_000),
    ("लाख", 100_000),
    ("दशलक्ष", 1_000_000),
    ("कोटी", 10_000_000),
)


def _check_place_value_unit_definitions(slide: Mapping[str, Any]) -> tuple[list[str], list[TruthError]]:
    """Catch wrong numeric definitions of Indian place-value units in explanations (e.g. दशलक्ष = 10 crore)."""
    sid = str(slide.get("id") or "?")
    texts: list[str] = [str(slide.get("why_right") or "")]
    ww = slide.get("why_wrong")
    if isinstance(ww, Mapping):
        texts.extend(str(v) for v in ww.values())
    elif isinstance(ww, list):
        texts.extend(str(v) for v in ww)
    method = slide.get("method")
    if isinstance(method, list):
        texts.extend(str(v) for v in method)
    elif isinstance(method, str):
        texts.append(method)
    body = slide.get("body")
    if isinstance(body, list):
        texts.extend(str(v) for v in body)

    errors: list[TruthError] = []
    checked = False
    for text in texts:
        if not text:
            continue
        norm_text = text.translate(_DEV_TO_ASCII)
        for unit, expected in _MR_UNIT_VALUES:
            pat = rf"[\"'\u2018\u2019\u201c\u201d]?{re.escape(unit)}[\"'\u2018\u2019\u201c\u201d]?\s*म्हणजे\s*([0-9][0-9,]*)"
            for m in re.finditer(pat, norm_text):
                raw_val = m.group(1).replace(",", "")
                try:
                    actual = int(raw_val)
                except ValueError:
                    continue
                checked = True
                if actual != expected:
                    errors.append(TruthError(
                        "place_value_unit_mismatch",
                        "blocking",
                        f"Slide {sid}: '{unit}' is defined as {actual:,}, expected {expected:,}.",
                        expected=str(expected),
                    ))
    return (["place_value_unit_definitions"] if checked and not errors else []), errors


def verify_slide_truth_all_subjects(
    slide: Mapping[str, Any],
    *,
    subject: str = "",
    language: str = "mr",
) -> dict[str, Any]:
    """Run universal + subject-specific deterministic Layer 1 checks and return Truth Badge payload."""
    sid = str(slide.get("id") or "?")
    kind = str(slide.get("kind") or "")
    subj = (subject or "").strip().lower()
    av = slide.get("answer_verification")
    av_status = str(av.get("status") or "") if isinstance(av, Mapping) else ""

    checks: list[str] = []
    errors: list[TruthError] = []
    expected_hint: str | None = None

    if kind == "mcq":
        u_checks, u_errors = _check_universal_mcq(slide)
        checks.extend(u_checks)
        errors.extend(u_errors)

        if subj in {"", "math", "maths", "mathematics", "गणित"}:
            m_checks, m_errors, m_exp = verify_mcq_math(slide, language=language)
            checks.extend(m_checks)
            for me in m_errors:
                errors.append(TruthError(me.code, "blocking", me.message, me.expected))
            expected_hint = expected_hint or m_exp

            a_checks, a_errors, a_exp = _check_arithmetic_mcq(slide)
            checks.extend(a_checks)
            errors.extend(a_errors)
            expected_hint = expected_hint or a_exp

            pv_checks, pv_errors = _check_place_value_unit_definitions(slide)
            checks.extend(pv_checks)
            errors.extend(pv_errors)

        if subj in {"", "iq", "mental_ability", "intelligence", "बुद्धिमत्ता"}:
            iq_checks, iq_errors, iq_exp = _check_iq_number_series(slide)
            checks.extend(iq_checks)
            errors.extend(iq_errors)
            expected_hint = expected_hint or iq_exp

    if subj in {"", "marathi", "english", "hindi", "language", "मराठी", "इंग्रजी"} or slide.get("evidence_quote"):
        l_checks, l_errors = _check_language_slide(slide)
        checks.extend(l_checks)
        errors.extend(l_errors)

    blocking_errors = [e for e in errors if e.severity == "blocking"]
    review_errors = [e for e in errors if e.severity != "blocking"]
    domain_checks = [c for c in checks if c not in {"unique_options", "answer_in_range"}]

    if blocking_errors:
        return {
            "slide_id": sid,
            "subject": subj or "general",
            "status": "error_blocked",
            "badge": "red",
            "label": "Error — Blocked",
            "verifier": "truth_verifier",
            "checks": checks,
            "errors": [e.to_dict() for e in errors],
            "expected": expected_hint,
        }
    if av_status == "verified_official_key":
        return {
            "slide_id": sid,
            "subject": subj or "general",
            "status": "key_verified",
            "badge": "green",
            "label": "Key-Verified",
            "verifier": "official_key",
            "checks": checks,
            "errors": [e.to_dict() for e in review_errors],
            "expected": expected_hint,
        }
    if domain_checks and not review_errors:
        return {
            "slide_id": sid,
            "subject": subj or "general",
            "status": "math_verified" if subj in {"math", "maths", "mathematics", "गणित"} else "rule_verified",
            "badge": "blue",
            "label": "Math-Verified" if subj in {"math", "maths", "mathematics", "गणित"} else "Rule-Verified",
            "verifier": "truth_verifier",
            "checks": checks,
            "errors": [],
            "expected": expected_hint,
        }
    return {
        "slide_id": sid,
        "subject": subj or "general",
        "status": "needs_review",
        "badge": "yellow",
        "label": "Needs Review",
        "verifier": "truth_verifier" if review_errors else "none",
        "checks": checks,
        "errors": [e.to_dict() for e in review_errors],
        "expected": expected_hint,
    }


_TRAILING_OCR_NOISE_RE = re.compile(r"(\?)\s+[कखगघABCDabcd][ः:]?\s*$")
_TRAILING_OPT_GARBAGE_RE = re.compile(
    r"(?:\s+[०-९0-9]+\s*[%<>:#|]+\s*.*|\s+[०-९0-9]{1,3}\))\s*$"
)
_ASCII_TO_DEV = str.maketrans("0123456789", "०१२३४५६७८९")


def clean_ocr_noise(text: str, *, is_option: bool = False) -> str:
    """Remove unambiguous trailing PDF/OCR artifacts from question stems and options."""
    if not isinstance(text, str):
        return text
    cleaned = text.strip()
    if is_option:
        cleaned = _TRAILING_OPT_GARBAGE_RE.sub("", cleaned).strip()
    else:
        cleaned = _TRAILING_OCR_NOISE_RE.sub(r"\1", cleaned).strip()
    return cleaned


def _format_indian(value: int, *, devanagari: bool = False) -> str:
    s = str(value)
    if len(s) <= 3:
        out = s
    else:
        head, tail = s[:-3], s[-3:]
        groups: list[str] = []
        while len(head) > 2:
            groups.append(head[-2:])
            head = head[:-2]
        if head:
            groups.append(head)
        out = ",".join(reversed(groups)) + "," + tail
    return out.translate(_ASCII_TO_DEV) if devanagari else out


def _repair_place_value_text(text: str) -> tuple[str, bool]:
    """Fix wrong numeric definitions of Indian place-value units inside a single text string."""
    changed = False
    out = text
    for unit, expected in _MR_UNIT_VALUES:
        pat = rf"([\"'\u2018\u2019\u201c\u201d]?{re.escape(unit)}[\"'\u2018\u2019\u201c\u201d]?\s*म्हणजे\s*)([0-9०-९][0-9०-९,]*)"

        def _repl(m: re.Match[str], _exp: int = expected) -> str:
            nonlocal changed
            raw_num = m.group(2)
            ascii_digits = raw_num.translate(_DEV_TO_ASCII).replace(",", "")
            try:
                actual = int(ascii_digits)
            except ValueError:
                return m.group(0)
            if actual == _exp:
                return m.group(0)
            changed = True
            use_dev = any("\u0966" <= ch <= "\u096f" for ch in raw_num)
            return m.group(1) + _format_indian(_exp, devanagari=use_dev)

        out = re.sub(pat, _repl, out)
    return out, changed


def auto_repair_mcq_from_sources(
    mcq: dict[str, Any],
    *,
    sources_root: Path | None = None,
    subject: str = "",
    language: str = "mr",
) -> list[dict[str, Any]]:
    """Deterministically repair an MCQ from authoritative official keys and Layer 1 truth checks.

    Works across any series/subject. Never forges human verification or overrides an official key.
    Returns a list of repair records describing every change applied in place.
    """
    repairs: list[dict[str, Any]] = []

    if subject.lower() in {"math", "maths", "mathematics"}:
        from vlp.qa.math_verifier import normalize_numerals

        if normalize_numerals(mcq, language):
            repairs.append({"field": "mcq", "code": "numeral_script", "source": "deterministic_cleanup"})

    # 1. Strip unambiguous trailing OCR noise on question stems and options.
    raw_q = mcq.get("q")
    if isinstance(raw_q, str):
        cleaned_q = clean_ocr_noise(raw_q, is_option=False)
        if cleaned_q != raw_q and cleaned_q != raw_q.strip():
            mcq["q"] = cleaned_q
            repairs.append({"field": "q", "code": "ocr_trailing_noise", "source": "deterministic_cleanup"})
    raw_opts = mcq.get("options")
    if isinstance(raw_opts, list):
        new_opts: list[Any] = []
        opts_changed = False
        for opt in raw_opts:
            if isinstance(opt, str):
                cleaned_opt = clean_ocr_noise(opt, is_option=True)
                if cleaned_opt and cleaned_opt != opt.strip():
                    opts_changed = True
                    new_opts.append(cleaned_opt)
                    continue
            new_opts.append(opt)
        if opts_changed:
            mcq["options"] = new_opts
            repairs.append({"field": "options", "code": "ocr_trailing_noise", "source": "deterministic_cleanup"})

    # 2. Authoritative official answer key ALWAYS wins (blank or mismatching answer).
    qref = mcq.get("question_ref")
    qref_key = str(qref.get("key") or "").strip() if isinstance(qref, Mapping) else ""
    qref_q = qref.get("q") if isinstance(qref, Mapping) else None
    has_qref = bool(qref_key) and str(qref_q or "").strip() != ""
    official_matched = False
    if has_qref and sources_root is not None:
        from vlp.sources import answer_keys

        try:
            check = answer_keys.check_slide(sources_root, mcq)
        except (answer_keys.AnswerKeyError, OSError, ValueError):
            check = None
        if check is not None and check.status == "match":
            official_matched = True
        elif check is not None and check.status == "mismatch" and check.accepted:
            accepted = check.accepted
            old_ans = mcq.get("answer")
            new_ans: int | list[int] = accepted[0] if len(accepted) == 1 else list(accepted)
            mcq["answer"] = new_ans
            official_matched = True
            repairs.append({
                "field": "answer",
                "code": "official_answer_key_sync",
                "source": "official_answer_key",
                "key": qref_key,
                "q": qref_q,
                "before": old_ans,
                "after": new_ans,
            })
            ww = mcq.get("why_wrong")
            if isinstance(ww, dict):
                ans_set = set(accepted)
                for k in list(ww.keys()):
                    try:
                        if int(k) in ans_set:
                            ww.pop(k, None)
                            repairs.append({
                                "field": f"why_wrong.{k}",
                                "code": "stale_why_wrong_for_accepted_option",
                                "source": "official_answer_key",
                            })
                    except (TypeError, ValueError):
                        continue

    # 3. Repair wrong numeric definitions of Indian place-value units in explanations.
    if isinstance(mcq.get("why_right"), str):
        fixed_wr, did_change = _repair_place_value_text(mcq["why_right"])
        if did_change:
            mcq["why_right"] = fixed_wr
            repairs.append({"field": "why_right", "code": "place_value_unit_mismatch", "source": "truth_verifier"})
    ww = mcq.get("why_wrong")
    if isinstance(ww, dict):
        for k, val in list(ww.items()):
            if isinstance(val, str):
                fixed_v, did_change = _repair_place_value_text(val)
                if did_change:
                    ww[k] = fixed_v
                    repairs.append({"field": f"why_wrong.{k}", "code": "place_value_unit_mismatch", "source": "truth_verifier"})

    # 4. Repair contradictory descriptor claims in why_wrong when why_right confirms the descriptor.
    options_raw = mcq.get("options")
    right_txt = str(mcq.get("why_right") or "")
    ans_val = mcq.get("answer")
    ans_set = set(ans_val) if isinstance(ans_val, list) else ({ans_val} if isinstance(ans_val, int) else set())
    if isinstance(options_raw, list) and isinstance(ww, dict) and right_txt:
        for i, option in enumerate(options_raw, 1):
            if i in ans_set:
                continue
            key_str = str(i)
            wrong_txt = str(ww.get(key_str) or "")
            opt_txt = str(option).strip()
            if opt_txt and conflicting_descriptor_reason(opt_txt, right_txt, wrong_txt):
                m_ref = re.search(r"(\S+साठी) वापरलेल[ेा] नाही", wrong_txt)
                ref_phrase = m_ref.group(1) if m_ref else "उताऱ्यात"
                ww[key_str] = (
                    f"उताऱ्यात '{opt_txt}' हे विशेषण {ref_phrase} वापरले आहे, "
                    f"त्यामुळे पर्याय {i} बरोबर उत्तर नाही."
                )
                repairs.append({
                    "field": f"why_wrong.{key_str}",
                    "code": "contradictory_descriptor",
                    "source": "truth_verifier",
                })

    # 5. For unreferenced/original questions only, align answer to uniquely computed truth_verifier result.
    if not has_qref and not official_matched and isinstance(options_raw, list):
        tv = verify_slide_truth_all_subjects(
            {**mcq, "kind": "mcq"}, subject=subject, language=language
        )
        expected = tv.get("expected")
        blocking_codes = {e.get("code") for e in tv.get("errors") or [] if e.get("severity") == "blocking"}
        if expected is not None and blocking_codes & {"mcq_arithmetic_mismatch", "iq_number_series_mismatch"}:
            exp_int = _to_int(str(expected))
            if exp_int is not None:
                matches = [
                    idx
                    for idx, opt in enumerate(options_raw, 1)
                    if _to_int(re.sub(r"[^0-9०-९\-]", "", str(opt))) == exp_int
                ]
                if len(matches) == 1:
                    old_ans = mcq.get("answer")
                    mcq["answer"] = matches[0]
                    repairs.append({
                        "field": "answer",
                        "code": "truth_verifier_answer_sync",
                        "source": "truth_verifier",
                        "before": old_ans,
                        "after": matches[0],
                    })

    return repairs
