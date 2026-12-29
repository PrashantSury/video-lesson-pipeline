import pytest

from vlp.lessons.lesson import LessonError
from vlp.script.contract import ProviderFailure, Request
from vlp.script.hybrid import Router

REQ = Request("creative_explanation", "q", "en", "a" * 64, question="Q", correct_text="A")


@pytest.mark.parametrize("failure", ["QUOTA", "TIMEOUT", "AUTH_REQUIRED", "UNREACHABLE"])
def test_order_and_bound(failure):
    router = Router({"hybrid": {"allow_external_processing": True,
                                "creative_explanation": ["codex", "codex", "ollama", "codex"]}})
    calls = []

    def fail(_):
        calls.append(1)
        raise ProviderFailure(failure)

    router.clients["codex"].generate = fail
    router.clients["ollama"].generate = lambda p: dict(slide_id="q", input_hash=p["input_hash"], why="Answer")
    assert router.patch(REQ)[1] == "ollama"
    assert len(calls) == 1
    router.clients["ollama"].generate = fail
    with pytest.raises(LessonError, match="needs_review"):
        router.patch(REQ)
    assert len(calls) == 3


@pytest.mark.parametrize("blocked", ["codex", "ollama"])
def test_no_external_fallback(blocked):
    cfg = {"hybrid": {"creative_explanation": [blocked]}, "ollama": {"endpoint": "https://example.com"}}
    router = Router(cfg)
    router.clients[blocked].generate = lambda p: pytest.fail("unexpected external call")
    with pytest.raises(LessonError, match="POLICY_DENIED"):
        router.patch(REQ)


@pytest.mark.parametrize("settings", [{"allow_paid_api": True}, {"allow_external_processing": "false"},
                                      {"creative_explanation": ["openai"]}, {"marathi_narration": ["gemini"]}])
def test_no_implicit_paid_fallback(settings):
    with pytest.raises(LessonError):
        Router({"hybrid": settings})
