"""Keyframe compositor: draws each distinct screen state once and lets ffmpeg hold it.

Instead of composing every one of ~6,000 frames in Python, we compute the moments where the
picture changes (an element appears, a pop-in animation step, an option highlight, a timer tick)
and write one PNG per moment with its duration. ffmpeg's concat demuxer turns that into a
constant-frame-rate H.264 video, muxed with the normalised audio.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from vlp.lesson import Lesson
from vlp.render.layouts import Ctx, Element, build
from vlp.render.text import FontBook, RenderReport
from vlp.render.theme import Theme, make_theme

POP = 0.35
POP_STEPS = (0.0, 0.12, 0.24)


def ease_back(p: float) -> float:
    c1 = 1.70158
    c3 = c1 + 1
    return 1 + c3 * (p - 1) ** 3 + c1 * (p - 1) ** 2


@dataclass
class BuiltSlide:
    background: Image.Image
    elements: list[Element]
    cues: dict[str, Any]
    timing: dict[str, Any]


class Compositor:
    def __init__(self, lesson: Lesson, style: dict[str, Any], theme_name: str, logo: Path | None = None,
                 report: RenderReport | None = None):
        self.lesson = lesson
        self.style = style
        video = style["video"]
        self.W, self.H, self.fps = int(video["width"]), int(video["height"]), int(video["fps"])
        self.report = report or RenderReport()
        self.book = FontBook(style, theme_name, self.report)
        self.theme: Theme = make_theme(theme_name, self.book, self.W, self.H)
        self.logo = logo
        self.ctx = Ctx(self.theme, lesson.data.get("labels", {}))
        self.margin = int(style.get("text", {}).get("safe_margin", 40))

    def build(self, timeline: dict[str, Any]) -> list[BuiltSlide]:
        header = self.lesson.data.get("header", {})
        head = "   ·   ".join(x for x in (header.get("primary"), header.get("secondary")) if x)
        footer = header.get("footer", "")
        built = []
        for i, (slide, ts) in enumerate(zip(self.lesson.slides, timeline["slides"], strict=True), 1):
            self.report.context = f"slide {i} ({slide['kind']})"
            label = slide.get("label", self.ctx.labels["kinds"].get(slide["kind"], ""))
            bg = self.theme.background(head, label, footer, self.logo)
            elements = build(slide, self.ctx)
            for el in elements:
                self.report.context = f"slide {i} ({slide['kind']}) {el.name}"
                self._check_bounds(i, el, el.image(0))
            cues = dict(ts["cues"])
            cues["_timers"] = [a for a, _ in ts["timers"]]
            built.append(BuiltSlide(bg, elements, cues, ts))
        return built

    def _check_bounds(self, slide_no: int, el: Element, im: Image.Image) -> None:
        bbox = im.getchannel("A").getbbox() if im.mode == "RGBA" else (0, 0, im.width, im.height)
        if not bbox:
            return
        x0, y0, x1, y1 = el.x + bbox[0], el.y + bbox[1], el.x + bbox[2], el.y + bbox[3]
        m = self.margin
        if x0 < m or y0 < m or x1 > self.W - m or y1 > self.H - m:
            self.report.overflow.append({"where": f"slide {slide_no} {el.name}", "text": "",
                                         "needed": [round(x0), round(y0), round(x1), round(y1)],
                                         "box": [m, m, self.W - m, self.H - m]})

    # ---- frame state
    def frame(self, s: BuiltSlide, t: float) -> Image.Image:
        fr = s.background.copy()
        for el in s.elements:
            start = self._start(el, s)
            if t < start:
                continue
            im = el.image(el.variant_at(t, s.cues))
            progress = (t - start) / POP
            if el.anim and progress < 1:
                sc = 0.85 + 0.15 * ease_back(max(0.0, progress))
                alpha = min(1.0, progress * 2 + 0.25)
                im2 = im.resize((max(1, int(im.width * sc)), max(1, int(im.height * sc))), Image.BILINEAR)
                if alpha < 1:
                    im2.putalpha(im2.getchannel("A").point(lambda x, a=alpha: int(x * a)))
                fr.paste(im2, (int(el.x + (im.width - im2.width) / 2), int(el.y + (im.height - im2.height) / 2)), im2)
            else:
                fr.paste(im, (int(el.x), int(el.y)), im)
        for a, b in s.timing["timers"]:
            if a <= t < b:
                self._timer(fr, b - t, b - a)
        return fr

    def _start(self, el: Element, s: BuiltSlide) -> float:
        if el.cue is None:
            return s.timing["start"] - 1
        return float(s.cues.get(el.cue, s.timing["start"]))

    def _timer(self, fr: Image.Image, remaining: float, total: float) -> None:
        d = ImageDraw.Draw(fr)
        cx, cy, r = self.W - 190, 230, 70
        th = self.theme
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 255, 255), outline=th.colour("orange"), width=8)
        frac = max(0.0, min(1.0, remaining / total))
        d.pieslice([cx - r + 14, cy - r + 14, cx + r - 14, cy + r - 14], -90, -90 + 360 * frac,
                   fill=(255, 225, 190))
        sec = int(remaining) + (1 if remaining % 1 > 0.001 else 0)
        self.book.get(64).draw(fr, (cx, cy), str(sec), th.colour("red"), "mm")

    def events(self, s: BuiltSlide) -> list[float]:
        start, end = s.timing["start"], s.timing["end"]
        times = {start}
        for el in s.elements:
            st = self._start(el, s)
            if start <= st < end:
                times.add(st)
                if el.anim:
                    times.update(st + k for k in (*POP_STEPS[1:], POP))
        for name, value in s.cues.items():
            if name != "_timers" and start <= value < end:
                times.add(float(value))
        for a, b in s.timing["timers"]:
            k = 0.0
            while a + k < b:
                times.add(a + k)
                k += 1.0
            times.add(b)
        return sorted(t for t in times if start <= t < end)

    # ---- output
    def render(self, timeline: dict[str, Any], audio: Path, out: Path, work: Path,
               stills: list[float] | None = None) -> dict[float, Image.Image]:
        built = self.build(timeline)
        frames_dir = work / "frames"
        frames_dir.mkdir(parents=True, exist_ok=True)
        for old in frames_dir.glob("*.png"):
            old.unlink()
        entries: list[tuple[str, float]] = []
        saved: dict[float, Image.Image] = {}
        wanted = sorted(stills or [])
        n = 0
        for s in built:
            times = self.events(s)
            for k, t in enumerate(times):
                nxt = times[k + 1] if k + 1 < len(times) else s.timing["end"]
                fr = self.frame(s, t)
                name = f"f{n:05d}.png"
                fr.save(frames_dir / name, compress_level=1)
                entries.append((name, max(1 / self.fps, nxt - t)))
                n += 1
                for w in wanted:
                    if t <= w < nxt and w not in saved:
                        saved[w] = self.frame(s, w)
        listing = work / "frames.txt"
        lines = []
        for name, dur in entries:
            lines += [f"file 'frames/{name}'", f"duration {dur:.4f}"]
        lines.append(f"file 'frames/{entries[-1][0]}'")
        listing.write_text("\n".join(lines) + "\n", encoding="utf-8")
        v = self.style["video"]
        tmp = out.with_suffix(".part.mp4")
        subprocess.run(["ffmpeg", "-y", "-nostdin", "-loglevel", "error", "-f", "concat", "-safe", "0",
                        "-i", str(listing), "-i", str(audio), "-fps_mode", "cfr", "-r", str(self.fps),
                        "-c:v", "libx264", "-preset", str(v["preset"]), "-crf", str(v["crf"]), "-pix_fmt", "yuv420p",
                        "-tune", "stillimage", "-c:a", "aac", "-b:a", str(v["audio_bitrate"]), "-ar", "48000",
                        "-t", f"{timeline['total']:.3f}", "-movflags", "+faststart", str(tmp)],
                       check=True, timeout=3600)
        tmp.replace(out)
        return saved
