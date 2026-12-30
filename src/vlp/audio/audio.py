"""Narration timeline, generated background music with ducking, mixing and loudness normalisation.

Ported from the working MSCE pipeline: per-phrase voices with caching, music ducked about 28 dB
under speech (22 dB in gaps), thinking-timer ticks, two-pass ffmpeg loudnorm to -14 LUFS with a
-1.5 dBTP ceiling and a final gain trim so the result lands on target.
"""

from __future__ import annotations

import json
import math
import re
import subprocess
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np

from vlp.audio.speech import resolve
from vlp.audio.tts import SR, TTS, read_wav, read_words, voice_for, write_wav
from vlp.lessons.lesson import Lesson, Speech

_RATE_PERCENT_RE = re.compile(r"^\s*([+-]?\d+(?:\.\d+)?)%\s*$")


def _rate_percent(value: str) -> float:
    match = _RATE_PERCENT_RE.fullmatch(value)
    if match is None:
        raise ValueError(f"speech rate must be a percentage, got {value!r}")
    return float(match.group(1))


def resolve_delivery_pacing(
    lesson_or_meta: Mapping[str, Any] | Lesson,
    default_pause_sec: float = 0.35,
    default_rate: str = "+0%",
) -> tuple[float, str]:
    """Resolve style delivery policy pacing over existing timer and voice defaults."""
    data = lesson_or_meta.data if isinstance(lesson_or_meta, Lesson) else lesson_or_meta
    policy_raw = data.get("delivery_policy")
    if not isinstance(policy_raw, Mapping):
        meta = data.get("meta")
        policy_raw = meta.get("delivery_policy") if isinstance(meta, Mapping) else None
    if not isinstance(policy_raw, Mapping):
        return default_pause_sec, default_rate

    pause = policy_raw.get("thinking_pause_sec", default_pause_sec)
    if isinstance(pause, bool) or not isinstance(pause, (int, float)) or not math.isfinite(pause) or pause < 0:
        raise ValueError("delivery_policy.thinking_pause_sec must be a finite non-negative number")

    rate_offset = policy_raw.get("speech_rate_offset")
    if rate_offset is None:
        rate = default_rate
    elif not isinstance(rate_offset, str):
        raise ValueError("delivery_policy.speech_rate_offset must be a percentage string")
    else:
        rate = f"{int(round(_rate_percent(default_rate) + _rate_percent(rate_offset))):+d}%"
    return float(pause), rate


_ROLE_PROSODY: dict[str, tuple[int, int]] = {
    # (rate_delta_pct, pitch_delta_hz)
    "intro": (2, 2),
    "q": (1, 2),
    "ex": (-3, 0),
    "ans": (-2, 3),
    "recap": (-1, 1),
    "n": (0, 0),
}


def _pitch_hz(raw: str) -> int:
    text = (raw or "+0Hz").strip().lower().removesuffix("hz")
    try:
        return int(round(float(text)))
    except ValueError:
        return 0


def build_voice_prosody(
    role: str,
    *,
    base_rate: str = "+0%",
    base_pitch: str = "+0Hz",
    delivery_policy: Mapping[str, Any] | None = None,
) -> tuple[str, str]:
    """Compute warm role-based Edge TTS (rate, pitch) without altering legacy cache defaults."""
    role_key = (role or "n").strip().lower()
    r_delta, p_delta = _ROLE_PROSODY.get(role_key, (0, 0))
    policy_rate = 0.0
    if isinstance(delivery_policy, Mapping):
        raw_offset = delivery_policy.get("speech_rate_offset")
        if isinstance(raw_offset, str):
            policy_rate = _rate_percent(raw_offset)
    total_rate = int(round(_rate_percent(base_rate) + policy_rate + r_delta))
    total_pitch = _pitch_hz(base_pitch) + p_delta
    return f"{total_rate:+d}%", f"{total_pitch:+d}Hz"


def _default_pause(it: Speech, p: dict[str, Any]) -> float:
    """Pause owed after a segment: explicit `|x` / pause_after, else by style, else by last character."""
    if it.pause_after is not None:
        return float(it.pause_after)
    if it.style in p.get("by_style", {}):
        return float(p["by_style"][it.style])
    return float(p["sentence_end"] if it.text.rstrip()[-1:] in ".?!।" else p["phrase"])


def frame_align(t: float, fps: int) -> float:
    """Round a time up to a whole video frame, so every slide (chunk) is a whole number of frames long."""
    return math.ceil(t * fps - 1e-6) / fps


