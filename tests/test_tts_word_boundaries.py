"""Tests for Edge TTS WordBoundary capture, sidecar caching, timeline shift, and compositor sync."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import numpy as np

from vlp.audio import tts
from vlp.render.compositor import _word_time, resolve_sync_words
from vlp.render.layouts import Element


def test_align_words_to_wav_handles_leading_silence_and_clamping() -> None:
    raw = [
        {"word": "दिवस", "t0": 0.15, "t1": 0.55},
        {"word": "रात्र", "t0": 0.90, "t1": 1.35},
    ]
    aligned = tts.align_words_to_wav(raw, wav_duration=1.20)
    assert aligned[0]["t0"] == 0.0
    assert aligned[0]["t1"] == 0.4
    assert aligned[1]["t0"] == 0.75
    assert aligned[1]["t1"] == 1.2


def test_words_sidecar_roundtrip_and_corrupt_fallback(tmp_path: Path) -> None:
    wav = tmp_path / "abc.wav"
    assert tts.read_words(wav) == []
    words = [{"word": "दिवस", "t0": 0.0, "t1": 0.42}, {"word": "रात्र", "t0": 0.85, "t1": 1.3}]
    tts.write_words(wav, words)
    assert tts.read_words(wav) == words

    tts.words_path_for(wav).write_text("{not-json", encoding="utf-8")
    assert tts.read_words(wav) == []


def test_edge_provider_streams_audio_and_saves_word_boundaries(tmp_path: Path, monkeypatch: Any) -> None:
    import edge_tts

    captured_kwargs: dict[str, Any] = {}

    class FakeCommunicate:
        def __init__(self, text: str, voice: str, **kwargs: Any) -> None:
            captured_kwargs["text"] = text
            captured_kwargs["voice"] = voice
            captured_kwargs.update(kwargs)

        async def stream(self) -> Any:
            await asyncio.sleep(0)
            yield {"type": "audio", "data": b"FAKE-MP3"}
            yield {"type": "WordBoundary", "text": "दिवस", "offset": 1_000_000, "duration": 4_000_000}
            yield {"type": "WordBoundary", "text": "रात्र", "offset": 8_000_000, "duration": 3_500_000}

    def fake_ffmpeg_to_wav(_src: Path, dst: Path) -> None:
        tts.write_wav(dst, np.zeros(int(1.2 * tts.SR), dtype=np.float32))

    monkeypatch.setattr(edge_tts, "Communicate", FakeCommunicate)
    monkeypatch.setattr(tts, "ffmpeg_to_wav", fake_ffmpeg_to_wav)

    out_wav = tmp_path / "phrase.wav"
    voice = tts.Voice("edge", "mr-IN-AarohiNeural")
    tts.EdgeProvider().synth("दिवस आणि रात्र", voice, out_wav)

    assert captured_kwargs["boundary"] == "WordBoundary"
    saved = tts.read_words(out_wav)
    assert len(saved) == 2
    assert saved[0]["word"] == "दिवस"
    assert saved[1]["word"] == "रात्र"
    assert saved[1]["t0"] > saved[0]["t0"]


def test_word_time_prefers_real_word_boundaries_over_char_estimate() -> None:
    # Real word boundary says "रात्र" starts at 1.92s even though char offset would estimate ~1.5s
    segs = [
        {
            "t0": 1.0,
            "t1": 2.2,
            "text": "दिवस आणि रात्र",
            "words": [
                {"word": "दिवस", "t0": 1.05, "t1": 1.40},
                {"word": "आणि", "t0": 1.45, "t1": 1.70},
                {"word": "रात्र।", "t0": 1.92, "t1": 2.18},
            ],
        }
    ]
    assert _word_time(segs, "दिवस") == 1.05
    assert _word_time(segs, "रात्र", not_before=1.05) == 1.92

    # Fallback works identically when real boundaries are absent
    legacy_segs = [{"t0": 1.0, "t1": 2.2, "text": "दिवस आणि रात्र"}]
    est = _word_time(legacy_segs, "रात्र")
    assert est is not None and 1.5 < est < 1.9

    # resolve_sync_words uses the real boundary timestamps
    el = Element("pair1", "b1", 0, 0, lambda _v: None, sync_words=("दिवस", "रात्र"))  # type: ignore[arg-type]
    cues: dict[str, Any] = {"b1": 1.0}
    resolve_sync_words([el], cues, {"start": 0.0, "segs": segs})
    assert cues["_sync:pair1"] == 1.05
    assert cues["_sync:pair1:r"] == 1.92
