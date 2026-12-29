"""Structured passage-evidence drafting for inference and negative questions.

Direct location questions stay on the deterministic local matcher in
``passage_evidence.select_direct_quote``. This module only drafts candidate
evidence line IDs, a short teaching explanation, and an allowlisted visual
type when local matching cannot resolve the question.

Hard safety rules:
- Official answer keys stay authoritative; questions without a recorded valid
  answer are refused.
- Only the question, options, verified answer, and numbered passage sentences
  are sent to a model — never file paths, checksums, PDF coordinates, timings,
  or executable commands.
- External cloud providers (Gemini, Groq) require explicit ``consent=True``.
- Drafts are cached by source revision + question content + provider/model and
  invalidated automatically when the source PDF changes.
- Every AI draft stays ``needs_review=True``; human crop verification and
  teacher text are never bypassed or overwritten.
"""

from __future__ import annotations

import json
import re
import urllib.error
from pathlib import Path
from typing import Any

from vlp.ai import cloud_explainer, ollama_explainer
from vlp.figures import figures
from vlp.lessons.lesson import LessonError
from vlp.sources import passage_evidence
from vlp.sources.pdf_lines import normalize
from vlp.util import atomic_write_json, read_json, sha256_file, sha256_json

CACHE_SCHEMA_VERSION = 1
ALLOWLISTED_VISUAL_TYPES: tuple[str, ...] = (
    "evidence_crop",
    "evidence_with_distractor",
    "contextual_layout",
)
MAX_EVIDENCE_LINES = 2
_SENTENCE_SPLIT = re.compile(r"(?<=[।.?!])\s+")
_ALLOWED_SET = frozenset(ALLOWLISTED_VISUAL_TYPES)


def passage_candidates(passage: str) -> list[dict[str, str]]:
    """Split a normalized passage into stable line IDs (L1, L2, ...) with exact substrings."""
    cleaned = normalize(passage)
    if not cleaned:
        return []
    parts = [p.strip().rstrip("।.?!").strip() for p in _SENTENCE_SPLIT.split(cleaned)]
    out: list[dict[str, str]] = []
    for part in parts:
        if part:
            out.append({"id": f"L{len(out) + 1}", "text": part})
    return out


def _valid_answer_numbers(question: dict[str, Any]) -> list[int]:
    options = question.get("options")
    if not isinstance(options, list) or not options:
        return []
    raw = question.get("answer")
    values = raw if isinstance(raw, list) else [raw]
    out: list[int] = []
    for v in values:
        if isinstance(v, bool):
            continue
        if isinstance(v, int):
            num = v
        elif isinstance(v, str) and v.strip().isdigit():
            num = int(v.strip())
        else:
            continue
        if 1 <= num <= len(options) and num not in out:
            out.append(num)
    return sorted(out)


def build_evidence_prompt(
    question: dict[str, Any],
    candidates: list[dict[str, str]],
    *,
    language: str = "mr",
) -> str:
    """Build a minimal excerpt-only prompt with no paths, checksums, or coordinates."""
    lang = ollama_explainer._language_name(language)
    raw_options = question.get("options")
    options: list[Any] = raw_options if isinstance(raw_options, list) else []
    payload = {
        "question": normalize(str(question.get("q") or "")),
        "options": {str(i): normalize(str(opt)) for i, opt in enumerate(options, start=1)},
        "verified_answer": _valid_answer_numbers(question),
        "candidate_lines": [{"id": c["id"], "text": c["text"]} for c in candidates],
        "allowed_visual_types": list(ALLOWLISTED_VISUAL_TYPES),
    }
    return (
        "You help a school teacher pick the exact supporting lines from a short reading passage.\n"
        f"Write teaching_explanation in {lang} (1 to 3 short sentences for school students).\n"
        "The verified_answer is authoritative; never suggest a different answer.\n"
        "Select 1 to 2 IDs from candidate_lines that best justify why verified_answer is correct "
        "(for negative/incorrect-statement questions, pick the 1 to 2 lines that disprove the wrong statement).\n"
        "Choose visual_type strictly from allowed_visual_types.\n"
        "Return ONE JSON object with keys exactly: line_ids, teaching_explanation, visual_type. "
        "No markdown, no extra keys.\n\n"
        f"input: {json.dumps(payload, ensure_ascii=False)}\n"
    )