def build_timeline(lesson: Lesson, style: dict[str, Any], tts: TTS,
                   custom: dict[int, tuple[int, np.ndarray]] | None = None) -> tuple[dict[str, Any], np.ndarray]:
    """Per-segment pause model: each spoken segment owes a pause that is paid when the next thing
    starts (a cue, a timer or the end of the slide caps it), scaled by pauses.scale.

    Every slide starts and ends on a whole video frame, so a slide's video chunk has a length that depends
    only on that slide. `custom` maps a 0-based slide index to (frames, mono audio at 48 kHz) of a
    replacement clip: that slide is exactly the clip, with the clip's own sound instead of narration."""
    p = style["pauses"]
    voices = style["voices"]
    fps = int(style["video"]["fps"])
    custom = custom or {}
    scale = float(p.get("scale", 1.0))
    words = lesson.data.get("translit") or {}
    spoken_mr = lesson.data.get("spoken_mr") or {}
    t = 0.0 if 0 in custom else frame_align(float(p["lead"]), fps)
    slides: list[dict[str, Any]] = []
    chunks: list[tuple[float, np.ndarray]] = []
    for idx, slide in enumerate(lesson.slides):
        start = t
        if idx in custom:
            frames, clip_audio = custom[idx]
            chunks.append((t, clip_audio))
            t = start + frames / fps
            slides.append({"start": start, "end": t, "cues": {}, "segs": [], "timers": [], "custom": True})
            continue
        cues: dict[str, float] = {}
        segs: list[dict[str, Any]] = []
        timers: list[tuple[float, float]] = []
        delivery_source: Mapping[str, Any] = (
            slide if isinstance(slide.get("delivery_policy"), Mapping) else lesson.data
        )
        carry = 0.0
        prev: tuple[Speech, str] | None = None
        for it in lesson.items(slide):
            if isinstance(it, Speech):
                vlang, text = resolve(it.lang, it.text, style, words, base_lang=lesson.language, lesson_spoken=spoken_mr)
                if prev is not None and prev[1] != vlang and prev[0].pause_after is None \
                        and prev[0].style not in p.get("by_style", {}):
                    carry = float(p["lang_switch"]) * scale  # optional `en:` voice switch
                t += carry
                voice = voice_for(voices, vlang, it.overrides, it.style)
                if "rate" not in it.overrides:
                    raw_policy = delivery_source.get("delivery_policy") if isinstance(delivery_source, Mapping) else None
                    if not isinstance(raw_policy, Mapping) and isinstance(delivery_source, Mapping):
                        meta_map = delivery_source.get("meta")
                        raw_policy = meta_map.get("delivery_policy") if isinstance(meta_map, Mapping) else None
                    if isinstance(raw_policy, Mapping):
                        prosody_rate, prosody_pitch = build_voice_prosody(
                            it.style or "n",
                            base_rate=voice.rate,
                            base_pitch=voice.pitch,
                            delivery_policy=raw_policy,
                        )
                        voice = replace(
                            voice,
                            rate=prosody_rate,
                            pitch=voice.pitch if "pitch" in it.overrides else prosody_pitch,
                        )
                    else:
                        _, delivery_rate = resolve_delivery_pacing(
                            delivery_source, default_pause_sec=0.0, default_rate=voice.rate
                        )
                        voice = replace(voice, rate=delivery_rate)
                wav_path = tts.get(text, voice)
                audio = read_wav(wav_path)
                raw_words = read_words(wav_path)
                for c in it.cues:
                    cues[c] = t
                chunks.append((t, audio))
                seg: dict[str, Any] = {
                    "t0": t,
                    "t1": t + len(audio) / SR,
                    "lang": vlang,
                    "text": text,
                    "style": it.style,
                    "voice": voice.voice,
                    "rate": voice.rate,
                    "pitch": voice.pitch,
                }
                if raw_words:
                    seg["words"] = [
                        {"word": w["word"], "t0": round(t + w["t0"], 4), "t1": round(t + w["t1"], 4)}
                        for w in raw_words
                    ]
                    seg["word_timing_source"] = "edge_tts"
                segs.append(seg)
                t += len(audio) / SR
                carry = _default_pause(it, p) * scale
                prev = (it, vlang)
            else:
                t += max(carry, float(p["before_pause"]))
                carry = 0.0
                for c in it.cues:
                    cues[c] = t
                if it.timer:
                    thinking_pause, _ = resolve_delivery_pacing(
                        delivery_source, default_pause_sec=it.duration
                    )
                    timers.append((t, t + thinking_pause))
                else:
                    thinking_pause = it.duration
                t += thinking_pause + (p["timer_pad"] if it.timer else 0)
                prev = None
        t += min(carry, float(p["slide_end_max"])) + float(p["slide_end_pad"])
        slides.append({"start": start, "end": t, "cues": cues, "segs": segs, "timers": timers})
        last = idx == len(lesson.slides) - 1
        t = frame_align(t + (float(p["tail"]) if last else float(p["slide_gap"])), fps)
    total = t
    slides[-1]["end"] = total
    for i in range(len(slides) - 1):
        slides[i]["end"] = slides[i + 1]["start"]
    buf = np.zeros(int(total * SR) + 1, dtype=np.float32)
    for t0, a in chunks:
        i = int(t0 * SR)
        buf[i:i + len(a)] += a[:len(buf) - i]
    peak = float(np.abs(buf).max())
    if peak > 0:
        buf = buf / peak * 0.89
    return {"total": total, "slides": slides}, buf


