"""Offline transcription of the rendered mix for G1b."""

import os
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np


@lru_cache(maxsize=1)
def _model(directory: Path) -> Any:
    from faster_whisper import WhisperModel

    return WhisperModel(str(directory), device="cpu", compute_type="int8", local_files_only=True)


def transcribe_mix(wav: Path, language: str) -> tuple[str | None, dict[str, Any]]:
    directory = Path(os.getenv("VLP_ASR_MODEL") or "build/asr-tiny").expanduser()
    lang = language.lower().replace("_", "-").split("-")[0] or None
    info: dict[str, Any] = {"model": directory.name, "language": lang}
    if not wav.is_file():
        return None, {**info, "status": "missing_audio"}
    # Without a tokenizer, faster-whisper can attempt a separate Hub download.
    if not all((directory / name).is_file() for name in ("model.bin", "tokenizer.json")):
        return None, {**info, "status": "missing_model", "detail": "Set VLP_ASR_MODEL to a local model directory."}
    try:
        model = _model(directory.resolve())
        # Supply Whisper's 16 kHz waveform directly across PyAV versions.
        pcm = subprocess.run(
            ["ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(wav),
             "-ar", "16000", "-ac", "1", "-f", "f32le", "pipe:1"],
            capture_output=True, check=True, timeout=120,
        ).stdout
        segments, _ = model.transcribe(
            np.frombuffer(pcm, dtype="<f4"), language=lang, vad_filter=True, condition_on_previous_text=False,
        )
        # Decoding is lazy. Never accept a partial result after an inference error.
        text = " ".join(s.text.strip() for s in segments if s.text.strip())
    except Exception as exc:
        return None, {**info, "status": "error", "detail": f"{type(exc).__name__}: {exc}"}
    if not any(char.isalnum() for char in text):
        return None, {**info, "status": "no_speech"}
    return text, {**info, "status": "transcribed", "text": text}
