"""Lesson-writing providers."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from vlp.config import DEFAULT_THEME
from vlp.util import atomic_write_json, retry

LESSON_SPEC = """Return ONE JSON object for a narrated lesson video, with keys:
id, slug, title, language, theme, header{primary,secondary,footer}, labels{answer,option,kinds{...}},
slides[...], youtube{title,intro,tags,hashtags}, thumb{primary,secondary,badge}, meta{research,generated_by}.
Slide kinds: hook{title,subtitle,badge}, steps{heading,rows[{pair:[a,b],note,color}|{t,color}],tip},
flow{heading,steps[{t,color}]}, mcq|practice{tag,q,q2,options[],answer(1-based),why,question_ref?,
research_refs?}, recap{heading,points[],next}, text{heading,body[]}. Every slide has "say": a list of
phrases. Prefix a phrase with "@cue " to reveal an element (hook: title,badge; steps/flow: r1..; mcq:
q,o1..,ans,why; recap: p1..,next). "en: text" switches to the English voice. "~1.5" is a pause and
"~5t" a thinking timer (required before @ans). Write numbers as words in spoken text.
Only use answers from the supplied official answer key when a question comes from a past paper
(set question_ref {key, q}); otherwise the question is original. Never invent facts: if research
findings are used, list their ids (W1, L2...) in research_refs."""


class ScriptProvider:
    name = "base"

    def write(self, brief: dict[str, Any], out: Path) -> Path:
        raise NotImplementedError


class ManualProvider(ScriptProvider):
    """Writes a scaffold if the lesson doesn't exist yet; a human or agent fills it in."""

    name = "manual"

    def write(self, brief: dict[str, Any], out: Path) -> Path:
        from vlp.util import atomic_write_text

        atomic_write_text(out.with_suffix(".brief.md"), "# Brief\n\n" + LESSON_SPEC + "\n\n```json\n"
                          + _brief_text(brief) + "\n```\n")
        if out.exists():
            return out
        ep = brief["episode"]
        scaffold = {
            "id": ep["id"], "slug": ep.get("slug", ep["id"]), "title": ep.get("topic", ""),
            "language": brief["language"], "theme": brief.get("theme", DEFAULT_THEME),
            "header": brief.get("header", {}), "labels": brief.get("labels", {}),
            "meta": {"generated_by": "manual", "research": brief.get("research_file"), "status": "draft"},
            "slides": [
                {"kind": "hook", "chapter": "Introduction", "title": ep.get("topic", ""), "subtitle": "",
                 "badge": "", "say": ["@title TODO: greeting and topic"]},
                {"kind": "steps", "chapter": "Concept", "heading": "TODO", "rows": [{"t": "TODO", "color": "blue"}],
                 "say": ["@r1 TODO"]},
                {"kind": "practice", "chapter": "Practice", "tag": "Practice", "q": "TODO", "options": ["a", "b", "c", "d"],
                 "answer": 1, "why": "TODO", "say": ["@q TODO", "@o1 one", "@o2 two", "@o3 three", "@o4 four", "~5t",
                                                    "@ans TODO", "@why TODO"]},
                {"kind": "recap", "chapter": "Recap", "heading": "TODO", "points": ["TODO"], "say": ["@p1 TODO"]},
            ],
            "youtube": {"title": ep.get("topic", "TODO"), "intro": "TODO", "tags": [], "hashtags": []},
            "thumb": {"primary": ep.get("topic", ""), "secondary": "", "badge": ""},
        }
        atomic_write_json(out, scaffold)
        return out


def _brief_text(brief: dict[str, Any]) -> str:
    return json.dumps({k: v for k, v in brief.items() if k != "research_text"}, ensure_ascii=False, indent=1) + (
        "\n\nResearch notes (cite ids; web items are unverified):\n" + brief.get("research_text", ""))


class OpenAIProvider(ScriptProvider):
    name = "openai"

    def __init__(self, cfg: dict[str, Any]):
        self.cfg = cfg

    def write(self, brief: dict[str, Any], out: Path) -> Path:
        from openai import OpenAI  # optional extra: pip install -e .[openai]

        key = os.environ.get("OPENAI_API_KEY")
        if not key:
            raise RuntimeError("OPENAI_API_KEY is not set (.env)")
        client = OpenAI(api_key=key, timeout=float(self.cfg.get("timeout_s", 120)), max_retries=2)

        def call() -> str:
            resp = client.chat.completions.create(
                model=self.cfg.get("openai_model", "gpt-5-mini"),
                response_format={"type": "json_object"},
                messages=[{"role": "system", "content": LESSON_SPEC}, {"role": "user", "content": _brief_text(brief)}])
            choice = resp.choices[0]
            if getattr(choice.message, "refusal", None):
                raise RuntimeError(f"model refused: {choice.message.refusal}")
            if choice.finish_reason == "length":
                raise RuntimeError("model output was cut off (finish_reason=length)")
            return choice.message.content or ""
        return _save(retry(call, attempts=int(self.cfg.get("max_attempts", 3)), what="openai lesson"), out, "openai")


class GeminiProvider(ScriptProvider):
    name = "gemini"

    def __init__(self, cfg: dict[str, Any]):
        self.cfg = cfg

    def write(self, brief: dict[str, Any], out: Path) -> Path:
        from google import genai  # optional extra: pip install -e .[gemini]

        key = os.environ.get("GEMINI_API_KEY")
        if not key:
            raise RuntimeError("GEMINI_API_KEY is not set (.env)")
        client = genai.Client(api_key=key)

        def call() -> str:
            resp = client.models.generate_content(
                model=self.cfg.get("gemini_model", "gemini-2.5-flash"),
                contents=LESSON_SPEC + "\n\n" + _brief_text(brief),
                config={"response_mime_type": "application/json"})
            return resp.text or ""
        return _save(retry(call, attempts=int(self.cfg.get("max_attempts", 3)), what="gemini lesson"), out, "gemini")


def _save(raw: str, out: Path, by: str) -> Path:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{by} returned invalid JSON: {exc}") from exc
    data.setdefault("meta", {})["generated_by"] = by
    if out.exists():
        out.rename(out.with_suffix(".previous.json"))
    atomic_write_json(out, data)
    return out


def get_provider(name: str, cfg: dict[str, Any]) -> ScriptProvider:
    if name == "manual":
        return ManualProvider()
    if name == "openai":
        return OpenAIProvider(cfg)
    if name == "gemini":
        return GeminiProvider(cfg)
    raise ValueError(f"unknown script provider '{name}' (manual, openai, gemini)")
