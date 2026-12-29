"""Classify stage failures without retaining lesson text or provider responses."""

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from traceback import walk_tb
from typing import Literal

from vlp.audio.tts import TTSError
from vlp.config import ConfigError
from vlp.lessons.lesson import LessonError
from vlp.lessons.textbook_lesson import TextbookLessonError
from vlp.manifest import StateError
from vlp.script.contract import ProviderFailure
from vlp.script.template import FigurePending, KeyReviewRequired

Action = Literal["park", "fail", "cancel", "reconcile", "retry", "wait", "fallback", "repair", "chunk"]
SETUP = {"AUTH_REQUIRED", "NOT_CONFIGURED", "MODEL_MISSING", "BINARY_MISSING", "UNSUPPORTED", "UNREACHABLE"}
TEXTBOOK = {
    "TEXTBOOK_MISSING",
    "TEXTBOOK_CHAPTER_NOT_FOUND",
    "TEXTBOOK_OCR_MISSING",
    "TEXTBOOK_UNREADABLE",
    "PROFILE_MISSING",
    "PROFILE_UNSUPPORTED",
    "OUTLINE_NEEDS_REVIEW",
    "INSUFFICIENT_SOURCE_CONTENT",
    "APPROVED_PROTECTED",
}
PARK = {"KEY_MISSING", "KEY_CONFLICT", "DRAFT", "FIGURE_PENDING", "POLICY_DENIED", *TEXTBOOK}


@dataclass(frozen=True)
class Failure:
    code: str
    action: Action

    def checkpoint(self) -> dict[str, str]:
        # Recovery executors must opt in. Never replay an effect just because it failed.
        status = {"fail": "failed", "cancel": "paused", "reconcile": "queued"}.get(self.action, "needs_input")
        return {"status": status, "reason": self.code}


def decide(
    code: str,
    *,
    permitted_alternative: bool = False,
    known_reset: bool = False,
    safe_retry: bool = False,
    generated_patch: bool = False,
    recoverable_chunk: bool = False,
) -> Failure:
    """Capabilities refer to the current attempt, after policy and budget checks."""
    if code in PARK:
        return Failure(code, "park")
    if code in SETUP or code == "QUOTA":
        if permitted_alternative:
            return Failure(code, "fallback")
        return Failure(code, "wait" if code == "QUOTA" and known_reset else "park")
    if code in {"TIMEOUT", "TRANSIENT"}:
        return Failure(code, "retry" if safe_retry else "park")
    if code in {"INVALID_OUTPUT", "SPEECH", "OVERFLOW"}:
        return Failure(code, "repair" if generated_patch else "park")
    if code in {"RENDER_FAILED", "QA_FAILED"}:
        return Failure(code, "chunk" if recoverable_chunk else "park")
    if code == "STALE_INPUT":
        return Failure(code, "reconcile")
    if code == "CANCELLED":
        return Failure(code, "cancel")
    return Failure("UNKNOWN", "fail")


def diagnostics(errors: Sequence[str]) -> Failure:
    if any(re.match(r"slide \d+: answer contradicts the official key", e) for e in errors):
        return decide("KEY_CONFLICT")
    if any(e.startswith("text overflow in theme ") for e in errors):
        return decide("OVERFLOW")
    if any(re.match(r"slide \d+: (digits or % in |English word\(s\) )", e) for e in errors):
        return decide("SPEECH")
    return decide("INVALID_OUTPUT")


def classify(stage: str, exc: Exception) -> Failure:
    if isinstance(exc, TextbookLessonError):
        return decide(exc.code if exc.code in TEXTBOOK else "TEXTBOOK_UNREADABLE")
    cause = exc.__cause__ if isinstance(exc, LessonError) and exc.__cause__ else exc
    if isinstance(cause, (ProviderFailure, KeyReviewRequired)):
        return decide(cause.code)
    if isinstance(cause, FigurePending):
        return decide("FIGURE_PENDING")
    if isinstance(exc, TimeoutError):
        return decide("TIMEOUT")
    if isinstance(exc, ConnectionError):
        return decide("TRANSIENT")
    if isinstance(exc, LessonError):
        if str(exc).startswith("STALE_INPUT:"):
            return decide("STALE_INPUT")
        if str(exc).startswith("lesson is invalid:\n- "):
            return diagnostics(str(exc).split("\n- ")[1:])
        return decide("INVALID_OUTPUT")
    if isinstance(exc, ConfigError):
        return decide("NOT_CONFIGURED")
    if isinstance(exc, (StateError, OSError, ValueError, TTSError)):
        return decide({"render": "RENDER_FAILED", "qa": "QA_FAILED"}.get(stage, "INVALID_OUTPUT"))
    lines = [line for _, line in walk_tb(exc.__traceback__)] if exc.__traceback__ else []
    logging.getLogger(__name__).error("Unknown failure at %s, traceback line numbers %s", stage, lines)
    return decide("UNKNOWN")
