"""Tests for platform-wide voice presets catalog."""

from __future__ import annotations

from vlp.audio.voice_presets import apply_voice_preset, get_voice_preset, list_voice_presets


def test_list_voice_presets_covers_marathi_english_hindi() -> None:
    mr = list_voice_presets("mr")
    en = list_voice_presets("en")
    hi = list_voice_presets("hi")
    assert len([p for p in mr if p["provider"] == "edge"]) == 6
    assert len(en) >= 5
    assert len(hi) >= 5
    assert mr[0]["id"] == "mr-edge-default"
    assert mr[0]["rate"] == "+10%"
    assert mr[0]["pitch"] == "+0Hz"
    # Includes both female and male options for Marathi.
    voices = {p["voice"] for p in mr}
    assert "mr-IN-AarohiNeural" in voices
    assert "mr-IN-ManoharNeural" in voices


def test_apply_voice_preset_does_not_mutate_original_style() -> None:
    orig = {"voices": {"mr": {"provider": "edge", "voice": "mr-IN-AarohiNeural", "rate": "+10%", "pitch": "+0Hz"}}}
    updated = apply_voice_preset(orig, "mr", "mr-manohar-natural")
    assert orig["voices"]["mr"]["voice"] == "mr-IN-AarohiNeural"
    assert updated["voices"]["mr"]["voice"] == "mr-IN-ManoharNeural"
    assert updated["voices"]["mr"]["rate"] == "+0%"
    assert updated["voices"]["mr"]["pitch"] == "+0Hz"
    assert get_voice_preset("does-not-exist") is None


def test_cloud_voice_selection_and_keys(monkeypatch) -> None:
    monkeypatch.delenv("GOOGLE_TTS_API_KEY", raising=False)
    google = [p for p in list_voice_presets("mr") if p["provider"] == "google"]
    assert {p["voice"] for p in google} == {
        "mr-IN-Chirp3-HD-Charon", "mr-IN-Chirp3-HD-Orus", "mr-IN-Chirp3-HD-Fenrir", "mr-IN-Wavenet-B",
    }
    assert all(p["missing_key"] == "GOOGLE_TTS_API_KEY" for p in google)
    monkeypatch.setenv("GOOGLE_TTS_API_KEY", "test-only")
    assert all(not p["missing_key"] for p in list_voice_presets("mr") if p["provider"] == "google")
    assert apply_voice_preset({}, "mr", google[0]["id"])["voices"]["mr"]["provider"] == "google"
    assert not any(p["voice"] == "naksh" for p in list_voice_presets("mr"))
    assert any(p["voice"] == "naksh" for p in list_voice_presets("en"))


def test_cloud_synthesis_requests(tmp_path, monkeypatch) -> None:
    from unittest.mock import Mock

    from vlp.audio import tts

    monkeypatch.setenv("GOOGLE_TTS_API_KEY", "google-test")
    monkeypatch.setenv("XAI_API_KEY", "grok-test")
    post = Mock(return_value=b'{"audioContent":"YQ=="}')
    monkeypatch.setattr(tts, "_post_json", post)
    monkeypatch.setattr(tts, "ffmpeg_to_wav", Mock())
    for preset in list_voice_presets("mr"):
        if preset["provider"] == "google":
            voice = tts.Voice("google", preset["voice"])
            tts.GoogleProvider().synth("test", voice, tmp_path / "test.wav")
            _, body, headers = post.call_args.args
            assert headers["X-Goog-Api-Key"] == "google-test"
            assert body["voice"] == {"languageCode": "mr-IN", "name": voice.voice}
            assert ("pitch" in body["audioConfig"]) == ("Wavenet" in voice.voice)
    tts.GrokProvider().synth("Hello", tts.Voice("grok", "naksh"), tmp_path / "test.wav")
    url, body, headers = post.call_args.args
    assert url == "https://api.grok.com/v1/tts"
    assert body["language"] == "en" and body["voice_id"] == "naksh"
    assert headers["Authorization"] == "Bearer grok-test"


def test_batch_cloud_preset_preserves_language_routing(tmp_path) -> None:
    from unittest.mock import Mock

    from vlp.pipeline import Pipeline

    series = Mock(out_dir=tmp_path, voice_preset="mr-google-chirp3-hd-charon")
    assert Pipeline(series, tts_provider="google")._voice_override is None
    assert Pipeline(series, tts_provider="silent")._voice_override == "silent"


def test_gemini_kore_default_and_six_voices(tmp_path, monkeypatch) -> None:
    import base64
    import json
    from unittest.mock import Mock

    import numpy as np

    from vlp.audio import tts

    monkeypatch.setenv("GEMINI_API_KEY", "dummy")
    presets = [p for p in list_voice_presets("mr") if p["provider"] == "gemini"]
    assert [p["voice"] for p in presets] == ["Kore", "Charon", "Algieba", "Orus", "Fenrir", "Sulafat"]
    pcm = (np.sin(np.arange(24000) * 0.1) * 12000).astype("<i2").tobytes()
    audio = {"mimeType": "audio/L16; rate=24000; channels=1", "data": base64.b64encode(pcm).decode()}
    post = Mock(return_value=json.dumps({"candidates": [{"content": {"parts": [{"inlineData": audio}]}}]}).encode())
    monkeypatch.setattr(tts, "_post_json", post)
    engine = tts.TTS(tmp_path)
    for preset in presets:
        style = apply_voice_preset({}, "mr", preset["id"])
        voice = tts.voice_for(style["voices"], "mr", {}, "q")
        path = engine.get("one two three?", voice)
        assert 47000 < len(tts.read_wav(path)) <= 48000
        assert path == engine.get("one two three?", voice)
        config = post.call_args.args[1]["generationConfig"]["speechConfig"]
        assert config["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"] == preset["voice"]
    assert post.call_count == 6


def test_shared_narrator_for_series_languages() -> None:
    from vlp.audio.tts import voice_for
    from vlp.config import DEFAULT_STYLE

    for language in ("mr", "en", "hi"):
        preset = list_voice_presets(language)[0]
        voice = voice_for(DEFAULT_STYLE["voices"], language, {})
        assert voice.voice == preset["voice"] == "mr-IN-AarohiNeural"
        assert voice.rate == preset["rate"] == "+10%"
        assert voice.pitch == preset["pitch"] == "+0Hz"
