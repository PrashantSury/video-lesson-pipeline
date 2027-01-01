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
_DIALOGUE_HINT_RE = re.compile(
    r"(पुढील\s+संवाद|खालील\s+संवाद|संवाद\s+वाचून|संवादावर\s+आधारित"
    r"|read\s+the\s+following\s+dialogue|based\s+on\s+the\s+dialogue)",
    re.I,
)
_SPEAKER_LINE_RE = re.compile(r"^[\u0900-\u097FA-Za-z][^:\n]{0,28}\s*:\s+\S+")
_INLINE_SPEAKER_RE = re.compile(r"(?:^|[.!?।]\s+)[\u0900-\u097FA-Za-z][^:\n.!?।]{0,28}\s*:\s+\S+")
_INLINE_SPEAKER_SPLIT_RE = re.compile(r"(?<=[.!?।])\s+(?=[\u0900-\u097FA-Za-z][^:\n.!?।]{0,28}\s*:\s+\S+)")
_AD_HINT_RE = re.compile(
    r"(पुढील\s+जाहिरात|खालील\s+जाहिरात|जाहिरात\s+वाचून|जाहिरातीवर\s+आधारित"
    r"|read\s+the\s+following\s+advertisement|based\s+on\s+the\s+advertisement)",
    re.I,
)
_AD_CUE_RE = re.compile(r"(संपर्क|किंमत|सवलत|ऑफर|पत्ता|दूरध्वनी|मो\.?\s*क्र|प्रवेश\s+सुरू|discount|contact|offer)", re.I)
_BOILERPLATE_LINE_RE = re.compile(
    r"^\s*(?:प्रश्[\u200d\u200c]?न\s*क्र\.?\s*\d*"
    r"|\d+\s*(?:ते|to|-|–)\s*\d+\s*साठी\s*सूचना.*"
    r"|सूचना\s*:.*"
    r"|Q\.?\s*(?:No\.?\s*)?\d+\s*(?:to|-|–)\s*\d+.*)$",
    re.I,
)

# Single source of truth shared across builder, narration, and QA for comprehension units.
SOURCE_KIND_SPECS: dict[str, dict[str, Any]] = {
    "passage": {
        "heading_mr": "उतारा — काळजीपूर्वक वाचा",
        "heading_en": "Reading Passage — Read Carefully",
        "heading_tokens": ("उतारा", "reading passage", "passage"),
        "concept_hook_mr": "उतारा वाचूनही कधी उत्तर चुकतं का? चला, उत्तराचा पुरावा थेट उताऱ्यात कसा शोधायचा ते पाहूया.",
        "concept_hook_en": (
            "Ever read a passage carefully and still pick the wrong option? "
            "Let's find the exact clue in the passage."
        ),
        "examples_lead_mr": "आता एका प्रत्यक्ष उदाहरणातून उताऱ्यातील पुरावा कसा ओळखायचा ते पाहूया.",
        "examples_lead_en": "Let's walk through an example and spot the exact clue in the passage.",
        "chunk_size": 4,
    },
    "poem": {
        "heading_mr": "कविता — काळजीपूर्वक वाचा",
        "heading_en": "Poem — Read Carefully",
        "heading_tokens": ("कविता", "poem"),
        "concept_hook_mr": "कविता वाचूनही कधी अर्थ किंवा उत्तर चुकतं का? चला, कवितेतील अचूक पुरावा कसा शोधायचा ते पाहूया.",
        "concept_hook_en": "Ever read a poem and still miss the right option? Let's find the exact clue in the lines.",
        "examples_lead_mr": "आता एका प्रत्यक्ष उदाहरणातून कवितेतील पुरावा कसा ओळखायचा ते पाहूया.",
        "examples_lead_en": "Let's walk through an example and spot the exact clue in the poem.",
        "chunk_size": 6,
    },
    "dialogue": {
        "heading_mr": "संवाद — काळजीपूर्वक वाचा",
        "heading_en": "Dialogue — Read Carefully",
        "heading_tokens": ("संवाद", "dialogue"),
        "concept_hook_mr": "संवाद वाचूनही कधी उत्तर चुकतं का? चला, कोण काय म्हणालं याचा पुरावा संवादात कसा शोधायचा ते पाहूया.",
        "concept_hook_en": "Ever read a dialogue and still mix up the answer? Let's track who said what in the conversation.",
        "examples_lead_mr": "आता एका प्रत्यक्ष उदाहरणातून संवादातील पुरावा कसा ओळखायचा ते पाहूया.",
        "examples_lead_en": "Let's walk through an example and spot the exact clue in the dialogue.",
        "chunk_size": 4,
    },
    "advertisement": {
        "heading_mr": "जाहिरात — काळजीपूर्वक वाचा",
        "heading_en": "Advertisement — Read Carefully",
        "heading_tokens": ("जाहिरात", "advertisement"),
        "concept_hook_mr": "जाहिरात पाहूनही कधी तपशील चुकतो का? चला, जाहिरातीतील अचूक माहिती कशी शोधायची ते पाहूया.",
        "concept_hook_en": "Ever read an advertisement and still miss a key detail? Let's locate the exact fact in the ad.",
        "examples_lead_mr": "आता एका प्रत्यक्ष उदाहरणातून जाहिरातीतील पुरावा कसा ओळखायचा ते पाहूया.",
        "examples_lead_en": "Let's walk through an example and spot the exact detail in the advertisement.",
        "chunk_size": 4,
    },
    "source_material": {
        "heading_mr": "संदर्भ साहित्य — काळजीपूर्वक वाचा",
        "heading_en": "Reference Material — Read Carefully",
        "heading_tokens": (),
        "concept_hook_mr": "मजकूर वाचूनही कधी उत्तर चुकतं का? चला, उत्तराचा पुरावा थेट मजकुरात कसा शोधायचा ते पाहूया.",
        "concept_hook_en": (
            "Ever read the source carefully and still pick the wrong option? "
            "Let's find the exact clue in the text."
        ),
        "examples_lead_mr": "आता एका प्रत्यक्ष उदाहरणातून मजकुरातील पुरावा कसा ओळखायचा ते पाहूया.",
        "examples_lead_en": "Let's walk through an example and spot the exact clue.",
        "chunk_size": 4,
    },
}