def make_music(total: float, seed: int = 4) -> np.ndarray:
    """Soft generated pad plus pentatonic plucks (royalty-free, made in code)."""
    n = int(total * SR)
    t = np.arange(n) / SR
    out = np.zeros(n, dtype=np.float32)
    chords = [(261.63, 329.63, 392.00), (220.00, 261.63, 329.63), (174.61, 220.00, 261.63), (196.00, 246.94, 293.66)]
    length = 4.0
    for k in range(int(total / length) + 2):
        c = chords[k % 4]
        s0 = k * length - 0.75
        i0, i1 = max(0, int(s0 * SR)), min(n, int((s0 + length + 1.5) * SR))
        if i1 <= i0:
            continue
        tt = t[i0:i1] - s0
        env = np.sin(np.pi * np.clip(tt / (length + 1.5), 0, 1)) ** 2
        seg = np.zeros(i1 - i0, dtype=np.float32)
        for f in c:
            for det in (-0.6, 0.6):
                seg += 0.18 * np.sin(2 * np.pi * (f + det) * tt) + 0.04 * np.sin(2 * np.pi * 2 * (f + det) * tt)
        seg += 0.22 * np.sin(2 * np.pi * c[0] / 2 * tt)
        out[i0:i1] += seg * env
    rng = np.random.default_rng(seed)
    pent = [523.25, 587.33, 659.25, 783.99, 880.00]
    for b in np.arange(1.0, max(1.0, total - 1), 2.0):
        f = pent[rng.integers(0, 5)]
        i0 = int(b * SR)
        i1 = min(n, i0 + int(1.8 * SR))
        tt = t[i0:i1] - b
        out[i0:i1] += 0.10 * np.sin(2 * np.pi * f * tt) * np.exp(-tt * 2.2) * np.clip(tt / 0.01, 0, 1)
    fade = min(n // 2, int(2 * SR))
    if fade:
        out[:fade] *= np.linspace(0, 1, fade)
        out[-fade:] *= np.linspace(1, 0, fade)
    return out


def tick_sounds(timeline: dict[str, Any], n: int) -> np.ndarray:
    out = np.zeros(n, dtype=np.float32)
    for s in timeline["slides"]:
        for a, b in s["timers"]:
            for k in range(int(round(b - a))):
                i0 = int((a + k) * SR)
                tt = np.arange(int(0.12 * SR)) / SR
                tone = 0.05 * np.sin(2 * np.pi * 1320 * tt) * np.exp(-tt * 40)
                out[i0:i0 + len(tone)] += tone[:max(0, n - i0)]
            i0 = int(b * SR)
            tt = np.arange(int(0.6 * SR)) / SR
            ding = 0.12 * (np.sin(2 * np.pi * 1046.5 * tt) + 0.5 * np.sin(2 * np.pi * 1568 * tt)) * np.exp(-tt * 6)
            out[i0:i0 + len(ding)] += ding[:max(0, n - i0)]
    return out


def mix(voice: np.ndarray, timeline: dict[str, Any], music_cfg: dict[str, Any]) -> tuple[np.ndarray, dict[str, Any]]:
    n = len(voice)
    hop = SR // 50
    fr = np.array([np.sqrt(np.mean(voice[i:i + hop] ** 2)) for i in range(0, n, hop)])
    active = fr > 0.02
    vrms = float(np.sqrt(np.mean(fr[active] ** 2))) if active.any() else 0.1
    stats: dict[str, Any] = {"voice_rms_dbfs": round(20 * np.log10(vrms), 1)}
    out = voice.copy()
    if music_cfg.get("enabled", True):
        under, gaps = float(music_cfg["under_speech_db"]), float(music_cfg["in_gaps_db"])
        act = np.zeros(len(fr))
        a = 0.0
        for i, v in enumerate(active):
            a = max(a * 0.96, 1.0) if v else a * 0.96
            act[i] = a
        gain_db = gaps + (under - gaps) * act
        g = np.repeat(10 ** (gain_db / 20), hop)[:n]
        m = make_music(n / SR, int(music_cfg.get("seed", 4)))
        if len(m) < n:  # n / SR * SR can round down by a sample: pad so the music always spans the voice
            m = np.pad(m, (0, n - len(m)))
        m = m / (np.sqrt(np.mean(m ** 2)) + 1e-9) * vrms
        mm = m[:n] * g
        out = out + mm
        sp = np.repeat(active, hop)[:n]
        stats["music_under_speech_db_rel_voice"] = round(float(20 * np.log10(np.sqrt(np.mean(mm[sp] ** 2)) / vrms)), 1)
        if (~sp).any():
            stats["music_in_gaps_db_rel_voice"] = round(float(20 * np.log10(np.sqrt(np.mean(mm[~sp] ** 2)) / vrms)), 1)
    out = out + tick_sounds(timeline, n)
    return out, stats


def _run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=600, check=False)


