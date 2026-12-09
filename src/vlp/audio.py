"""Narration timeline, generated background music with ducking, mixing and loudness normalisation.

Ported from the working MSCE pipeline: per-phrase voices with caching, music ducked about 28 dB
under speech (22 dB in gaps), thinking-timer ticks, two-pass ffmpeg loudnorm to -14 LUFS with a
-1.5 dBTP ceiling and a final gain trim so the result lands on target.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

import numpy as np

from vlp.lesson import Lesson, Pause, Speech
from vlp.tts import SR, TTS, read_wav, voice_for, write_wav


def build_timeline(lesson: Lesson, style: dict[str, Any], tts: TTS) -> tuple[dict[str, Any], np.ndarray]:
    p = style["pauses"]
    voices = style["voices"]
    t = float(p["lead"])
    slides: list[dict[str, Any]] = []
    chunks: list[tuple[float, np.ndarray]] = []
    for slide in lesson.slides:
        start = t
        cues: dict[str, float] = {}
        segs: list[dict[str, Any]] = []
        timers: list[tuple[float, float]] = []
        prev: Speech | Pause | None = None
        for it in lesson.items(slide):
            if isinstance(it, Speech):
                if isinstance(prev, Speech):
                    if prev.pause_after is not None:
                        t += prev.pause_after
                    elif prev.lang != it.lang:
                        t += p["lang_switch"]
                    else:
                        t += p["sentence_end"] if prev.text[-1:] in ".?!।" else p["phrase"]
                voice = voice_for(voices, it.lang, it.overrides)
                audio = read_wav(tts.get(it.text, voice))
                for c in it.cues:
                    cues[c] = t
                chunks.append((t, audio))
                segs.append({"t0": t, "t1": t + len(audio) / SR, "lang": it.lang, "text": it.text,
                             "voice": voice.voice, "rate": voice.rate, "pitch": voice.pitch})
                t += len(audio) / SR
            else:
                t += p["before_pause"]
                for c in it.cues:
                    cues[c] = t
                if it.timer:
                    timers.append((t, t + it.duration))
                t += it.duration + (p["timer_pad"] if it.timer else 0)
            prev = it
        if isinstance(prev, Speech) and prev.pause_after:
            t += prev.pause_after
        t += p["slide_end"]
        slides.append({"start": start, "end": t, "cues": cues, "segs": segs, "timers": timers})
        t += p["slide_gap"]
    total = t - p["slide_gap"] + p["tail"]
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


def produce_audio(lesson: Lesson, style: dict[str, Any], tts: TTS, work: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """Returns (timeline, mix stats); writes work/final.wav."""
    timeline, voice = build_timeline(lesson, style, tts)
    mixed, stats = mix(voice, timeline, style["music"])
    work.mkdir(parents=True, exist_ok=True)
    write_wav(work / "mix.wav", mixed)
    ld = style["loudness"]
    loudnorm(work / "mix.wav", work / "final.wav", ld["integrated"], ld["true_peak"], ld["lra"])
    return timeline, stats
