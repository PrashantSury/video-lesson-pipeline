"""Text-to-speech providers behind one small interface, with an on-disk cache.

Providers: edge (default, free, unofficial Microsoft Edge read-aloud service), google (Google Cloud
Text-to-Speech), gemini (Flash TTS), grok, elevenlabs and silent (offline test tone).
Every provider returns a WAV file at 48 kHz mono with leading/trailing silence trimmed.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
import wave
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np

from vlp.config import ASSETS_DIR
from vlp.util import log, retry, sha256_bytes

SR = 48000
TRIM = ("silenceremove=start_periods=1:start_threshold=-50dB,areverse,"
        "silenceremove=start_periods=1:start_threshold=-50dB,areverse")


_ULAT_PAUSE_RE = re.compile(r"(?<![\u0900-\u097F])उलट\s+(अर्थ|अर्थाचा|अर्थाची|अर्थाचे|असतात|असतो|असते)(?![\u0900-\u097F])")


def marathi_tts_readable(text: str, voice_name: str = "") -> str:
    """Add a short pause after 'उलट' so Edge TTS does not blur it into the next word.

    Only the audio text changes; captions and slide text keep the original wording.
    Skipped for non-Marathi voices.
    """
    if not text or "उलट" not in text:
        return text
    if voice_name and not voice_name.lower().startswith("mr"):
        return text
    return _ULAT_PAUSE_RE.sub(r"उलट, \1", text)


class TTSError(RuntimeError):
    pass


@dataclass(frozen=True)
class Voice:
    provider: str
    voice: str
    rate: str = "+0%"
    pitch: str = "+0Hz"
    volume: str = "+0%"
    style: str = "n"
    lift: int = 0  # Hz added to the last two words of a question (style q)

    def key(self, text: str) -> str:
        # rate and pitch are in the key, so changing any voice setting re-synthesises automatically
        return sha256_bytes(f"{self.provider}|{self.voice}|{self.rate}|{self.pitch}|{self.volume}|"
                            f"{self.style}|{self.lift}|{text}".encode())[:20]


def _num(value: Any) -> int:
    return int(round(float(str(value).replace("%", "").replace("Hz", "").strip() or 0)))


def voice_for(voices: dict[str, Any], lang: str, overrides: dict[str, str], style: str = "n") -> Voice:
    """Voice settings for a phrase: base + the style's rate/pitch offsets. An explicit rate/pitch
    override on the phrase replaces the base value for that key (the style offset is skipped)."""
    if lang not in voices:
        raise TTSError(f"no voice configured for language '{lang}' (style.voices.{lang})")
    base = voices[lang]
    st = (base.get("styles") or {}).get(style, {})
    rate = f"{_num(base.get('rate', '+0%')) + _num(st.get('rate', 0)):+d}%" if "rate" not in overrides \
        else str(overrides["rate"])
    pitch = f"{_num(base.get('pitch', '+0Hz')) + _num(st.get('pitch', 0)):+d}Hz" if "pitch" not in overrides \
        else str(overrides["pitch"])
    merged = {**base, **overrides}
    return Voice(str(merged.get("provider", "edge")), str(merged["voice"]), rate, pitch,
                 str(merged.get("volume", "+0%")), style, _num(st.get("lift", 0)) if style == "q" else 0)


def ffmpeg_to_wav(src: Path, dst: Path) -> None:
    subprocess.run(["ffmpeg", "-y", "-nostdin", "-loglevel", "error", "-i", str(src), "-af", TRIM,
                    "-ar", str(SR), "-ac", "1", str(dst)], check=True, timeout=120)


class Provider:
    name = "base"

    def synth(self, text: str, voice: Voice, out_wav: Path) -> None:
        raise NotImplementedError


def words_path_for(wav_path: Path) -> Path:
    """Sidecar JSON path storing real WordBoundary timestamps for a cached WAV file."""
    return wav_path.with_suffix(".words.json")


def read_words(wav_path: Path) -> list[dict[str, Any]]:
    """Read cached word-boundary timestamps ({word, t0, t1} in seconds), or [] when absent."""
    sidecar = words_path_for(wav_path)
    if not sidecar.is_file():
        return []
    try:
        raw = json.loads(sidecar.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        word = str(item.get("word") or "").strip()
        try:
            t0 = float(item["t0"])
            t1 = float(item["t1"])
        except (KeyError, TypeError, ValueError):
            continue
        if word and t1 >= t0 >= 0.0:
            out.append({"word": word, "t0": round(t0, 4), "t1": round(t1, 4)})
    return out


def write_words(wav_path: Path, words: list[dict[str, Any]]) -> None:
    """Atomically write word-boundary timestamps to the WAV sidecar file."""
    sidecar = words_path_for(wav_path)
    tmp = sidecar.with_suffix(".words.tmp")
    tmp.write_text(json.dumps(words, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, sidecar)


def align_words_to_wav(words: list[dict[str, Any]], wav_duration: float) -> list[dict[str, Any]]:
    """Shift raw Edge TTS WordBoundary timestamps to match leading-silence-trimmed WAV duration."""
    if not words or wav_duration <= 0.0:
        return []
    first_t0 = max(0.0, float(words[0]["t0"]))
    last_t1 = float(words[-1]["t1"])
    shift = min(first_t0, max(0.0, last_t1 - wav_duration))
    aligned: list[dict[str, Any]] = []
    for item in words:
        t0 = max(0.0, min(wav_duration, float(item["t0"]) - shift))
        t1 = max(t0, min(wav_duration, float(item["t1"]) - shift))
        word = str(item.get("word") or "").strip()
        if word:
            aligned.append({"word": word, "t0": round(t0, 4), "t1": round(t1, 4)})
    return aligned


_SINGLE_LETTER_RE = re.compile(
    r"(?<![\u0900-\u097F])([\u0905-\u0939])(?![\u0900-\u097F])"
    r"(?=\s*[,.:;!?)'\"]|\s*$)"
)
_PUNCT_ONLY_RE = re.compile(r"^[\s,.:;!?()'\"—–-]+$")
_LETTER_RATE = "-35%"
_LETTER_PITCH = "+8Hz"
_LETTER_VOLUME = "+30%"
_LETTER_GAP_S = 0.28


def split_individual_letters(text: str) -> list[tuple[str, bool]]:
    """Split text into ``(chunk, is_individual_letter)`` tuples for clear, slow letter TTS.

    Only isolates standalone Devanagari letters used as labels or sequences (e.g. ``अ.``,
    ``क, ब, अ, ड``, ``'क'``) without adding any extra words.
    """
    if not text or not _SINGLE_LETTER_RE.search(text):
        return [(text, False)]
    parts: list[tuple[str, bool]] = []
    pos = 0
    for m in _SINGLE_LETTER_RE.finditer(text):
        if m.start() > pos:
            parts.append((text[pos:m.start()], False))
        parts.append((m.group(1), True))
        pos = m.end()
    if pos < len(text):
        parts.append((text[pos:], False))
    if not any(is_letter for _, is_letter in parts):
        return [(text, False)]
    return parts


class EdgeProvider(Provider):
    name = "edge"

    def _synth_segment(self, text: str, voice: Voice, out_wav: Path) -> list[dict[str, Any]]:
        import edge_tts

        mp3 = out_wav.with_suffix(".part.mp3")

        async def run() -> list[dict[str, Any]]:
            collected: list[dict[str, Any]] = []
            comm = edge_tts.Communicate(
                text,
                voice.voice,
                rate=voice.rate,
                pitch=voice.pitch,
                volume=voice.volume,
                boundary="WordBoundary",
                connect_timeout=15,
                receive_timeout=60,
            )
            with mp3.open("wb") as handle:
                async for chunk in comm.stream():
                    ctype = chunk.get("type")
                    if ctype == "audio" and chunk.get("data"):
                        handle.write(chunk["data"])
                    elif ctype == "WordBoundary":
                        word_txt = str(chunk.get("text") or "").strip()
                        offset_s = float(chunk.get("offset") or 0) / 10_000_000.0
                        dur_s = float(chunk.get("duration") or 0) / 10_000_000.0
                        if word_txt:
                            collected.append({
                                "word": word_txt,
                                "t0": offset_s,
                                "t1": offset_s + max(0.0, dur_s),
                            })
            return collected

        raw_words = retry(lambda: asyncio.run(run()), attempts=4, what=f"edge-tts '{text[:30]}'")
        try:
            ffmpeg_to_wav(mp3, out_wav)
        finally:
            mp3.unlink(missing_ok=True)
        return raw_words

    def synth(self, text: str, voice: Voice, out_wav: Path) -> None:
        text = marathi_tts_readable(text, voice.voice)
        parts = split_individual_letters(text)
        if len(parts) == 1 and not parts[0][1]:
            raw_words = self._synth_segment(text, voice, out_wav)
            if raw_words and out_wav.is_file():
                try:
                    wav_dur = len(read_wav(out_wav)) / SR
                    aligned = align_words_to_wav(raw_words, wav_dur)
                    if aligned:
                        write_words(out_wav, aligned)
                except (OSError, TTSError, wave.Error):
                    log.debug("could not save word boundaries for %s", out_wav.name)
            return

        # Synthesize individual letters slowly with clear pitch and loudness; keep surrounding words normal.
        letter_voice = replace(voice, rate=_LETTER_RATE, pitch=_LETTER_PITCH, volume=_LETTER_VOLUME)
        chunks: list[np.ndarray] = []
        merged_words: list[dict[str, Any]] = []
        offset = 0.0
        gap = np.zeros(int(SR * _LETTER_GAP_S), dtype=np.float32)
        for idx, (seg_text, is_letter) in enumerate(parts):
            cleaned = seg_text.strip()
            if not cleaned or _PUNCT_ONLY_RE.fullmatch(cleaned):
                continue
            seg_wav = out_wav.with_name(f"{out_wav.stem}.seg{idx}.wav")
            cached_letter = (ASSETS_DIR / "letters" / "mr" / f"{cleaned}.wav") if is_letter else None
            seg_words: list[dict[str, Any]]
            if cached_letter is not None and cached_letter.is_file():
                pcm = read_wav(cached_letter)
                seg_dur = len(pcm) / SR
                seg_words = [{"word": cleaned, "t0": 0.0, "t1": seg_dur}]
            else:
                try:
                    seg_words = self._synth_segment(
                        cleaned,
                        letter_voice if is_letter else voice,
                        seg_wav,
                    )
                    pcm = read_wav(seg_wav)
                finally:
                    seg_wav.unlink(missing_ok=True)
                if is_letter:
                    pk = float(np.max(np.abs(pcm))) if len(pcm) else 0.0
                    if pk > 0.01:
                        pcm = pcm * min(3.0, 0.80 / pk)
                seg_dur = len(pcm) / SR
            for w in seg_words:
                merged_words.append({
                    "word": w["word"],
                    "t0": offset + float(w["t0"]),
                    "t1": offset + float(w["t1"]),
                })
            chunks.append(pcm)
            offset += seg_dur
            if is_letter or idx < len(parts) - 1:
                chunks.append(gap)
                offset += _LETTER_GAP_S
        if not chunks:
            raw_words = self._synth_segment(text, voice, out_wav)
            return
        write_wav(out_wav, np.concatenate(chunks))
        if merged_words:
            try:
                aligned = align_words_to_wav(merged_words, offset)
                if aligned:
                    write_words(out_wav, aligned)
            except (OSError, TTSError, wave.Error):
                log.debug("could not save merged word boundaries for %s", out_wav.name)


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
        body: dict[str, Any] = {"input": {"text": text}, "voice": {"languageCode": lang, "name": voice.voice},
                "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": SR,
                                "speakingRate": round(1 + _percent(voice.rate), 3),
                                "pitch": float(voice.pitch.rstrip("Hz")) / 10}}
        if "-Chirp3-HD-" in voice.voice:
            body["audioConfig"].pop("pitch")
            body["audioConfig"].pop("speakingRate")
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


GEMINI_MODEL = "gemini-3.1-flash-tts-preview"
GEMINI_VOICES = ("Kore", "Charon", "Algieba", "Orus", "Fenrir", "Sulafat")


class GeminiProvider(Provider):
    """Gemini Flash TTS returns mono signed 16-bit little-endian PCM."""

    name = "gemini"

    def synth(self, text: str, voice: Voice, out_wav: Path) -> None:
        key = os.getenv("GEMINI_API_KEY")
        if not key:
            raise TTSError("Set GEMINI_API_KEY in .env and restart VLP.")
        if voice.voice not in GEMINI_VOICES:
            raise TTSError("Select a Gemini narration voice for this language.")
        prompt = ("Read only the following Marathi lesson in a warm, natural Maharashtrian "
                  "schoolteacher voice at a measured pace, pausing briefly after the question.\n")
        body = {"contents": [{"parts": [{"text": prompt + text}]}],
                "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {
                    "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice.voice}}}}}
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
        for attempt in range(2):
            try:
                raw = _post_json(url, body, {"x-goog-api-key": key})
                break
            except urllib.error.HTTPError as exc:
                if exc.code == 429:
                    if attempt == 0:
                        time.sleep(60)
                        continue
                    raise TTSError("Gemini speech quota reached. Retry later or select an Edge voice.") from exc
                raise TTSError(f"Gemini speech request failed (HTTP {exc.code}). Check API access.") from exc
        try:
            candidate = json.loads(raw)["candidates"][0]
            if candidate.get("finishReason", "STOP") != "STOP":
                raise ValueError("Incomplete speech")
            audio = next(part["inlineData"] for part in candidate["content"]["parts"] if "inlineData" in part)
            mime = audio["mimeType"].lower().replace(" ", "").split(";")
            pcm = base64.b64decode(audio["data"], validate=True)
            if (mime[0] != "audio/l16" or "rate=24000" not in mime or not pcm or len(pcm) % 2
                    or any(m.startswith("channels=") and m != "channels=1" for m in mime)):
                raise ValueError("Invalid PCM")
        except (KeyError, IndexError, StopIteration, TypeError, ValueError) as exc:
            raise TTSError("Gemini did not return complete speech audio.") from exc
        tmp = out_wav.with_suffix(".pcm.wav")
        try:
            with wave.open(str(tmp), "wb") as wav:
                wav.setparams((1, 2, 24000, 0, "NONE", "NONE"))
                wav.writeframes(pcm)
            ffmpeg_to_wav(tmp, out_wav)
            if not read_wav(out_wav).size:
                raise TTSError("Gemini returned silent audio.")
        finally:
            tmp.unlink(missing_ok=True)


class GrokProvider(Provider):
    """Naksh for English narration."""

    name = "grok"

    def synth(self, text: str, voice: Voice, out_wav: Path) -> None:
        key = os.environ.get("XAI_API_KEY")
        if not key:
            raise TTSError("Set XAI_API_KEY in .env for Grok speech")
        if voice.voice != "naksh" or any("\u0900" <= ch <= "\u097f" for ch in text):
            raise TTSError("Grok Naksh is configured for English only")
        body = {"text": text, "voice_id": voice.voice, "language": "en",
                "speed": max(0.7, min(1.5, 1 + _percent(voice.rate)))}
        raw = _post_json("https://api.grok.com/v1/tts", body, {"Authorization": f"Bearer {key}"})
        tmp = out_wav.with_suffix(".part.mp3")
        try:
            tmp.write_bytes(raw)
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


PROVIDERS: dict[str, type[Provider]] = {p.name: p for p in (EdgeProvider, GoogleProvider, GeminiProvider, GrokProvider,
                                                            ElevenLabsProvider,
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

    def _effective_voice(self, voice: Voice) -> Voice:
        provider = self.force_provider or voice.provider
        resolved = voice.voice
        if provider == "edge" and not re.match(r"^[a-z]{2}-[A-Z]{2}-\S+Neural$", resolved):
            # Overriding a cloud provider (e.g. Gemini 'Kore') with --tts edge must map to an Edge voice.
            resolved = "mr-IN-AarohiNeural" if voice.provider == "gemini" else "en-IN-NeerjaNeural"
            if resolved == "mr-IN-AarohiNeural":
                rate, pitch = "+21%", "-30Hz"
            else:
                rate, pitch = "-10%", "+0Hz"
            return replace(voice, provider=provider, voice=resolved, rate=rate, pitch=pitch)
        return replace(voice, provider=provider)

    def path_for(self, text: str, voice: Voice) -> Path:
        v = self._effective_voice(voice)
        if v.provider == "gemini":
            return self.cache_dir / (sha256_bytes(f"{GEMINI_MODEL}|mr-v1|{v.voice}|{text}".encode()) + ".wav")
        if v.provider == "edge":
            # key on the spoken form so a readability change re-synthesises cached phrases
            text = marathi_tts_readable(text, v.voice)
        return self.cache_dir / f"{v.key(text)}.wav"

    def get(self, text: str, voice: Voice) -> Path:
        voice = self._effective_voice(voice)
        out = self.path_for(text, voice)
        if out.is_file() and out.stat().st_size > 44:
            return out
        if shutil.which("ffmpeg") is None:
            raise TTSError("ffmpeg not found on PATH (run `vlp doctor`)")
        out.parent.mkdir(parents=True, exist_ok=True)
        part = out.with_suffix(".tmp.wav")
        log.debug("tts %s %s %s %s: %s", voice.provider, voice.voice, voice.rate, voice.pitch, text[:50])
        words = text.rstrip("?").split()
        if voice.provider == "gemini":
            self._provider("gemini").synth(text, voice, part)
        elif voice.style == "q" and voice.lift and len(words) >= 3:
            # question lift: the last two words are spoken 4% slower and `lift` Hz higher
            head, tail = " ".join(words[:-2]), " ".join(words[-2:]) + "?"
            lifted = replace(voice, rate=f"{_num(voice.rate) - 4:+d}%", pitch=f"{_num(voice.pitch) + voice.lift:+d}Hz")
            a, b = part.with_suffix(".a.wav"), part.with_suffix(".b.wav")
            provider = self._provider(voice.provider)
            provider.synth(head, voice, a)
            provider.synth(tail, lifted, b)
            head_audio = read_wav(a)
            tail_audio = read_wav(b)
            head_words = read_words(a)
            tail_words = read_words(b)
            write_wav(part, np.concatenate([head_audio, np.zeros(int(0.05 * SR), np.float32), tail_audio]))
            if head_words or tail_words:
                tail_shift = len(head_audio) / SR + 0.05
                combined = [
                    *head_words,
                    *[{"word": w["word"], "t0": round(w["t0"] + tail_shift, 4), "t1": round(w["t1"] + tail_shift, 4)}
                      for w in tail_words],
                ]
                write_words(out, combined)
            a.unlink(missing_ok=True)
            b.unlink(missing_ok=True)
            words_path_for(a).unlink(missing_ok=True)
            words_path_for(b).unlink(missing_ok=True)
        elif voice.style == "q" and voice.lift:
            lifted = replace(voice, pitch=f"{_num(voice.pitch) + voice.lift:+d}Hz")
            self._provider(voice.provider).synth(text, lifted, part)
            part_words = words_path_for(part)
            if part_words.is_file():
                os.replace(part_words, words_path_for(out))
        else:
            self._provider(voice.provider).synth(text, voice, part)
            part_words = words_path_for(part)
            if part_words.is_file():
                os.replace(part_words, words_path_for(out))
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
