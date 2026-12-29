from __future__ import annotations

import json
from pathlib import Path

from vlp.audio.audio import build_timeline
from vlp.audio.speech import MarathiSpokenNormalizer, resolve
from vlp.audio.tts import TTS, Voice
from vlp.config import DEFAULT_STYLE, deep_merge
from vlp.delivery.chunks import hash_context
from vlp.lessons.lesson import Lesson


def test_prashant_call_examples_normalized():
    assert resolve("mr", "पहिल तुमचं काम", DEFAULT_STYLE, base_lang="mr") == ("mr", "पहिलं तुमचं काम")
    assert resolve("mr", "पहिले तुमचे उत्तर", DEFAULT_STYLE, base_lang="mr") == ("mr", "पहिलं तुमचं उत्तर")
    assert resolve("mr", "समाजिल नाही का?", DEFAULT_STYLE, base_lang="mr") == ("mr", "समजलं नाही का?")
    assert resolve("mr", "समजले का?", DEFAULT_STYLE, base_lang="mr") == ("mr", "समजलं का?")
    assert resolve("mr", "तुम्हाला समजले.", DEFAULT_STYLE, base_lang="mr") == ("mr", "तुम्हाला समजलं.")
    assert resolve("mr", "लक्षात आले का?", DEFAULT_STYLE, base_lang="mr") == ("mr", "लक्षात आलं का?")
    assert resolve("mr", "चला पाहूया पुढचा प्रश्न", DEFAULT_STYLE, base_lang="mr") == ("mr", "चला, पाहूया पुढचा प्रश्न")
    assert resolve("mr", "बरोबर उत्तर आहे दोन", DEFAULT_STYLE, base_lang="mr") == ("mr", "बरोबर उत्तर आहे, दोन")


def test_devanagari_boundary_safety_does_not_mangle_inflected_words():
    # Inflected words containing "केले", "झाले", "आपले", "पहिले" as substrings must stay untouched.
    cases = [
        "केलेले काम छान आहे",
        "केलेल्या प्रयत्नांना यश मिळाले",
        "झालेल्या चुका सुधारूया",
        "आपल्या शाळेत कार्यक्रम आहे",
        "पहिल्या पानावर चित्र आहे",
    ]
    _, out0 = resolve("mr", cases[0], DEFAULT_STYLE, base_lang="mr")
    assert "केलेले" in out0
    _, out1 = resolve("mr", cases[1], DEFAULT_STYLE, base_lang="mr")
    assert "केलेल्या" in out1 and "मिळालं" in out1
    _, out2 = resolve("mr", cases[2], DEFAULT_STYLE, base_lang="mr")
    assert "झालेल्या" in out2
    _, out3 = resolve("mr", cases[3], DEFAULT_STYLE, base_lang="mr")
    assert "आपल्या" in out3
    _, out4 = resolve("mr", cases[4], DEFAULT_STYLE, base_lang="mr")
    assert "पहिल्या" in out4


def test_visual_symbols_cleaned_for_marathi_tts():
    assert resolve("mr", "थाट → रुबाब", DEFAULT_STYLE, base_lang="mr") == ("mr", "थाट म्हणजे रुबाब")
    assert resolve("mr", "थाट -> रुबाब", DEFAULT_STYLE, base_lang="mr") == ("mr", "थाट म्हणजे रुबाब")
    assert resolve("mr", "पाऊस — थेंब   पडले", DEFAULT_STYLE, base_lang="mr") == ("mr", "पाऊस, थेंब पडले")
    # Avoid double commas when phrase already has trailing punctuation
    assert resolve("mr", "बरोबर उत्तर आहे, दोन", DEFAULT_STYLE, base_lang="mr") == ("mr", "बरोबर उत्तर आहे, दोन")


def test_slides_retain_formal_spelling_while_tts_gets_spoken_form(tmp_path: Path):
    lesson_json = {
        "episode": "mr-spoken-demo",
        "language": "mr",
        "theme": "chai_hybrid",
        "slides": [
            {
                "id": "intro",
                "kind": "reading",
                "title": "पहिले तुमचे काम",
                "bullets": ["तुम्हाला समजले का?"],
                "say": ["@title पहिले तुमचे काम", "समाजिल नाही तर पुन्हा वाचा."],
            }
        ],
    }
    p = tmp_path / "lesson.json"
    p.write_text(json.dumps(lesson_json, ensure_ascii=False), encoding="utf-8")
    lesson = Lesson.load(p)
    tts = TTS(tmp_path / "cache", force_provider="silent")
    seen_texts: list[str] = []
    orig_get = tts.get

    def _spy_get(text: str, voice: Voice) -> Path:
        seen_texts.append(text)
        return orig_get(text, voice)

    tts.get = _spy_get  # type: ignore[method-assign]
    timeline, _ = build_timeline(lesson, DEFAULT_STYLE, tts)

    # Slide visual data keeps formal textbook Marathi
    assert lesson.slides[0]["title"] == "पहिले तुमचे काम"
    assert lesson.slides[0]["bullets"] == ["तुम्हाला समजले का?"]

    # Spoken TTS calls receive natural spoken Marathi
    assert seen_texts == ["पहिलं तुमचं काम", "समजलं नाही तर पुन्हा वाचा."]
    assert [s["text"] for s in timeline["slides"][0]["segs"]] == ["पहिलं तुमचं काम", "समजलं नाही तर पुन्हा वाचा."]


def test_override_precedence_and_opt_out():
    # Style spoken_words overrides builtin map
    style_override = deep_merge(
        DEFAULT_STYLE,
        {"translit": {"mr": {"spoken_words": {"समजले": "समजले ना"}}}},
    )
    assert resolve("mr", "तुम्हाला समजले", style_override, base_lang="mr") == ("mr", "तुम्हाला समजले ना")

    # Lesson spoken_mr overrides style spoken_words
    assert resolve(
        "mr",
        "तुम्हाला समजले",
        style_override,
        base_lang="mr",
        lesson_spoken={"समजले": "कळलं"},
    ) == ("mr", "तुम्हाला कळलं")

    # Opt-out flag disables spoken normalization completely
    opt_out = deep_merge(DEFAULT_STYLE, {"translit": {"mr": {"spoken_normalize": False}}})
    assert resolve("mr", "पहिले तुमचे काम समजले का?", opt_out, base_lang="mr") == (
        "mr",
        "पहिले तुमचे काम समजले का?",
    )
    norm = MarathiSpokenNormalizer(opt_out["translit"]["mr"])
    assert norm.normalize("थाट → रुबाब") == "थाट → रुबाब"


def test_chunk_hash_context_includes_spoken_mr():
    base = {"language": "mr", "slides": [{"id": "s1"}], "spoken_mr": {}}
    changed = {"language": "mr", "slides": [{"id": "s1"}], "spoken_mr": {"समजले": "कळलं"}}
    c1 = hash_context(base, DEFAULT_STYLE, "chai_hybrid", None, "edge")
    c2 = hash_context(changed, DEFAULT_STYLE, "chai_hybrid", None, "edge")
    assert c1 != c2
