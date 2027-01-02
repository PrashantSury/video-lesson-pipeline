import copy
import json
from pathlib import Path

import numpy as np
import pytest

from vlp.audio.audio import build_timeline
from vlp.audio.speech import Transliterator, apply_voice_cfg, leftover_latin, resolve
from vlp.audio.tts import SR, TTS, Provider, Voice, voice_for
from vlp.config import DEFAULT_STYLE, deep_merge
from vlp.lessons.lesson import Lesson, LessonError, Speech, parse_say, validate

STYLE = DEFAULT_STYLE
VOICES = STYLE["voices"]


def test_defaults_are_the_aarohi_brisk():
    mr = VOICES["mr"]
    assert (mr["voice"], mr["rate"], mr["pitch"]) == ("mr-IN-AarohiNeural", "+10%", "+0Hz")
    assert mr["styles"]["q"]["lift"] == 0
    assert STYLE["pauses"]["by_style"] == {"q": 0.85, "ans": 0.45, "hook": 0.4}


@pytest.mark.parametrize(("style", "rate", "pitch", "lift"), [
    ("n", "+10%", "+0Hz", 0), ("hook", "+14%", "+10Hz", 0), ("q", "+10%", "+6Hz", 0),
    ("ans", "+4%", "+14Hz", 0), ("ex", "-2%", "+0Hz", 0)])
def test_style_offsets(style, rate, pitch, lift):
    v = voice_for(VOICES, "mr", {}, style)
    assert (v.rate, v.pitch, v.lift) == (rate, pitch, lift)


def test_explicit_override_wins_over_style_offset():
    v = voice_for(VOICES, "mr", {"rate": "-5%"}, "hook")
    assert v.rate == "-5%" and v.pitch == "+10Hz"


def test_cache_key_includes_rate_pitch_style_and_lift():
    base = Voice("edge", "x", "+21%", "-30Hz")
    keys = {base.key("t"), Voice("edge", "x", "+22%", "-30Hz").key("t"), Voice("edge", "x", "+21%", "-29Hz").key("t"),
            Voice("edge", "x", "+21%", "-30Hz", style="q").key("t"), Voice("edge", "x", "+21%", "-30Hz", lift=26).key("t")}
    assert len(keys) == 5


def test_say_style_prefixes_and_trailing_pause():
    items = parse_say(["@title hook:नमस्कार मित्रांनो!|0.4", "@r1 q:पण खरं सांगू?|0.8", "ans:नावं!", "ex[rate=-5%]:Book",
                       "n:सामान्य", "en: Hello"], "mr")
    assert [(i.style, i.pause_after) for i in items[:3]] == [("hook", 0.4), ("q", 0.8), ("ans", None)]
    assert items[0].text == "नमस्कार मित्रांनो!" and items[0].cues == ["title"]
    assert items[3].style == "ex" and items[3].overrides == {"rate": "-5%"}
    assert items[4].style == "n" and items[5].lang == "en" and items[5].style == "n"
    with pytest.raises(LessonError):
        parse_say([{"text": "x", "style": "shout"}], "mr")


def test_translit_words_letters_and_lesson_overrides():
    t = Transliterator(STYLE["translit"]["mr"], {"monday": "मंडे"})
    assert t.to_spoken("Monday and book w") == "मंडे अँड बुक डब्ल्यू"
    assert t.to_spoken("w") == "डब्ल्यू"
    assert t.leftover("zzyzx") == ["zzyzx"]


def test_resolve_modes():
    assert resolve("en", "Hello", STYLE, base_lang="en") == ("en", "Hello")  # English lesson keeps English voice
    lang, text = resolve("en", "the week", STYLE, base_lang="mr")
    assert lang == "mr" and "week" not in text
    voice_mode = deep_merge(STYLE, {"translit": {"mr": {"mode": "voice"}}})
    assert resolve("en", "week", voice_mode, base_lang="mr") == ("en", "week")


def test_custom_map_file_and_other_language(tmp_path):
    m = tmp_path / "map.json"
    m.write_text(json.dumps({"words": {"cat": "कैट"}, "letters": {"c": "सी"}}), encoding="utf-8")
    style = {"translit": {"hi": {"mode": "devanagari", "from": ["en"], "maps": [str(m)]}}}
    assert resolve("en", "cat c", style, base_lang="hi") == ("hi", "कैट सी")


def test_unknown_english_word_fails_validation(lesson_data, tmp_path):
    d = copy.deepcopy(lesson_data)
    d["slides"][0]["say"][0] = "@title hook:नमस्कार quokka"
    p = tmp_path / "l.json"
    p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    errs = validate(Lesson.load(p), STYLE["speech_rules"], VOICES, STYLE)
    assert any("quokka" in e for e in errs)
    d["translit"]["quokka"] = "क्वोक्का"
    p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    assert validate(Lesson.load(p), STYLE["speech_rules"], VOICES, STYLE) == []
    assert leftover_latin("mr", "quokka", STYLE, {"quokka": "क्वोक्का"}, base_lang="mr") == []


def test_example_lesson_validates_with_translit(lesson_data, tmp_path):
    p = tmp_path / "l.json"
    p.write_text(json.dumps(lesson_data, ensure_ascii=False), encoding="utf-8")
    assert validate(Lesson.load(p), STYLE["speech_rules"], VOICES, STYLE) == []


