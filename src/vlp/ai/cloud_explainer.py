"""Optional free-tier cloud AI explanation drafters (Gemini, Groq & OpenRouter).

Strictly opt-in under VLP's local-first V2-D3 policy:
- Local Ollama remains the default.
- API keys are read only from environment variables (GEMINI_API_KEY / GROQ_API_KEY /
  OPENROUTER_API_KEY), never hardcoded, logged, printed, or returned to the browser.
- OpenRouter is restricted strictly to free-tier models (``openrouter/free`` or ``:free``
  suffix) so paid models are never silently invoked.
- Callers must enforce explicit user consent before sending any prompt externally.
- Reuses ollama_explainer's prompt builder, JSON parser, and missing-field applier so
  teacher-written text is never overwritten and every draft stays NEEDS_REVIEW.
"""

from __future__ import annotations

import copy
import json
import os
import time
import urllib.error
import urllib.request
from typing import Any

from vlp.ai import ollama_explainer

CLOUD_TIMEOUT_S = 60.0
CLOUD_MAX_RETRIES = 1
_READ_LIMIT = 4 * 1024 * 1024

CLOUD_PROVIDERS: dict[str, dict[str, Any]] = {
    "gemini": {
        "label": "Google Gemini (Free Tier)",
        "env_var": "GEMINI_API_KEY",
        "default_model": "gemini-flash-lite-latest",
        "models": ("gemini-flash-lite-latest", "gemini-flash-latest", "gemini-2.5-pro"),
        "signup_hint": "Get a free key at Google AI Studio (aistudio.google.com/apikey) and set GEMINI_API_KEY in .env.",
    },
    "groq": {
        "label": "Groq (Free Tier)",
        "env_var": "GROQ_API_KEY",
        "default_model": "openai/gpt-oss-20b",
        "models": ("openai/gpt-oss-20b", "openai/gpt-oss-120b", "qwen/qwen3.8-27b"),
        "signup_hint": "Get a free key at Groq Console (console.groq.com/keys) and set GROQ_API_KEY in .env.",
    },
    "openrouter": {
        "label": "OpenRouter (Free Tier)",
        "env_var": "OPENROUTER_API_KEY",
        "default_model": "openrouter/free",
        "models": ("openrouter/free",),
        "free_only": True,
        "signup_hint": "Get a free key at OpenRouter (openrouter.ai/keys) and set OPENROUTER_API_KEY in .env.",
    },
}


def is_free_openrouter_model(model: str) -> bool:
    """Return True only for OpenRouter's free router or explicit ``:free`` model slugs."""
    slug = (model or "").strip().lower()
    return slug == "openrouter/free" or slug.endswith(":free")


def _api_key(provider: str) -> str:
    spec = CLOUD_PROVIDERS.get(provider)
    if not spec:
        return ""
    return os.environ.get(str(spec["env_var"]), "").strip()


def cloud_ai_status() -> dict[str, Any]:
    """Return non-secret configuration status for optional free-tier cloud providers."""
    providers: dict[str, dict[str, Any]] = {}
    for pid, spec in CLOUD_PROVIDERS.items():
        configured = bool(_api_key(pid))
        providers[pid] = {
            "id": pid,
            "label": spec["label"],
            "env_var": spec["env_var"],
            "configured": configured,
            "default_model": spec["default_model"],
            "models": list(spec["models"]),
            "signup_hint": spec["signup_hint"],
        }
    return {
        "providers": providers,
        "local_default": "ollama",
    }


def _post_json(url: str, body: dict[str, Any], headers: dict[str, str], timeout: float) -> Any:
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json", "User-Agent": "VLP-Studio/1.0", **headers},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read(_READ_LIMIT + 1)
    if len(raw) > _READ_LIMIT:
        raise ValueError("Cloud provider response exceeded size limit.")
    return json.loads(raw.decode("utf-8"))


def _call_gemini(prompt: str, *, model: str, api_key: str, timeout: float) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.3, "responseMimeType": "application/json"},
    }
    data = _post_json(url, body, {"x-goog-api-key": api_key}, timeout)
    candidates = data.get("candidates") if isinstance(data, dict) else None
    if not isinstance(candidates, list) or not candidates:
        raise ValueError("Gemini returned no candidates.")
    parts = ((candidates[0].get("content") or {}).get("parts")) or []
    return "".join(str(p.get("text") or "") for p in parts if isinstance(p, dict))


