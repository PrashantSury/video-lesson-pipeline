import pytest

from vlp.lessons.lesson import LessonError
from vlp.script.contract import ProviderFailure, Request
from vlp.script.hybrid import Router
from vlp.script.transport import decode


def test_ambiguous_keys_are_rejected():
    with pytest.raises(ProviderFailure, match="INVALID_OUTPUT"):
        decode('{"phrases":[{"cue":"q","cue":"ans"}]}')


@pytest.mark.parametrize("name", ["codex", "ollama"])
@pytest.mark.parametrize("outcome", ["OK", "AUTH_REQUIRED", "QUOTA", "INVALID_OUTPUT", "STALE_INPUT", "CANCELLED"])
def test_matrix(name, outcome, caplog):
    router = Router({"hybrid": {"allow_external_processing": True, "creative_explanation": [name]}})
    req = Request("creative_explanation", "a", "en", "f" * 64, question="private-question", correct_text="A")

    def reply(p):
        result = dict(slide_id="a", input_hash=p["input_hash"], why="Reason")
        if outcome == "INVALID_OUTPUT":
            return dict(result, token="secret-response")
        if outcome == "STALE_INPUT":
            return dict(result, slide_id="old")
        if outcome == "OK":
            return result
        raise ProviderFailure(outcome)

    router.clients[name].generate = reply
    if outcome == "OK":
        assert router.patch(req)[0].why == "Reason"
    else:
        with pytest.raises(LessonError, match=outcome) as error:
            router.patch(req)
        assert "secret-response" not in str(error.value)
    assert "private-question" not in caplog.text and "secret-response" not in caplog.text
