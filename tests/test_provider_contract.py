import pytest

from vlp.script.contract import Patch, Phrase, ProviderFailure, Request, check_current, enrich
from vlp.script.providers import ScriptProvider, get_provider
from vlp.util import sha256_json

SLIDE = {"id": "q1", "answer": 2, "options": ["one", "two"], "figure": "private.png"}
HASH = sha256_json(SLIDE)
REF = {"slide_id": "q1", "input_hash": HASH}
REQUEST = Request("marathi_narration", "q1", "mr", HASH, (Phrase("q", "Read"), Phrase("ans", "Two")))
ROWS = [{"cue": "q", "text": "वाचा"}, {"cue": "ans", "text": "दोन"}]


class Fake:
    def __init__(self, reply):
        self.reply = reply

    def generate(self, payload):
        self.payload = payload
        return self.reply


def test_narration_minimal_payload_and_recheck():
    adapter = Fake(dict(REF, phrases=ROWS))
    patch = enrich(adapter, REQUEST)
    assert patch == Patch("q1", HASH, (Phrase("q", "वाचा"), Phrase("ans", "दोन")))
    assert adapter.payload == dict(REF, task="marathi_narration", language="mr",
                                   phrases=[{"cue": "q", "text": "Read"}, {"cue": "ans", "text": "Two"}])
    check_current(patch, SLIDE)
    with pytest.raises(ProviderFailure, match="STALE_INPUT"):
        check_current(patch, dict(SLIDE, answer=1))


def test_explanation_returns_only_why():
    request = Request("creative_explanation", "q1", "en", HASH, question="One plus one?", correct_text="Two")
    adapter = Fake(dict(REF, why="One more than one is two."))
    assert enrich(adapter, request) == Patch("q1", HASH, why=adapter.reply["why"])
    assert adapter.payload == dict(REF, task=request.task, language="en", question=request.question,
                                   correct_text="Two", why="")
    for bad in [dict(REF, why=""), dict(REF, why="दोन"), dict(REF, why="Two", answer=1), dict(REF, phrases=ROWS)]:
        with pytest.raises(ProviderFailure, match="INVALID_OUTPUT"):
            enrich(Fake(bad), request)


@pytest.mark.parametrize("rows", [
    None, [], ROWS[::-1], ROWS[:1], ROWS * 2, [ROWS[0], ROWS[0]], ["bad", ROWS[1]],
    *[[ROWS[0], dict(ROWS[1], text=t)] for t in ["", "Two", "दोन २", "दोन 2", None]],
    [ROWS[0], dict(ROWS[1], timer=0)],
])
def test_invalid_phrases(rows):
    with pytest.raises(ProviderFailure, match="INVALID_OUTPUT"):
        enrich(Fake(dict(REF, phrases=rows)), REQUEST)


@pytest.mark.parametrize("field", ["options", "answer", "chapter", "verification", "say", "research_refs"])
def test_extra_fields_are_rejected_without_logging_content(field):
    with pytest.raises(ProviderFailure) as error:
        enrich(Fake({**REF, "phrases": ROWS, field: "private"}), REQUEST)
    assert error.value.code == "INVALID_OUTPUT" and "private" not in str(error.value)


@pytest.mark.parametrize("change", [{"input_hash": "other"}, {"slide_id": "other"}])
def test_mismatched_response(change):
    with pytest.raises(ProviderFailure, match="STALE_INPUT"):
        enrich(Fake(dict(REF, phrases=ROWS) | change), REQUEST)


def test_invalid_requests():
    with pytest.raises(ValueError):
        Request("marathi_narration", "q1", "mr", HASH, REQUEST.phrases * 2)
    with pytest.raises(ValueError):
        Request("marathi_narration", "q1", "en", HASH, REQUEST.phrases)
    with pytest.raises(ValueError):
        Request("creative_explanation", "q1", "en", HASH)


@pytest.mark.parametrize("name", ["manual", "template", "openai", "gemini"])
def test_existing_script_providers_remain_available(name):
    provider = get_provider(name, {})
    assert isinstance(provider, ScriptProvider) and provider.name == name