def _exact_span_in_passage(passage: str, first: str, last: str) -> str:
    start = passage.find(first)
    if start < 0:
        return ""
    end_start = passage.find(last, start)
    if end_start < 0:
        return ""
    span = passage[start : end_start + len(last)].strip()
    return span if span and passage.count(span) == 1 else ""


def validate_evidence_draft(
    reply: dict[str, Any],
    candidates: list[dict[str, str]],
    passage: str,
) -> dict[str, Any]:
    """Validate structured AI output against candidate line IDs and allowlisted visual types."""
    if not isinstance(reply, dict):
        raise ValueError("Evidence draft must be a JSON object.")
    raw_ids = reply.get("line_ids")
    if not isinstance(raw_ids, list) or not (1 <= len(raw_ids) <= MAX_EVIDENCE_LINES):
        raise ValueError(f"line_ids must be a list of 1 to {MAX_EVIDENCE_LINES} candidate IDs.")
    by_id = {c["id"]: c["text"] for c in candidates}
    order = {c["id"]: idx for idx, c in enumerate(candidates)}
    line_ids: list[str] = []
    for raw_id in raw_ids:
        if not isinstance(raw_id, str):
            raise ValueError("Each line_id must be a string.")
        cid = raw_id.strip()
        if cid not in by_id:
            raise ValueError(f"Unknown line_id '{cid}'.")
        if cid in line_ids:
            raise ValueError(f"Duplicate line_id '{cid}'.")
        line_ids.append(cid)
    line_ids.sort(key=lambda cid: order[cid])

    explanation = ollama_explainer._clean_text(reply.get("teaching_explanation"))
    if not explanation:
        raise ValueError("teaching_explanation must be a non-empty plain text explanation.")

    visual_type = reply.get("visual_type")
    if not isinstance(visual_type, str) or visual_type.strip() not in _ALLOWED_SET:
        raise ValueError(f"visual_type must be one of {ALLOWLISTED_VISUAL_TYPES}.")
    visual_type = visual_type.strip()

    norm_passage = normalize(passage)
    quotes = [by_id[cid] for cid in line_ids]
    evidence_quote = ""
    span_mode = "multi_line"
    if len(line_ids) == 1:
        if norm_passage.count(quotes[0]) == 1:
            evidence_quote = quotes[0]
            span_mode = "single_line"
    elif order[line_ids[1]] == order[line_ids[0]] + 1:
        span = _exact_span_in_passage(norm_passage, quotes[0], quotes[1])
        if span:
            evidence_quote = span
            span_mode = "contiguous_span"
    return {
        "line_ids": line_ids,
        "evidence_quote": evidence_quote,
        "evidence_quotes": quotes,
        "span_mode": span_mode,
        "teaching_explanation": explanation,
        "visual_type": visual_type,
    }


def _verify_source_revision(question: dict[str, Any], sources_root: Path | None) -> tuple[str, str | None]:
    """Return (checksum, error_message). Never accepts a changed PDF on disk."""
    source = question.get("supporting_passage_source")
    if not isinstance(source, dict):
        return "", None
    checksum = str(source.get("checksum") or "")
    file_path = source.get("file_path")
    if sources_root is None or not isinstance(file_path, str) or not file_path:
        return checksum, None
    try:
        relative = Path(file_path).relative_to(sources_root).as_posix()
        resolved = figures.source_path(sources_root, relative)
    except (ValueError, LessonError) as exc:
        return checksum, str(exc)
    if not resolved.is_file() or sha256_file(resolved) != checksum:
        return checksum, "The mapped passage PDF changed. Prepare the source again before drafting evidence."
    return checksum, None


