"""Shared reading material for authoring, composition and QA. Never derive an answer here."""
from __future__ import annotations

import re
import textwrap
from typing import Any

_POEM_HINT_RE = re.compile(
    r"(पुढील\s+कविता|खालील\s+कविता|कविता\s+वाचून|कवितेवर\s+आधारित|कवितेतील|कवितेत\s+आल"
    r"|read\s+the\s+following\s+poem|based\s+on\s+the\s+poem)",
    re.I,
)


def looks_like_poem(text: str) -> bool:
    """Detect when a reading text explicitly declares itself as a poem."""
    return bool(text and _POEM_HINT_RE.search(text))


def material(record: dict[str, Any]) -> tuple[str, str]:
    for key in ("supporting_passage", "passage", "poem", "dialogue", "advertisement", "source_passage", "source_material"):
        value = record.get(key)
        lines = value if isinstance(value, list) else [value]
        text = "\n".join(x.strip() for x in lines if isinstance(x, str) and x.strip() and x.strip().upper() != "MISSING")
        if text:
            kind = "passage" if key == "supporting_passage" else key
            if kind in {"passage", "source_passage"} and looks_like_poem(text):
                kind = "poem"
            return kind, text
    return "", ""


def reading_lines(kind: str, source: str) -> list[str]:
    """Rejoin soft PDF wraps for prose only. Preserve verse and dialogue line order."""
    if kind in {"passage", "source_passage"}:
        units = re.split(r"(?<=[.!?।])\s+", " ".join(source.split()))
    else:
        units = source.splitlines()
    return [part for unit in units if unit.strip()
            for part in textwrap.wrap(unit.strip(), width=128, break_long_words=False, break_on_hyphens=False)]


def negative(stem: str) -> bool:
    return bool(re.search(r"अयोग्य|चुकीच|नाही|नसले|निवडू नका|\b(?:not|except|incorrect|wrong|false)\b", stem, re.I))


def unexplained_negative(stem: str, reason: str) -> bool:
    """A review trigger, not a semantic proof of correctness."""
    return negative(stem) and not re.search(
        r"नाही|नव्ह|नस|अयोग्य|चुकी|आधी|उलट|विरुद्ध|incorrect|wrong|false|before|except|\bnot\b",
        reason, re.I,
    )


def retain_reading(teacher: dict[str, Any], prepared: list[Any]) -> None:
    """Restore omitted context only for one unambiguous matching question, never by position."""
    matches = [q for q in prepared if isinstance(q, dict) and q.get("q") and q["q"] == teacher.get("q")
               and q.get("options") == teacher.get("options")
               and all(not q.get(k) or not teacher.get(k) or q[k] == teacher[k] for k in ("question_ref", "paper_ref"))]
    if len(matches) != 1:
        return
    original = matches[0]
    kind, source = material(original)
    if source and not material(teacher)[1]:
        teacher[kind] = source
    if source and material(teacher)[1] == source and original.get("evidence_sentences") and not teacher.get("evidence"):
        teacher.setdefault("evidence_sentences", list(original["evidence_sentences"])
                           if isinstance(original["evidence_sentences"], list) else original["evidence_sentences"])


def excerpts(source: str, question: dict[str, Any]) -> list[str]:
    """Prefer authored quotes. Otherwise retrieve related context, never label it proof."""
    explicit = question.get("evidence") or question.get("evidence_sentences")
    if explicit:
        values = explicit if isinstance(explicit, list) else [explicit]
        normalized = " ".join(source.split())
        valid = [" ".join(s.split()) for s in values if isinstance(s, str) and s.strip()
                 and " ".join(s.split()) in normalized]
        return valid if len(valid) == len(values) else []
    sentences = reading_lines("passage", source)
    options = question.get("options") or []
    answer = question.get("answer")
    indices = answer if isinstance(answer, list) else [answer]
    focus = " ".join(str(options[i - 1]) for i in indices if isinstance(i, int) and 1 <= i <= len(options))

    def terms(text: str) -> set[str]:
        return {w.casefold() for w in re.findall(r"[^\s.,?!।:;()]+", text) if len(w) > 2}

    keys = terms(focus) | terms(str(question.get("q") or ""))
    scores = [len(keys & terms(s)) for s in sentences]
    best = sorted((i for i, score in enumerate(scores) if score), key=lambda i: -scores[i])[:2]
    return [sentences[i] for i in sorted(best)]
