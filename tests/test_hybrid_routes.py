from copy import deepcopy

import pytest

from vlp.script.hybrid import Router


@pytest.mark.parametrize(("why", "voice"), [("codex", "ollama"), ("ollama", "codex"),
                                          ("ollama", "ollama"), ("codex", "codex")])
def test_routes(why, voice):
    router = Router({"hybrid": {"allow_external_processing": True, "creative_explanation": [why],
                                "marathi_narration": [voice]}})
    calls = []

    def fake(payload):
        calls.append(payload["task"])
        ref = {k: payload[k] for k in ("slide_id", "input_hash")}
        if payload["task"] == "creative_explanation":
            assert payload["correct_text"] == "दोन"
            return dict(ref, why="एक आणि एक मिळून दोन होतात.")
        assert payload["phrases"] == [{"cue": "why", "text": "एक आणि एक मिळून दोन होतात."}]
        return dict(ref, phrases=[{"cue": "why", "text": "एकात एक मिळवले की दोन होतात."}])

    for client in router.clients.values():
        client.generate = fake
    base = {"slides": [{"kind": "mcq", "id": "q", "options": ["एक", "दोन"], "q": "बेरीज", "answer": 2,
                        "research_refs": ["L1"], "say": [{"cue": "q", "lang": "mr", "text": "बेरीज"},
                                                         {"timer": 5}, {"cue": "ans", "lang": "mr", "text": "दोन"}]}],
            "youtube": {"sources_note": "retain"}}
    original = deepcopy(base)
    result = router.apply(base)
    assert base == original
    assert result["youtube"] == original["youtube"]
    assert result["slides"][0]["say"][:-1] == base["slides"][0]["say"]
    assert result["slides"][0]["say"][-1]["text"].startswith("एकात")
    assert result["slides"][0]["research_refs"] == ["L1"]
    assert calls == ["creative_explanation", "marathi_narration"]
    assert [s["provider"] for s in result["meta"]["enrichment"]] == [why, voice]


def test_no_enrichment():
    base = {"slides": [{"kind": "text", "say": []}]}
    assert Router({}).apply(base) == {**base, "meta": {"enrichment": []}}