def test_lesson_voice_cfg_is_applied(lesson_data):
    d = {**lesson_data, "voice_cfg": {"voice": "mr-IN-ManoharNeural", "rate": 10, "pitch": 24, "lift": 20, "pause_scale": 1.5}}
    s = apply_voice_cfg(STYLE, d)
    assert (s["voices"]["mr"]["voice"], s["voices"]["mr"]["rate"], s["voices"]["mr"]["pitch"]) == (
        "mr-IN-ManoharNeural", "+10%", "+24Hz")
    assert s["voices"]["mr"]["styles"]["q"]["lift"] == 20 and s["pauses"]["scale"] == 1.5
    assert STYLE["voices"]["mr"]["voice"] == "mr-IN-AarohiNeural"  # original untouched


class Recorder(Provider):
    name = "rec"
    calls: list[tuple[str, str, str]] = []

    def synth(self, text, voice, out_wav):
        from vlp.audio.tts import write_wav

        Recorder.calls.append((text, voice.rate, voice.pitch))
        write_wav(out_wav, np.full(int(0.5 * SR), 0.1, np.float32))


def tts_with_recorder(tmp_path):
    from vlp.audio import tts as tts_mod

    tts_mod.PROVIDERS["rec"] = Recorder
    Recorder.calls = []
    return TTS(tmp_path / "cache", "rec")


def test_question_lift_splits_last_two_words(tmp_path):
    t = tts_with_recorder(tmp_path)
    from dataclasses import replace

    v = replace(voice_for(VOICES, "mr", {}, "q"), lift=26)
    t.get("पण खरं सांगू बरं?", v)
    assert Recorder.calls == [("पण खरं", "+10%", "+6Hz"), ("सांगू बरं?", "+6%", "+32Hz")]
    Recorder.calls.clear()
    t.get("खरं?", v)  # short question: whole phrase lifted
    assert Recorder.calls == [("खरं?", "+10%", "+32Hz")]


def lesson_from(tmp_path: Path, data: dict) -> Lesson:
    p = tmp_path / "l.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return Lesson.load(p)


def test_segment_pause_model_timings(tmp_path):
    t = tts_with_recorder(tmp_path)
    data = {"language": "mr", "slides": [{"say": [
        "@a hook:एक.", "@b q:दोन?", "@c ans:तीन!", "n:चार,", "n:पाच.", "n:सहा.|1.5", "@d n:सात.", "~2t", "@e n:आठ."]}]}
    timeline, buf = build_timeline(lesson_from(tmp_path, data), STYLE, t)
    cues = timeline["slides"][0]["cues"]
    clip = 0.5  # each fake clip; question phrases of < 3 words are one clip
    p = STYLE["pauses"]
    assert cues["a"] == pytest.approx(p["lead"])
    assert cues["b"] - cues["a"] == pytest.approx(clip + 0.4)      # hook pause
    assert cues["c"] - cues["b"] == pytest.approx(clip + 0.85)     # question pause
    seg_t = [s["t0"] for s in timeline["slides"][0]["segs"]]
    assert seg_t[3] - seg_t[2] == pytest.approx(clip + 0.45)       # answer pause
    assert seg_t[4] - seg_t[3] == pytest.approx(clip + 0.22)       # comma-end = phrase pause
    assert seg_t[5] - seg_t[4] == pytest.approx(clip + 0.5)        # sentence end
    assert cues["d"] - seg_t[5] == pytest.approx(clip + 1.5)       # explicit |1.5 wins
    assert len(buf) > 0


def test_pause_scale(tmp_path):
    t = tts_with_recorder(tmp_path)
    data = {"language": "mr", "slides": [{"say": ["@a q:एक?", "@b n:दोन."]}]}
    fast = build_timeline(lesson_from(tmp_path, data), deep_merge(STYLE, {"pauses": {"scale": 0.5}}), t)[0]
    assert fast["slides"][0]["cues"]["b"] - fast["slides"][0]["cues"]["a"] == pytest.approx(0.5 + 0.85 * 0.5)


def test_en_switch_option_uses_english_voice_and_lang_switch_pause(tmp_path):
    t = tts_with_recorder(tmp_path)
    style = deep_merge(STYLE, {"translit": {"mr": {"mode": "voice"}}, "voices": {"en": {"voice": "en-IN-NeerjaNeural"}}})
    data = {"language": "mr", "slides": [{"say": ["@a n:एक", "@b en: Hello"]}]}
    tl = build_timeline(lesson_from(tmp_path, data), style, t)[0]
    segs = tl["slides"][0]["segs"]
    assert [s["lang"] for s in segs] == ["mr", "en"] and segs[1]["text"] == "Hello"
    assert segs[1]["voice"] == "en-IN-NeerjaNeural"
    assert segs[1]["t0"] - segs[0]["t1"] == pytest.approx(style["pauses"]["lang_switch"])


def test_translit_mode_speaks_english_with_the_marathi_voice(tmp_path):
    t = tts_with_recorder(tmp_path)
    data = {"language": "mr", "slides": [{"say": ["@a n:एक", "@b en: the week"]}]}
    seg = build_timeline(lesson_from(tmp_path, data), STYLE, t)[0]["slides"][0]["segs"][1]
    assert seg["lang"] == "mr" and seg["voice"] == "mr-IN-AarohiNeural" and "week" not in seg["text"]


def test_speech_dataclass_defaults():
    assert Speech("x", "mr").style == "n"
