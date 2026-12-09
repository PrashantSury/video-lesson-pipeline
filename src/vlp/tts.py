"""Text-to-speech providers behind one small interface, with an on-disk cache.

Providers: edge (default, free, unofficial Microsoft Edge read-aloud service), google (Google Cloud
Text-to-Speech, key-based), elevenlabs (key-based), silent (offline tone stand-in for tests/dry runs).
Every provider returns a WAV file at 48 kHz mono with leading/trailing silence trimmed.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import shutil
import subprocess
import urllib.request
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from vlp.util import log, retry, sha256_bytes

SR = 48000
TRIM = ("silenceremove=start_periods=1:start_threshold=-50dB,areverse,"
        "silenceremove=start_periods=1:start_threshold=-50dB,areverse")


class TTSError(RuntimeError):
    pass


@dataclass(frozen=True)
class Voice:
    provider: str
    voice: str
    rate: str = "+0%"
    pitch: str = "+0Hz"
    volume: str = "+0%"

    def key(self, text: str) -> str:
        return sha256_bytes(f"{self.provider}|{self.voice}|{self.rate}|{self.pitch}|{self.volume}|{text}".encode())[:20]


def voice_for(voices: dict[str, Any], lang: str, overrides: dict[str, str]) -> Voice:
    if lang not in voices:
        raise TTSError(f"no voice configured for language '{lang}' (style.voices.{lang})")
    base = {**voices[lang], **overrides}
    return Voice(str(base.get("provider", "edge")), str(base["voice"]), str(base.get("rate", "+0%")),
                 str(base.get("pitch", "+0Hz")), str(base.get("volume", "+0%")))


def ffmpeg_to_wav(src: Path, dst: Path) -> None:
    subprocess.run(["ffmpeg", "-y", "-nostdin", "-loglevel", "error", "-i", str(src), "-af", TRIM,
                    "-ar", str(SR), "-ac", "1", str(dst)], check=True, timeout=120)


class Provider:
    name = "base"

    def synth(self, text: str, voice: Voice, out_wav: Path) -> None:
        raise NotImplementedError


class EdgeProvider(Provider):
    name = "edge"

    def synth(self, text: str, voice: Voice, out_wav: Path) -> None:
        import edge_tts

        mp3 = out_wav.with_suffix(".part.mp3")

        async def run() -> None:
            comm = edge_tts.Communicate(text, voice.voice, rate=voice.rate, pitch=voice.pitch, volume=voice.volume,
                                        connect_timeout=15, receive_timeout=60)
            await comm.save(str(mp3))

        retry(lambda: asyncio.run(run()), attempts=4, what=f"edge-tts '{text[:30]}'")
        try:
            ffmpeg_to_wav(mp3, out_wav)
        finally:
            mp3.unlink(missing_ok=True)


def _post_json(url: str, body: dict[str, Any], headers: dict[str, str], timeout: int = 60) -> bytes:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _percent(value: str) -> float:
    return float(value.rstrip("%")) / 100


class GoogleProvider(Provider):
    """Google Cloud TTS REST API. Set GOOGLE_TTS_API_KEY. Voices e.g. mr-IN-Wavenet-A, mr-IN-Chirp3-HD-*."""

    name = "google"

    def synth(self, text: str, voice: Voice, out_wav: Path) -> None:
        key = os.environ.get("GOOGLE_TTS_API_KEY")
        if not key:
            raise TTSError("GOOGLE_TTS_API_KEY is not set (put it in .env)")
        lang = "-".join(voice.voice.split("-")[:2])
        body = {"input": {"text": text}, "voice": {"languageCode": lang, "name": voice.voice},
                "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": SR,
                                "speakingRate": round(1 + _percent(voice.rate), 3),
                                "pitch": float(voice.pitch.rstrip("Hz")) / 10}}
        raw = retry(lambda: _post_json("https://texttospeech.googleapis.com/v1/text:synthesize",
                                       body, {"X-Goog-Api-Key": key}), what="google-tts")
        tmp = out_wav.with_suffix(".part.wav")
        tmp.write_bytes(base64.b64decode(json.loads(raw)["audioContent"]))
        try:
            ffmpeg_to_wav(tmp, out_wav)
        finally:
            tmp.unlink(missing_ok=True)


class ElevenLabsProvider(Provider):
    """ElevenLabs REST API. Set ELEVENLABS_API_KEY; `voice` is the ElevenLabs voice id."""

    name = "elevenlabs"

    def synth(self, text: str, voice: Voice, out_wav: Path) -> None:
        key = os.environ.get("ELEVENLABS_API_KEY")
        if not key:
            raise TTSError("ELEVENLABS_API_KEY is not set (put it in .env)")
        body = {"text": text, "model_id": os.environ.get("ELEVENLABS_MODEL", "eleven_multilingual_v2"),
                "voice_settings": {"speed": round(1 + _percent(voice.rate), 3)}}
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice.voice}?output_format=mp3_44100_128"
        raw = retry(lambda: _post_json(url, body, {"xi-api-key": key}), what="elevenlabs-tts")
        tmp = out_wav.with_suffix(".part.mp3")
        tmp.write_bytes(raw)
        try:
            ffmpeg_to_wav(tmp, out_wav)
        finally:
            tmp.unlink(missing_ok=True)


class SilentProvider(Provider):
    """Offline stand-in: a soft tone whose length follows the text. Never use for real videos."""

    name = "silent"

    def synth(self, text: str, voice: Voice, out_wav: Path) -> None:
        seconds = max(0.4, len(text) * 0.065 / max(0.5, 1 + _percent(voice.rate)))
        t = np.arange(int(seconds * SR)) / SR
        sig = 0.25 * np.sin(2 * np.pi * 180 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 3 * t))
        write_wav(out_wav, sig.astype(np.float32))


PROVIDERS: dict[str, type[Provider]] = {p.name: p for p in (EdgeProvider, GoogleProvider, ElevenLabsProvider,
                                                            SilentProvider)}


class TTS:
    def __init__(self, cache_dir: Path, force_provider: str | None = None):
        self.cache_dir = Path(cache_dir)
        self.force_provider = force_provider
        self._providers: dict[str, Provider] = {}

    def _provider(self, name: str) -> Provider:
        name = self.force_provider or name
        if name not in PROVIDERS:
            raise TTSError(f"unknown TTS provider '{name}' (available: {', '.join(PROVIDERS)})")
        if name not in self._providers:
            self._providers[name] = PROVIDERS[name]()
        return self._providers[name]

    def path_for(self, text: str, voice: Voice) -> Path:
        provider = self.force_provider or voice.provider
        v = Voice(provider, voice.voice, voice.rate, voice.pitch, voice.volume)
        return self.cache_dir / f"{v.key(text)}.wav"

    def get(self, text: str, voice: Voice) -> Path:
        out = self.path_for(text, voice)
        if out.is_file() and out.stat().st_size > 44:
            return out
        if shutil.which("ffmpeg") is None:
            raise TTSError("ffmpeg not found on PATH (run `vlp doctor`)")
        out.parent.mkdir(parents=True, exist_ok=True)
        part = out.with_suffix(".tmp.wav")
        log.debug("tts %s %s: %s", voice.provider, voice.voice, text[:50])
        self._provider(voice.provider).synth(text, voice, part)
        os.replace(part, out)
        return out


def write_wav(path: Path, x: np.ndarray) -> None:
    x = np.clip(x, -1, 1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((x * 32767).astype(np.int16).tobytes())


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path)) as w:
        if w.getframerate() != SR or w.getnchannels() != 1:
            raise TTSError(f"{path}: expected {SR} Hz mono")
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