CONCEPT_FAMILY_SOURCE_KIND: dict[str, str] = {
    "comprehension_passage": "passage",
    "comprehension_poetry": "poem",
    "comprehension_dialogue": "dialogue",
    "comprehension_advertisement": "advertisement",
}


def resolve_source_kind(detected_kind: str, concept_family: str = "") -> str:
    """Resolve canonical source kind using concept_family when explicit, else detected kind."""
    kind = (detected_kind or "").strip().lower()
    if kind == "source_passage":
        kind = "passage"
    fam_kind = CONCEPT_FAMILY_SOURCE_KIND.get((concept_family or "").strip().lower())
    if fam_kind in {"poem", "dialogue", "advertisement"}:
        return fam_kind
    if kind in {"poem", "dialogue", "advertisement"}:
        return kind
    if fam_kind:
        return fam_kind
    return kind if kind in SOURCE_KIND_SPECS else "source_material"


def source_kind_spec(kind: str) -> dict[str, Any]:
    """Return the shared metadata spec for a canonical source kind."""
    norm = "passage" if kind == "source_passage" else (kind or "").strip().lower()
    return SOURCE_KIND_SPECS.get(norm, SOURCE_KIND_SPECS["source_material"])


def looks_like_poem(text: str) -> bool:
    """Detect when a reading text explicitly declares itself as a poem."""
    return bool(text and _POEM_HINT_RE.search(text))


def looks_like_dialogue(text: str) -> bool:
    """Detect dialogue by explicit instruction or multiple speaker:line turns."""
    if not text:
        return False
    if _DIALOGUE_HINT_RE.search(text):
        return True
    speaker_lines = sum(1 for ln in text.splitlines() if _SPEAKER_LINE_RE.match(ln.strip()))
    if speaker_lines >= 2:
        return True
    return len(_INLINE_SPEAKER_RE.findall(text)) >= 2


def looks_like_advertisement(text: str) -> bool:
    """Detect advertisement by explicit instruction or multiple ad cues."""
    if not text:
        return False
    if _AD_HINT_RE.search(text):
        return True
    return len(_AD_CUE_RE.findall(text)) >= 2


def strip_exam_boilerplate(lines: list[str]) -> list[str]:
    """Drop leading exam header/instruction lines when actual reading lines follow."""
    idx = 0
    while idx < len(lines) and _BOILERPLATE_LINE_RE.match(lines[idx].strip()):
        idx += 1
    cleaned = lines[idx:]
    return cleaned if cleaned else lines


def material(record: dict[str, Any]) -> tuple[str, str]:
    for key in ("supporting_passage", "passage", "poem", "dialogue", "advertisement", "source_passage", "source_material"):
        value = record.get(key)
        lines = value if isinstance(value, list) else [value]
        text = "\n".join(x.strip() for x in lines if isinstance(x, str) and x.strip() and x.strip().upper() != "MISSING")
        if text:
            kind = "passage" if key == "supporting_passage" else key
            if kind in {"passage", "source_passage"}:
                if looks_like_poem(text):
                    kind = "poem"
                elif looks_like_advertisement(text):
                    kind = "advertisement"
                elif looks_like_dialogue(text):
                    kind = "dialogue"
            return kind, text
    return "", ""


def reading_lines(kind: str, source: str) -> list[str]:
    """Rejoin soft PDF wraps for prose only. Preserve verse and dialogue line order."""
    if kind in {"passage", "source_passage"}:
        units = re.split(r"(?<=[.!?।])\s+", " ".join(source.split()))
    elif kind == "dialogue":
        units = [
            turn
            for line in source.splitlines()
            for turn in _INLINE_SPEAKER_SPLIT_RE.split(line.strip())
            if turn.strip()
        ]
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