def integrated_loudness(path: Path) -> tuple[float, float]:
    """(integrated LUFS, true peak dBFS) via ffmpeg ebur128."""
    r = _run(["ffmpeg", "-hide_banner", "-nostdin", "-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-"])
    s = r.stderr[r.stderr.rfind("Summary:"):]
    i_match = re.search(r"I:\s+(-?[\d.]+) LUFS", s)
    p_match = re.search(r"Peak:\s+(-?[\d.]+|-inf) dBFS", s)
    if not i_match:
        raise RuntimeError(f"could not measure loudness of {path}: {r.stderr[-300:]}")
    peak = float(p_match.group(1)) if p_match and p_match.group(1) != "-inf" else -99.0
    return float(i_match.group(1)), peak


def loudnorm(src: Path, dst: Path, integrated: float = -14, true_peak: float = -1.5, lra: float = 11) -> None:
    """Two-pass loudnorm, then a small gain trim and limiter so the result lands on target."""
    r = _run(["ffmpeg", "-hide_banner", "-nostdin", "-i", str(src), "-af",
              f"loudnorm=I={integrated}:TP={true_peak}:LRA={lra}:print_format=json", "-f", "null", "-"])
    js = json.loads(r.stderr[r.stderr.rfind("{"):r.stderr.rfind("}") + 1])
    af = (f"loudnorm=I={integrated}:TP={true_peak}:LRA={lra}:measured_I={js['input_i']}:measured_TP={js['input_tp']}"
          f":measured_LRA={js['input_lra']}:measured_thresh={js['input_thresh']}:offset={js['target_offset']}:linear=true")
    tmp = dst.with_suffix(".ln.wav")
    subprocess.run(["ffmpeg", "-y", "-nostdin", "-loglevel", "error", "-i", str(src), "-af", af, "-ar", str(SR),
                    "-ac", "2", str(tmp)], check=True, timeout=600)
    measured, _ = integrated_loudness(tmp)
    delta = integrated - measured
    subprocess.run(["ffmpeg", "-y", "-nostdin", "-loglevel", "error", "-i", str(tmp), "-af",
                    f"volume={delta:.2f}dB,alimiter=limit={10 ** (true_peak / 20):.3f}:level=disabled", str(dst)],
                   check=True, timeout=600)
    tmp.unlink(missing_ok=True)


def produce_audio(timeline: dict[str, Any], voice: np.ndarray, style: dict[str, Any], work: Path) -> dict[str, Any]:
    """Mix the whole episode (voice or clip sound, ticks, one music bed), then normalise it to -14 LUFS in
    two passes over the full length, so levels are seamless across slide (chunk) boundaries.
    Returns the mix stats; writes work/final.wav."""
    mixed, stats = mix(voice, timeline, style["music"])
    work.mkdir(parents=True, exist_ok=True)
    write_wav(work / "mix.wav", mixed)
    ld = style["loudness"]
    loudnorm(work / "mix.wav", work / "final.wav", ld["integrated"], ld["true_peak"], ld["lra"])
    return stats