def draft_cache_key(
    question: dict[str, Any],
    *,
    source_checksum: str,
    provider: str,
    model: str,
    language: str,
) -> str:
    source = question.get("supporting_passage_source")
    pdf_page = source.get("pdf_page") if isinstance(source, dict) else None
    last_page = source.get("last_pdf_page") if isinstance(source, dict) else None
    return sha256_json([
        CACHE_SCHEMA_VERSION,
        source_checksum,
        pdf_page,
        last_page,
        normalize(str(question.get("q") or "")),
        [normalize(str(opt)) for opt in (question.get("options") or [])],
        _valid_answer_numbers(question),
        provider,
        model,
        language,
        normalize(str(question.get("supporting_passage") or "")),
    ])


def _resolve_model(provider: str, model: str | None) -> str:
    if provider in cloud_explainer.CLOUD_PROVIDERS:
        spec = cloud_explainer.CLOUD_PROVIDERS[provider]
        chosen = str(model or spec["default_model"]).strip()
        return chosen if chosen in spec["models"] else str(spec["default_model"])
    return str(model or "").strip()


def _invoke_provider(
    provider: str,
    model: str,
    prompt: str,
    *,
    timeout: float,
) -> tuple[str | None, str | None]:
    if provider == "ollama":
        url = ollama_explainer.resolve_base_url()
        if not ollama_explainer._local_origin_ok(url):
            return None, "Only a local Ollama address on this computer (127.0.0.1 or localhost) is allowed."
        if not model:
            return None, "Choose an installed Ollama model first."
        raw, err = ollama_explainer._generate(url, model, prompt, timeout)
        if err:
            return None, err
        return str(raw), None

    if provider not in cloud_explainer.CLOUD_PROVIDERS:
        return None, f"Unknown AI provider '{provider}'."
    spec = cloud_explainer.CLOUD_PROVIDERS[provider]
    key = cloud_explainer._api_key(provider)
    if not key:
        return None, f"{spec['env_var']} is not set. {spec['signup_hint']}"
    try:
        raw_text = (
            cloud_explainer._call_gemini(prompt, model=model, api_key=key, timeout=timeout)
            if provider == "gemini"
            else cloud_explainer._call_groq(prompt, model=model, api_key=key, timeout=timeout)
        )
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            return None, f"{spec['label']} free-tier rate limit reached (HTTP 429). Wait a minute or use local Ollama."
        if exc.code in (401, 403):
            return None, f"{spec['label']} rejected the API key (HTTP {exc.code}). Check {spec['env_var']} in .env."
        return None, f"{spec['label']} returned HTTP {exc.code}. Falling back to review."
    except Exception as exc:
        return None, f"{spec['label']} request failed: {exc}."
    return raw_text, None


