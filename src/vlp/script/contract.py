"""Narrow, transport-independent interface for optional template enrichment."""

import re
from dataclasses import dataclass
from typing import Literal, Protocol

from vlp.lessons.lesson import DIGITS, SLIDE_ID
from vlp.util import sha256_json

Task = Literal["marathi_narration", "creative_explanation"]
FailureCode = Literal["AUTH_REQUIRED", "MODEL_MISSING", "QUOTA", "TIMEOUT", "TRANSIENT",
                      "INVALID_OUTPUT", "STALE_INPUT", "POLICY_DENIED", "UNKNOWN", "BINARY_MISSING",
                      "UNSUPPORTED", "CANCELLED", "UNREACHABLE", "NOT_CONFIGURED"]


class ProviderFailure(Exception):
    """Safe to log. Never include the raw provider response or input."""

    def __init__(self, code: FailureCode, *, retry_after: float | None = None):
        self.code = code
        self.retry_after = retry_after
        super().__init__(code)


@dataclass(frozen=True)
class Phrase:
    cue: str
    text: str


@dataclass(frozen=True)
class Request:
    task: Task
    slide_id: str
    language: Literal["en", "mr"]
    input_hash: str
    phrases: tuple[Phrase, ...] = ()
    question: str = ""
    correct_text: str = ""
    why: str = ""

    def __post_init__(self) -> None:
        if not SLIDE_ID.fullmatch(self.slide_id) or not re.fullmatch("[a-f0-9]{64}", self.input_hash):
            raise ValueError("expected a slide ID and SHA-256 digest")
        if self.task == "marathi_narration":
            if self.language != "mr" or not self.phrases or self.question or self.correct_text or self.why:
                raise ValueError("narration requires only Marathi target phrases")
            cues = {p.cue for p in self.phrases}
            if len(cues) != len(self.phrases) or any(not p.cue.strip() or not p.text.strip() for p in self.phrases):
                raise ValueError("expected distinct cues and nonempty text")
        elif self.task == "creative_explanation":
            if self.language not in ("en", "mr") or self.phrases or not self.question.strip() or not self.correct_text.strip():
                raise ValueError("explanation requires a question and verified answer text")
        else:
            raise ValueError("unknown enrichment task")

    def payload(self) -> dict[str, object]:
        data: dict[str, object] = {"task": self.task, "slide_id": self.slide_id,
                                   "language": self.language, "input_hash": self.input_hash}
        if self.task == "marathi_narration":
            data["phrases"] = [{"cue": p.cue, "text": p.text} for p in self.phrases]
        else:
            data.update(question=self.question, correct_text=self.correct_text, why=self.why)
        return data


class Adapter(Protocol):
    def generate(self, payload: dict[str, object]) -> object:
        """Return decoded JSON or raise ProviderFailure."""


@dataclass(frozen=True)
class Patch:
    slide_id: str
    input_hash: str
    phrases: tuple[Phrase, ...] = ()
    why: str | None = None


def _text(value: object, language: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ProviderFailure("INVALID_OUTPUT")
    if language == "mr" and (DIGITS.search(value) or not re.search(r"[अ-हळ]", value)):
        raise ProviderFailure("INVALID_OUTPUT")
    if language == "en" and not re.search("[a-zA-Z]", value):
        raise ProviderFailure("INVALID_OUTPUT")
    return value.strip()


def enrich(adapter: Adapter, request: Request) -> Patch:
    """Accept only the exact requested fields, in original cue order."""
    reply = adapter.generate(request.payload())
    field = "why" if request.task == "creative_explanation" else "phrases"
    if not isinstance(reply, dict) or reply.keys() != {"slide_id", "input_hash", field}:
        raise ProviderFailure("INVALID_OUTPUT")
    if reply["slide_id"] != request.slide_id or reply["input_hash"] != request.input_hash:
        raise ProviderFailure("STALE_INPUT")
    if field == "why":
        return Patch(request.slide_id, request.input_hash, why=_text(reply["why"], request.language))
    rows = reply["phrases"]
    if not isinstance(rows, list) or len(rows) != len(request.phrases):
        raise ProviderFailure("INVALID_OUTPUT")
    phrases = []
    for row, original in zip(rows, request.phrases, strict=True):
        if not isinstance(row, dict) or row.keys() != {"cue", "text"} or row["cue"] != original.cue:
            raise ProviderFailure("INVALID_OUTPUT")
        phrases.append(Phrase(original.cue, _text(row["text"], request.language)))
    return Patch(request.slide_id, request.input_hash, tuple(phrases))


def check_current(patch: Patch, slide: dict[str, object]) -> None:
    """Call immediately before applying a patch to the current slide."""
    if slide.get("id") != patch.slide_id or sha256_json(slide) != patch.input_hash:
        raise ProviderFailure("STALE_INPUT")
