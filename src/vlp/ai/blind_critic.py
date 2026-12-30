"""Layer 2 optional blind-solve LLM Critic for conceptual & factual review (never mandatory).

Designs a fresh critic call that NEVER sees the generator's marked ``answer``, ``method``,
``why_right``, or ``why_wrong``. For MCQ slides it solves independently from the stem,
options, syllabus objective, and optional source snippet. For concept slides it audits
claims for conceptual inversions (e.g. 'left to right' instead of 'right to left').

Local-first and safe:
- ``authoring_mode='deterministic'`` makes zero network/LLM calls.
- Cloud calls require explicit ``external_consent=True``.
- Never overwrites teacher-written fields or marks anything approved/verified.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from vlp.ai import ai_enhancer, cloud_explainer, ollama_explainer

CRITIC_PROMPT_VERSION = "blind-critic-v1"


def _slide_digest(slide: Mapping[str, Any], objective: str, source_snippet: str) -> str:
    payload = {
        "prompt_version": CRITIC_PROMPT_VERSION,
        "id": slide.get("id"),
        "kind": slide.get("kind"),
        "heading": slide.get("heading") or slide.get("title") or "",
        "q": slide.get("q") or "",
        "options": slide.get("options") or [],
        "points": slide.get("points") or slide.get("body") or [],
        "explanation": slide.get("explanation") or "",
        "objective": objective,
        "source_snippet": source_snippet[:1200],
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def build_blind_critic_prompt(
    slide: Mapping[str, Any],
    *,
    subject: str = "",
    language: str = "mr",
    objective: str = "",
    source_snippet: str = "",
) -> str:
    """Build a blind-solve prompt that omits generator answer/method/rationale fields."""
    kind = str(slide.get("kind") or "text")
    ctx_lines = [
        f"Subject: {subject or 'general'}",
        f"Language: {language}",
    ]
    if objective:
        ctx_lines.append(f"Syllabus objective: {objective}")
    if source_snippet.strip():
        ctx_lines.append(f"Reference snippet (ground truth):\n{source_snippet.strip()[:1200]}")

    if kind == "mcq":
        opts = slide.get("options") or []
        opt_lines = [f"{i}. {opt}" for i, opt in enumerate(opts, 1)]
        return (
            "You are an independent exam fact-checker. Solve this MCQ from scratch.\n"
            "Do NOT assume any option is correct; if NONE of the options is correct, set predicted_answer to 0.\n"
            + "\n".join(ctx_lines)
            + f"\nQuestion: {slide.get('q') or ''}\nOptions:\n"
            + "\n".join(opt_lines)
            + '\nReturn ONLY JSON: {"predicted_answer": <int 0..N>, "confidence": "high|medium|low", '
            '"reasoning": "<short explanation>", "expected_answer_text": "<correct answer text>"}'
        )

    points = [str(p) for p in (slide.get("points") or slide.get("body") or []) if str(p).strip()]
    return (
        "You are an independent textbook reviewer. Check this slide for factual errors, "
        "conceptual inversions (e.g. reversed directions/rules), or misleading wording.\n"
        + "\n".join(ctx_lines)
        + f"\nHeading: {slide.get('heading') or slide.get('title') or ''}\n"
        + "Points:\n"
        + "\n".join(f"- {p}" for p in points)
        + f"\nExplanation: {slide.get('explanation') or ''}\n"
        'Return ONLY JSON: {"ok": <true|false>, "issues": [{"claim": "...", "problem": "...", "suggestion": "..."}]}'
    )


def _extract_json(raw_text: str) -> dict[str, Any] | None:
    text = (raw_text or "").strip()
    if text.startswith("```"):
        text = text.strip("`").strip()
        if text.lower().startswith("json"):
            text = text[4:].strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        parsed = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def validate_critic_verdict(raw_response: str, slide: Mapping[str, Any]) -> dict[str, Any]:
    """Compare a blind critic JSON response against the slide without mutating the slide."""
    parsed = _extract_json(raw_response)
    if parsed is None:
        return {
            "ok": False,
            "status": "parse_error",
            "needs_review": True,
            "reason": "Critic response was not valid JSON.",
            "issues": [],
        }

    kind = str(slide.get("kind") or "text")
    if kind == "mcq":
        pred = parsed.get("predicted_answer")
        if isinstance(pred, bool) or not isinstance(pred, int):
            return {
                "ok": False,
                "status": "parse_error",
                "needs_review": True,
                "reason": "Critic MCQ response missing integer predicted_answer.",
                "issues": [],
            }
        actual = slide.get("answer")
        disagree = pred == 0 or (isinstance(actual, int) and not isinstance(actual, bool) and pred != actual)
        return {
            "ok": True,
            "status": "disagree" if disagree else "agree",
            "needs_review": bool(disagree),
            "predicted_answer": pred,
            "recorded_answer": actual,
            "confidence": str(parsed.get("confidence") or "low"),
            "reasoning": str(parsed.get("reasoning") or "").strip(),
            "expected_answer_text": str(parsed.get("expected_answer_text") or "").strip(),
            "issues": (
                [{
                    "claim": f"Option ({actual})",
                    "problem": (
                        "Critic believes none of the options is correct."
                        if pred == 0
                        else f"Critic solved option ({pred}) instead of recorded option ({actual})."
                    ),
                    "suggestion": str(parsed.get("expected_answer_text") or "").strip(),
                }]
                if disagree
                else []
            ),
        }

    raw_issues = parsed.get("issues")
    issues: list[dict[str, str]] = []
    if isinstance(raw_issues, list):
        for item in raw_issues:
            if isinstance(item, Mapping):
                problem = str(item.get("problem") or "").strip()
                if problem:
                    issues.append({
                        "claim": str(item.get("claim") or "").strip(),
                        "problem": problem,
                        "suggestion": str(item.get("suggestion") or "").strip(),
                    })
    ok_flag = bool(parsed.get("ok", not issues)) and not issues
    return {
        "ok": True,
        "status": "agree" if ok_flag else "issue_found",
        "needs_review": not ok_flag,
        "issues": issues,
    }


def _default_provider_call(prompt: str, *, provider: str, model: str) -> str:
    if provider == "ollama":
        import urllib.request

        payload = json.dumps({"model": model, "prompt": prompt, "stream": False}).encode("utf-8")
        req = urllib.request.Request(
            "http://127.0.0.1:11434/api/generate",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return str(data.get("response") or "")
    if provider in cloud_explainer.CLOUD_PROVIDERS:
        res = cloud_explainer.call_cloud_provider(provider, model, prompt)  # type: ignore[attr-defined]
        return str(res)
    raise RuntimeError(f"Unsupported critic provider: {provider}")


def run_blind_critic(
    slide: Mapping[str, Any],
    *,
    subject: str = "",
    language: str = "mr",
    objective: str = "",
    source_snippet: str = "",
    authoring_mode: str = "deterministic",
    provider: str = "",
    model: str | None = None,
    external_consent: bool = False,
    cache_dir: Path | None = None,
    use_cache: bool = True,
    caller: Callable[[str], str] | None = None,
) -> dict[str, Any]:
    """Run an optional blind-solve critic pass with consent, caching, and safe fallback."""
    mode = ai_enhancer.resolve_authoring_mode(authoring_mode, provider=provider)
    if mode == "deterministic" and caller is None:
        return {
            "ok": True,
            "status": "skipped",
            "needs_review": False,
            "reason": "deterministic_mode",
            "issues": [],
        }

    if mode == "cloud_hybrid" and caller is None and not external_consent:
        return {
            "ok": False,
            "status": "consent_required",
            "needs_review": True,
            "reason": "External cloud critic requires explicit external_consent=True.",
            "issues": [],
        }

    cdir = ai_enhancer._default_cache_dir(cache_dir)
    cache_key = "critic-" + _slide_digest(slide, objective, source_snippet)
    if use_cache:
        cached = ai_enhancer._read_cache(cdir, cache_key)
        if cached is not None:
            return {**cached, "cache_hit": True}

    prompt = build_blind_critic_prompt(
        slide,
        subject=subject,
        language=language,
        objective=objective,
        source_snippet=source_snippet,
    )

    try:
        if caller is not None:
            raw_text = caller(prompt)
            used_provider = "injected"
        else:
            prov, resolved_model, err = ai_enhancer._resolve_provider_and_model(mode, provider, model)
            if err or not prov:
                return {
                    "ok": False,
                    "status": "provider_unavailable",
                    "needs_review": True,
                    "reason": err or "No critic provider configured.",
                    "issues": [],
                }
            if prov == "ollama" and not ollama_explainer.check_ollama_status().get("available"):
                return {
                    "ok": False,
                    "status": "provider_unavailable",
                    "needs_review": True,
                    "reason": "Local Ollama is not running.",
                    "issues": [],
                }
            raw_text = _default_provider_call(prompt, provider=prov, model=resolved_model)
            used_provider = prov
    except Exception as exc:
        return {
            "ok": False,
            "status": "error",
            "needs_review": True,
            "reason": str(exc),
            "issues": [],
        }

    verdict = validate_critic_verdict(raw_text, slide)
    verdict["provider"] = used_provider
    verdict["cache_hit"] = False
    if use_cache and verdict.get("ok"):
        ai_enhancer._write_cache(cdir, cache_key, verdict)
    return verdict