def _call_groq(prompt: str, *, model: str, api_key: str, timeout: float) -> str:
    url = "https://api.groq.com/openai/v1/chat/completions"
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.3,
        "response_format": {"type": "json_object"},
    }
    data = _post_json(url, body, {"Authorization": f"Bearer {api_key}"}, timeout)
    choices = data.get("choices") if isinstance(data, dict) else None
    if not isinstance(choices, list) or not choices:
        raise ValueError("Groq returned no choices.")
    msg = choices[0].get("message") or {}
    return str(msg.get("content") or "")


def _call_openrouter(prompt: str, *, model: str, api_key: str, timeout: float) -> str:
    if not is_free_openrouter_model(model):
        raise ValueError(
            f"Refusing non-free OpenRouter model '{model}'. Only 'openrouter/free' or ':free' slugs are allowed."
        )
    url = "https://openrouter.ai/api/v1/chat/completions"
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.3,
        "response_format": {"type": "json_object"},
        "provider": {"require_parameters": True},
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "X-Title": "VLP-Studio",
    }
    data = _post_json(url, body, headers, timeout)
    choices = data.get("choices") if isinstance(data, dict) else None
    if not isinstance(choices, list) or not choices:
        raise ValueError("OpenRouter returned no choices.")
    msg = choices[0].get("message") or {}
    return str(msg.get("content") or "")


def _call_cloud_provider(pid: str, prompt: str, *, model: str, api_key: str, timeout: float) -> str:
    if pid == "gemini":
        return _call_gemini(prompt, model=model, api_key=api_key, timeout=timeout)
    if pid == "groq":
        return _call_groq(prompt, model=model, api_key=api_key, timeout=timeout)
    if pid == "openrouter":
        return _call_openrouter(prompt, model=model, api_key=api_key, timeout=timeout)
    raise ValueError(f"Unsupported cloud provider '{pid}'.")


def _call_with_bounded_retry(
    pid: str,
    prompt: str,
    *,
    model: str,
    api_key: str,
    timeout: float,
    max_retries: int = CLOUD_MAX_RETRIES,
) -> str:
    attempt = 0
    while True:
        try:
            return _call_cloud_provider(pid, prompt, model=model, api_key=api_key, timeout=timeout)
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 502, 503, 504) and attempt < max_retries:
                attempt += 1
                time.sleep(0.5 * attempt)
                continue
            raise


def call_cloud_json(
    prompt: str,
    *,
    provider: str,
    model: str | None = None,
    timeout: float = CLOUD_TIMEOUT_S,
) -> dict[str, Any]:
    """Low-level shared JSON call across Gemini, Groq, and free-tier OpenRouter."""
    pid = provider.strip().lower()
    if pid not in CLOUD_PROVIDERS:
        valid = ", ".join(sorted(CLOUD_PROVIDERS))
        return {
            "ok": False,
            "provider": pid,
            "model": "",
            "data": None,
            "error": f"Unknown cloud AI provider '{provider}'. Supported: {valid}.",
        }
    spec = CLOUD_PROVIDERS[pid]
    key = _api_key(pid)
    if not key:
        return {
            "ok": False,
            "provider": pid,
            "model": str(model or spec["default_model"]),
            "data": None,
            "error": f"{spec['env_var']} is not set. {spec['signup_hint']}",
        }
    chosen_model = str(model or spec["default_model"]).strip()
    if pid == "openrouter":
        if not is_free_openrouter_model(chosen_model):
            return {
                "ok": False,
                "provider": pid,
                "model": chosen_model,
                "data": None,
                "error": f"OpenRouter model '{chosen_model}' is not free-tier. Use 'openrouter/free' or a ':free' model slug.",
            }
    elif chosen_model not in spec["models"]:
        chosen_model = str(spec["default_model"])
    try:
        raw_text = _call_with_bounded_retry(pid, prompt, model=chosen_model, api_key=key, timeout=timeout)
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            msg = f"{spec['label']} free-tier rate limit reached (HTTP 429). Wait a minute and try again."
        elif exc.code == 402:
            msg = f"{spec['label']} requires credits (HTTP 402). Paid models are disabled in free-tier mode."
        elif exc.code in (401, 403):
            msg = f"{spec['label']} rejected the API key (HTTP {exc.code}). Check {spec['env_var']} in .env."
        else:
            msg = f"{spec['label']} returned HTTP {exc.code}. Nothing was changed."
        return {"ok": False, "provider": pid, "model": chosen_model, "data": None, "error": msg}
    except Exception as exc:
        return {
            "ok": False,
            "provider": pid,
            "model": chosen_model,
            "data": None,
            "error": f"{spec['label']} request failed: {exc}. Nothing was changed.",
        }
    parsed = ollama_explainer.parse_model_json(raw_text)
    if parsed is None:
        return {
            "ok": False,
            "provider": pid,
            "model": chosen_model,
            "data": None,
            "error": f"{spec['label']} did not return valid JSON. Nothing was changed.",
        }
    return {"ok": True, "provider": pid, "model": chosen_model, "data": parsed, "error": ""}


