"""Tests for platform-wide voice presets catalog."""

from __future__ import annotations

from vlp.audio.voice_presets import apply_voice_preset, get_voice_preset, list_voice_presets


def test_list_voice_presets_covers_marathi_english_hindi() -> None:
    mr = list_voice_presets("mr")
    en = list_voice_presets("en")
    hi = list_voice_presets("hi")
    assert len(mr) == 5
    assert len(en) >= 4
    assert len(hi) >= 4
    # Natural default replaces the rushed +21% / -30Hz config.
    assert mr[0]["id"] == "mr-aarohi-natural"
    assert mr[0]["rate"] == "+0%"
    assert mr[0]["pitch"] == "+0Hz"
    # Includes both female and male options for Marathi.
    voices = {p["voice"] for p in mr}
    assert "mr-IN-AarohiNeural" in voices
    assert "mr-IN-ManoharNeural" in voices


def test_apply_voice_preset_does_not_mutate_original_style() -> None:
    orig = {"voices": {"mr": {"provider": "edge", "voice": "mr-IN-AarohiNeural", "rate": "+21%", "pitch": "-30Hz"}}}
    updated = apply_voice_preset(orig, "mr", "mr-manohar-natural")
    assert orig["voices"]["mr"]["voice"] == "mr-IN-AarohiNeural"
    assert updated["voices"]["mr"]["voice"] == "mr-IN-ManoharNeural"
    assert updated["voices"]["mr"]["rate"] == "+0%"
    assert updated["voices"]["mr"]["pitch"] == "+0Hz"
    assert get_voice_preset("does-not-exist") is None