def _review_item(reason: str, *, provider: str, model: str = "", fallback_from: str | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {
        "ok": False,
        "status": "needs_review",
        "provider": provider,
        "model": model,
        "cached": False,
        "needs_review": True,
        "reason": reason,
    }
    if fallback_from:
        result["fallback_from"] = fallback_from
    return result


def draft_question_evidence(
    question: dict[str, Any],
    *,
    provider: str,
    model: str | None = None,
    language: str = "mr",
    consent: bool = False,
    cache_dir: Path | None = None,
    sources_root: Path | None = None,
    fallback_ollama_model: str | None = None,
    timeout: float = cloud_explainer.CLOUD_TIMEOUT_S,
) -> dict[str, Any]:
    """Resolve evidence locally first, then via cache or guarded provider drafting."""
    pid = provider.strip().lower()
    chosen_model = _resolve_model(pid, model)
    passage = normalize(str(question.get("supporting_passage") or ""))
    if not passage:
        return _review_item("No supporting passage is mapped for this question.", provider=pid, model=chosen_model)
    if not _valid_answer_numbers(question):
        return _review_item("Record and verify the official answer before drafting evidence.", provider=pid, model=chosen_model)

    checksum, source_error = _verify_source_revision(question, sources_root)
    if source_error:
        return _review_item(source_error, provider=pid, model=chosen_model)

    existing_quote = normalize(str(question.get("evidence_quote") or ""))
    if existing_quote:
        return {
            "ok": True,
            "status": "teacher_supplied",
            "provider": "teacher",
            "model": "",
            "cached": False,
            "needs_review": False,
            "evidence_quote": existing_quote,
        }

    # Prefer deterministic local match for direct location questions.
    try:
        local_quote = passage_evidence.select_direct_quote(question)
    except LessonError:
        local_quote = ""
    if local_quote:
        return {
            "ok": True,
            "status": "local_match",
            "provider": "local_rule",
            "model": "",
            "cached": False,
            "needs_review": False,
            "evidence_quote": local_quote,
        }

    candidates = passage_candidates(passage)
    if not candidates:
        return _review_item("The mapped passage has no readable candidate lines.", provider=pid, model=chosen_model)

    cache_key = draft_cache_key(
        question, source_checksum=checksum, provider=pid, model=chosen_model, language=language
    )
    cache_path = cache_dir / f"{cache_key}.json" if cache_dir is not None else None
    if cache_path is not None and cache_path.is_file():
        try:
            saved = read_json(cache_path)
            if isinstance(saved, dict):
                validated = validate_evidence_draft(saved, candidates, passage)
                return {
                    "ok": True,
                    "status": "cached",
                    "provider": str(saved.get("provider") or pid),
                    "model": str(saved.get("model") or chosen_model),
                    "cached": True,
                    "needs_review": True,
                    "source_checksum": checksum,
                    "cache_key": cache_key,
                    **validated,
                }
        except (OSError, ValueError):
            pass  # Corrupt or stale cache entry; ignore and re-draft cleanly.

    attempts: list[tuple[str, str, str | None]] = []
    if pid in cloud_explainer.CLOUD_PROVIDERS and not consent:
        if not fallback_ollama_model:
            return _review_item(
                "Explicit user consent is required before sending passage excerpts to a cloud AI provider.",
                provider=pid,
                model=chosen_model,
            )
        attempts.append(("ollama", fallback_ollama_model.strip(), pid))
    else:
        attempts.append((pid, chosen_model, None))
        if pid in cloud_explainer.CLOUD_PROVIDERS and fallback_ollama_model:
            attempts.append(("ollama", fallback_ollama_model.strip(), pid))

    prompt = build_evidence_prompt(question, candidates, language=language)
    last_error = "No provider succeeded."
    last_provider = pid
    last_model = chosen_model
    last_fallback: str | None = None
    for attempt_pid, attempt_model, fallback_from in attempts:
        last_provider, last_model, last_fallback = attempt_pid, attempt_model, fallback_from
        raw, err = _invoke_provider(attempt_pid, attempt_model, prompt, timeout=timeout)
        if err or raw is None:
            last_error = err or "Empty provider response."
            continue
        parsed = ollama_explainer.parse_model_json(raw)
        if parsed is None:
            last_error = f"{attempt_pid} did not return valid JSON for evidence selection."
            continue
        try:
            validated = validate_evidence_draft(parsed, candidates, passage)
        except ValueError as exc:
            last_error = f"{attempt_pid} returned an invalid evidence draft: {exc}"
            continue
        record = {
            **validated,
            "provider": attempt_pid,
            "model": attempt_model,
            "source_checksum": checksum,
            "cache_key": cache_key,
        }
        if fallback_from:
            record["fallback_from"] = fallback_from
        if cache_path is not None and not fallback_from:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_json(cache_path, record)
        return {
            "ok": True,
            "status": "drafted",
            "cached": False,
            "needs_review": True,
            **record,
        }

    return _review_item(last_error, provider=last_provider, model=last_model, fallback_from=last_fallback)