def draft_missing_explanations_cloud(
    lesson_data: dict[str, Any],
    *,
    provider: str,
    model: str | None = None,
    language: str = "mr",
    timeout: float = CLOUD_TIMEOUT_S,
) -> dict[str, Any]:
    """Draft ONLY empty/MISSING explanations using an opted-in free-tier cloud provider."""
    pid = provider.strip().lower()
    if pid not in CLOUD_PROVIDERS:
        valid = ", ".join(sorted(CLOUD_PROVIDERS))
        return {
            "ok": False,
            "provider": pid,
            "model": "",
            "lesson": lesson_data,
            "filled_fields": [],
            "skipped_fields": [],
            "warnings": [f"Unknown cloud AI provider '{provider}'. Supported: {valid}."],
        }
    spec = CLOUD_PROVIDERS[pid]
    key = _api_key(pid)
    if not key:
        return {
            "ok": False,
            "provider": pid,
            "model": str(model or spec["default_model"]),
            "lesson": lesson_data,
            "filled_fields": [],
            "skipped_fields": [],
            "warnings": [f"{spec['env_var']} is not set. {spec['signup_hint']}"],
        }
    chosen_model = str(model or spec["default_model"]).strip()
    if pid == "openrouter":
        if not is_free_openrouter_model(chosen_model):
            return {
                "ok": False,
                "provider": pid,
                "model": chosen_model,
                "lesson": lesson_data,
                "filled_fields": [],
                "skipped_fields": [],
                "warnings": [
                    f"OpenRouter model '{chosen_model}' is not free-tier. Use 'openrouter/free' or a ':free' model slug."
                ],
            }
    elif chosen_model not in spec["models"]:
        chosen_model = str(spec["default_model"])

    updated = copy.deepcopy(lesson_data)
    tpl = ollama_explainer._template_of(updated)
    slots = ollama_explainer.find_missing_explanations(tpl)
    if not slots:
        return {
            "ok": True,
            "provider": pid,
            "model": chosen_model,
            "lesson": updated,
            "filled_fields": [],
            "skipped_fields": [],
            "warnings": [],
        }

    prompt = ollama_explainer.build_prompt(tpl, slots, language=language)
    call_res = call_cloud_json(prompt, provider=pid, model=chosen_model, timeout=timeout)
    if not call_res["ok"]:
        return {
            "ok": False,
            "provider": pid,
            "model": chosen_model,
            "lesson": lesson_data,
            "filled_fields": [],
            "skipped_fields": [str(s["field"]) for s in slots] if "JSON" in str(call_res["error"]) else [],
            "warnings": [str(call_res["error"])],
        }
    reply = call_res["data"]
    assert isinstance(reply, dict)

    filled: list[str] = []
    skipped: list[str] = []
    for slot in slots:
        field = str(slot["field"])
        raw_val = ollama_explainer._lookup_reply(reply, slot)
        val: Any = ollama_explainer._clean_list(raw_val) if slot.get("is_list") else ollama_explainer._clean_text(raw_val)
        if val is not None and ollama_explainer._set_slot(tpl, slot, val):
            filled.append(field)
        else:
            skipped.append(field)

    return {
        "ok": True,
        "provider": pid,
        "model": chosen_model,
        "lesson": updated,
        "filled_fields": filled,
        "skipped_fields": skipped,
        "warnings": [],
    }
