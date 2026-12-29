import pytest

from vlp.lessons.lesson import LessonError
from vlp.orchestrator.recovery import Failure, classify, decide, diagnostics
from vlp.script.contract import ProviderFailure, Request
from vlp.script.hybrid import Router
from vlp.script.template import FigurePending


@pytest.mark.parametrize("code", ["KEY_MISSING", "KEY_CONFLICT", "DRAFT", "FIGURE_PENDING", "POLICY_DENIED"])
def test_human_gates(code):
    assert decide(code, permitted_alternative=True, safe_retry=True, generated_patch=True) == Failure(code, "park")


@pytest.mark.parametrize(
    "code",
    [
        "AUTH_REQUIRED",
        "NOT_CONFIGURED",
        "MODEL_MISSING",
        "BINARY_MISSING",
        "UNSUPPORTED",
        "UNREACHABLE",
        "QUOTA",
    ],
)
def test_provider_setup(code):
    assert classify("script", ProviderFailure(code)) == Failure(code, "park")
    assert decide(code, permitted_alternative=True) == Failure(code, "fallback")


@pytest.mark.parametrize(
    ("code", "capability", "action"),
    [
        ("QUOTA", "known_reset", "wait"),
        ("TIMEOUT", "safe_retry", "retry"),
        ("TRANSIENT", "safe_retry", "retry"),
        ("INVALID_OUTPUT", "generated_patch", "repair"),
        ("SPEECH", "generated_patch", "repair"),
        ("OVERFLOW", "generated_patch", "repair"),
        ("RENDER_FAILED", "recoverable_chunk", "chunk"),
        ("QA_FAILED", "recoverable_chunk", "chunk"),
    ],
)
def test_explicit_capabilities(code, capability, action):
    assert decide(code) == Failure(code, "park")
    assert decide(code, **{capability: True}) == Failure(code, action)


@pytest.mark.parametrize(
    ("stage", "exc", "code"),
    [
        ("script", TimeoutError(), "TIMEOUT"),
        ("script", ConnectionError(), "TRANSIENT"),
        ("script", FigurePending("private"), "FIGURE_PENDING"),
        ("validate", LessonError("lesson is invalid:\n- slide 1: digits or % in 'mr' speech"), "SPEECH"),
        ("script", LessonError("unexpected keyboard input"), "INVALID_OUTPUT"),
        ("qa", OSError(), "QA_FAILED"),
        ("render", OSError(), "RENDER_FAILED"),
    ],
)
def test_stage_errors(stage, exc, code):
    assert classify(stage, exc).checkpoint() == {"status": "needs_input", "reason": code}


def test_denied_route_preserves_code():
    router = Router({"hybrid": {"creative_explanation": ["codex"]}})
    request = Request("creative_explanation", "q", "en", "a" * 64, question="Q", correct_text="A")
    with pytest.raises(LessonError) as error:
        router.patch(request)
    assert classify("script", error.value) == Failure("POLICY_DENIED", "park")


def test_diagnostics():
    overflow = "text overflow in theme demo"
    assert diagnostics([overflow]).code == "OVERFLOW"
    assert diagnostics([overflow, "slide 2: answer contradicts the official key"]).code == "KEY_CONFLICT"


def test_stop_or_reconcile():
    assert decide("CANCELLED", permitted_alternative=True).checkpoint()["status"] == "paused"
    assert classify("script", LessonError("STALE_INPUT: private")).checkpoint()["status"] == "queued"


def test_unknown_is_redacted(caplog):
    try:
        raise RuntimeError("private source")
    except RuntimeError as exc:
        failure = classify("render", exc)
    assert failure == decide("private source") == Failure("UNKNOWN", "fail")
    assert failure.checkpoint()["status"] == "failed"
    assert "render" in caplog.text and "private source" not in caplog.text
