"""Keyframe compositor: draws each distinct screen state once and lets ffmpeg hold it.

Instead of composing every one of ~6,000 frames in Python, we compute the moments where the
picture changes (an element appears, a pop-in animation step, an option highlight, a timer tick)
and write one PNG per moment with its duration. ffmpeg's concat demuxer turns that into a
constant-frame-rate H.264 video, muxed with the normalised audio.
"""

from __future__ import annotations

import math
import subprocess
from copy import copy
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from vlp.figures.figure_marks import resolve_marks
from vlp.lessons.lesson import Lesson, LessonError
from vlp.render.figure_layout import Placement, figure_layout
from vlp.render.layouts import Ctx, Element, build, figure_elements
from vlp.render.shapes import curve_arrow, rrect
from vlp.render.text import FontBook, RenderReport
from vlp.render.theme import HEADER_SEP, Theme, make_theme

POP = 0.35
POP_STEPS = (0.0, 0.07, 0.14, 0.22, 0.29)
VARIANT_POP = 0.24
VARIANT_STEPS = (0.0, 0.08, 0.16)
MOTION_STEPS = (0.0, 0.08, 0.16, 0.24, 0.32, 0.40)


def _apply_motion(
    im: Image.Image,
    motion: str,
    p: float,
    accent: tuple[int, int, int] = (37, 99, 235),
) -> Image.Image:
    """Apply a deterministic cue-driven motion primitive to an RGBA element image."""
    eased = ease_out_cubic(max(0.0, min(1.0, p)))
    w, h = im.size
    if motion in {"wipe_right", "draw_stroke"}:
        cut_w = max(1, int(round(w * eased)))
        out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        out.paste(im.crop((0, 0, cut_w, h)), (0, 0))
        if motion == "draw_stroke" and 0.02 < eased < 0.99:
            d = ImageDraw.Draw(out)
            tip_x = min(w - 6, max(6, cut_w))
            tip_y = h // 2
            d.ellipse((tip_x - 8, tip_y - 8, tip_x + 8, tip_y + 8), fill=(*accent, 235))
            d.ellipse((tip_x - 4, tip_y - 4, tip_x + 4, tip_y + 4), fill=(255, 255, 255, 255))
        return out
    if motion == "wipe_down":
        cut_h = max(1, int(round(h * eased)))
        out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        out.paste(im.crop((0, 0, w, cut_h)), (0, 0))
        return out
    if motion == "spotlight":
        sc = 0.92 + 0.08 * ease_back(max(0.0, min(1.0, p)))
        alpha = min(1.0, eased * 1.2)
        resized = im.resize((max(1, int(w * sc)), max(1, int(h * sc))), Image.Resampling.BILINEAR)
        if alpha < 1.0:
            resized.putalpha(resized.getchannel("A").point(lambda x, a=alpha: int(x * a)))
        out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        out.paste(resized, ((w - resized.width) // 2, (h - resized.height) // 2), resized)
        return out
    return im


def ease_back(p: float) -> float:
    c1 = 1.70158
    c3 = c1 + 1
    return 1 + c3 * (p - 1) ** 3 + c1 * (p - 1) ** 2


def ease_out_cubic(p: float) -> float:
    q = 1.0 - max(0.0, min(1.0, p))
    return 1.0 - q * q * q


def _clean_word(word: str) -> str:
    return word.strip(" \t\n.,!?;:।‘’'\"()[]-")


def _word_time(segs: list[dict[str, Any]], word: str, not_before: float = -1.0) -> float | None:
    """Return real Edge TTS WordBoundary start time when available, else approximate from char offset."""
    needle = _clean_word(word)
    # 1. Prefer real word-boundary timestamps (from Edge TTS WordBoundary events).
    if needle:
        for seg in segs:
            raw_words = seg.get("words")
            if not isinstance(raw_words, list):
                continue
            for entry in raw_words:
                if not isinstance(entry, dict):
                    continue
                ew = _clean_word(str(entry.get("word") or ""))
                if not ew:
                    continue
                if ew.casefold() == needle.casefold():
                    try:
                        t = float(entry["t0"])
                    except (KeyError, TypeError, ValueError):
                        continue
                    if (t >= not_before - 1e-6 and float(seg.get("t0", t)) - 0.01 <= t
                            <= float(seg.get("t1", t)) + 0.01):
                        return t
    # 2. Fallback: segment start + character-offset share (legacy cache / silent / non-edge providers).
    for seg in segs:
        text = str(seg.get("text") or "")
        pos = text.find(word)
        if pos < 0:
            continue
        t0, t1 = float(seg.get("t0", 0.0)), float(seg.get("t1", 0.0))
        t = t0 + (t1 - t0) * pos / max(1, len(text))
        if t >= not_before - 1e-6:
            return t
    return None


def resolve_sync_words(elements: list[Element], cues: dict[str, Any], timing: dict[str, Any]) -> None:
    """Turn each element's sync_words into cue times so cards/words pop in as they are spoken.

    Unspoken pairs use their authored cue instead of waiting for the end."""
    synced = [el for el in elements if el.sync_words]
    if not synced:
        return
    segs = [g for g in (timing.get("segs") or []) if isinstance(g, dict)]
    if not segs:
        return  # no narration timing available: keep the original cue-based entrance
    for el in synced:
        first, later = el.sync_words or ("", "")
        t_first = _word_time(segs, first) if first else None
        if t_first is None:
            fallback = cues.get(el.cue or "", timing.get("start", 0.0))
            cues["_sync:" + el.name] = fallback
            cues["_sync:" + el.name + ":r"] = fallback
            el.cue = "_sync:" + el.name
            continue
        # Open a pair lesson with the first prompt visible during the spoken introduction.
        cues["_sync:" + el.name] = min(t_first, cues.get("b1", t_first)) if el.name == "b1" else t_first
        t_later = _word_time(segs, later, t_first) if later else None
        cues["_sync:" + el.name + ":r"] = t_later if t_later is not None else t_first
        el.cue = "_sync:" + el.name


@dataclass
class BuiltSlide:
    background: Image.Image
    elements: list[Element]
    cues: dict[str, Any]
    timing: dict[str, Any]
    theme: Theme | None = None  # the theme this slide was drawn with (a mode switcher picks one per slide)
    image_cache: dict[tuple[int, int], Image.Image] | None = None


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
        self.labels = dict(lesson.data.get("labels") or {})
        if not self.labels and str(lesson.data.get("language") or "").strip().lower() == "mr":
            self.labels = {
                "answer": "उत्तर",
                "option": "पर्याय",
                "tip": "टीप",
                "next": "पुढे",
                "kinds": {
                    "hook": "ओळख", "steps": "उपघटक", "flow": "युक्ती",
                    "mcq": "परीक्षा प्रश्न", "practice": "सराव", "recap": "उजळणी", "text": "",
                },
            }
        self.ctx = Ctx(self.theme, self.labels)
        self.margin = int(style.get("text", {}).get("safe_margin", 40))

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

    def _variant_change_time(self, el: Element, s: BuiltSlide, t: float, start: float) -> float | None:
        if el.variant is None:
            return None
        cur_v = el.variant_at(t, s.cues)
        best: float | None = None
        for name, ct in s.cues.items():
            if name == "_timers":
                continue
            ctf = float(ct)
            if ctf <= start + POP * 0.5 or ctf > t or (t - ctf) >= VARIANT_POP:
                continue
            prev_v = el.variant_at(max(start, ctf - 1e-4), s.cues)
            if prev_v != cur_v and (best is None or ctf > best):
                best = ctf
        return best

    # ---- frame state
    def frame(self, s: BuiltSlide, t: float) -> Image.Image:
        fr = s.background.copy()
        for el in s.elements:
            start = self._start(el, s)
            if t < start or (el.until_cue is not None and t >= s.cues.get(el.until_cue, math.inf)):
                continue
            # Never leave the standalone answer banner overlapping behind an active explanation panel.
            if el.name == "ans" and any(o.name == "why" and t >= self._start(o, s) for o in s.elements):
                continue
            variant = el.variant_at(t, s.cues)
            if s.image_cache is not None:
                ckey = (id(el), variant)
                im = s.image_cache.get(ckey)
                if im is None:
                    im = el.image(variant)
                    s.image_cache[ckey] = im
            else:
                im = el.image(variant)
            progress = (t - start) / POP
            if el.motion and (t - start) < max(0.05, float(el.motion_dur)):
                mp = max(0.0, min(1.0, (t - start) / max(0.05, float(el.motion_dur))))
                accent = (s.theme or self.theme).colour("blue")
                im2 = _apply_motion(im, el.motion, mp, accent=accent)
                fr.paste(im2, (int(el.x), int(el.y)), im2)
            elif el.anim and progress < 1:
                p = max(0.0, min(1.0, progress))
                eased = ease_out_cubic(p)
                sc = 0.94 + 0.06 * ease_back(p)
                alpha = min(1.0, eased * 1.15)
                dy = int(round(20.0 * (1.0 - eased)))
                im2 = im.resize((max(1, int(im.width * sc)), max(1, int(im.height * sc))), Image.Resampling.BILINEAR)
                if alpha < 1:
                    im2.putalpha(im2.getchannel("A").point(lambda x, a=alpha: int(x * a)))
                px = int(el.x + (im.width - im2.width) / 2)
                py_base = int(el.y + (im.height - im2.height) / 2)
                max_py = max(py_base, self.H - self.margin - im2.height)
                fr.paste(im2, (px, min(py_base + dy, max_py)), im2)
            elif el.anim:
                vt = self._variant_change_time(el, s, t, start)
                if vt is not None:
                    vp = max(0.0, min(1.0, (t - vt) / VARIANT_POP))
                    eased = ease_out_cubic(vp)
                    sc = 0.97 + 0.03 * ease_back(vp)
                    dy = int(round(8.0 * (1.0 - eased)))
                    im2 = im.resize((max(1, int(im.width * sc)), max(1, int(im.height * sc))), Image.Resampling.BILINEAR)
                    px = int(el.x + (im.width - im2.width) / 2)
                    py_base = int(el.y + (im.height - im2.height) / 2)
                    max_py = max(py_base, self.H - self.margin - im2.height)
                    fr.paste(im2, (px, min(py_base + dy, max_py)), im2)
                else:
                    fr.paste(im, (int(el.x), int(el.y)), im)
            else:
                fr.paste(im, (int(el.x), int(el.y)), im)
        for a, b in s.timing["timers"]:
            if a <= t < b:
                self._timer(fr, b - t, b - a, s.theme or self.theme)
        return fr

    def _start(self, el: Element, s: BuiltSlide) -> float:
        if el.cue is None:
            return float(s.timing["start"]) if el.anim else float(s.timing["start"]) - 1.0
        return float(s.cues.get(el.cue, s.timing["start"]))

    def _timer(self, fr: Image.Image, remaining: float, total: float, th: Theme | None = None) -> None:
        d = ImageDraw.Draw(fr)
        cx, cy, r = self.W - 140, 148, 58
        ts = (th or self.theme).timer_style()
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=ts["fill"], outline=ts["outline"], width=8)
        frac = max(0.0, min(1.0, remaining / total))
        d.pieslice([cx - r + 14, cy - r + 14, cx + r - 14, cy + r - 14], -90, -90 + 360 * frac, fill=ts["pie"])
        sec = int(remaining) + (1 if remaining % 1 > 0.001 else 0)
        self.book.get(64).draw(fr, (cx, cy), str(sec), ts["text"], "mm")

    def events(self, s: BuiltSlide) -> list[float]:
        start, end = s.timing["start"], s.timing["end"]
        times = {start}
        for el in s.elements:
            st = self._start(el, s)
            if start <= st < end:
                times.add(st)
                if el.motion:
                    dur = max(0.05, float(el.motion_dur))
                    times.update(st + min(dur, k * dur / 0.40) for k in MOTION_STEPS[1:])
                    times.add(st + dur)
                elif el.anim:
                    times.update(st + k for k in (*POP_STEPS[1:], POP))
        has_variant_anim = any(el.anim and el.variant is not None for el in s.elements)
        for name, value in s.cues.items():
            if name != "_timers" and start <= value < end:
                vf = float(value)
                times.add(vf)
                if has_variant_anim:
                    times.update(vf + k for k in (*VARIANT_STEPS[1:], VARIANT_POP))
        for a, b in s.timing["timers"]:
            k = 0.0
            while a + k < b:
                times.add(a + k)
                k += 1.0
            times.add(b)
        return sorted(t for t in times if start <= t < end)

    def build_slide(self, index: int, timing: dict[str, Any]) -> BuiltSlide:
        """Lay out slide `index` (0-based) with its theme mode and background; no frames are drawn yet."""
        slide = self.lesson.slides[index]
        if slide.get("stage") == "source_material":
            from vlp.visuals.visual_asset_router import AUTO_READING_REASON, auto_source_flow_diagram

            plan = slide.get("visual_asset_plan")
            if (
                isinstance(plan, dict)
                and plan.get("reason") == AUTO_READING_REASON
                and (slide.get("visual_intent") or {}).get("diagram_spec") == plan.get("render_spec")
            ):
                # Re-evaluate legacy automatically generated panels without modifying authored JSON.
                intent = dict(slide.get("visual_intent") or {})
                spec = auto_source_flow_diagram(slide, language=str(slide.get("language") or self.lesson.language))
                if spec:
                    intent["diagram_spec"] = spec
                    slide = {**slide, "visual_intent": intent, "visual_asset_plan": {**plan, "render_spec": spec}}
                else:
                    intent.pop("diagram_spec", None)
                    slide = {**slide, "visual_intent": intent, "visual_asset_plan": {}}
        label = slide.get("label", self.ctx.labels["kinds"].get(slide["kind"], ""))
        language = slide.get("language") or self.lesson.data.get("language")
        if str(language).strip().lower() == "mr":
            label = {"Exam question": "परीक्षा प्रश्न", "Recap": "उजळणी"}.get(label, label)
        header = self.lesson.data.get("header", {})
        head = HEADER_SEP.join(x for x in (header.get("primary"), header.get("secondary")) if x)
        self.report.context = f"slide {index + 1} ({slide['kind']})"
        theme = self.theme.for_kind(slide["kind"], slide)  # chai_hybrid: dark or warm-light per slide kind
        ctx = self.ctx if theme is self.theme else Ctx(theme, self.labels)
        elements = []
        evidence = slide.get("figure_layout") == "evidence"
        wide_evidence = False
        if "figure" in slide:
            element, placement, wide_evidence = self._figure(slide, theme)
            if not wide_evidence and slide.get("figure_layout", "left") in ("left", "evidence"):
                text_theme = copy(theme)
                text_theme.X0 = placement.panel.x + placement.panel.width + 36
                ctx = Ctx(text_theme, self.labels)
            elements.append(element)
            marks = resolve_marks(self.lesson, slide)
            elements.extend(figure_elements(marks, placement.image, theme, slide.get("figure_mark_mode", "active")))
        questions = build(slide, ctx, wide_evidence=wide_evidence)
        elements.extend(questions)
        if evidence and not wide_evidence and type(slide.get("answer")) is int:
            correct = next((el for el in questions if el.name == f"o{slide['answer']}"), None)
            if correct is not None:
                image = placement.image
                x = round(image.x + image.width * max(mark.box[2] for mark in marks))
                y = round(image.y + image.height * (marks[0].box[1] + marks[0].box[3]) / 2)
                target_x = round(correct.x) + 16
                target_y = round(correct.y + correct.image(0).height / 2)
                top = min(y, target_y) - 14
                width = target_x - x + 12
                arrow = Image.new("RGBA", (width, abs(target_y - y) + 29))
                curve_arrow(arrow, (0, y - top), (width * 0.72, y - top),
                            (target_x - x, target_y - top), theme.colour("blue"), width=4)
                elements.append(Element("evidence-arrow", "ans", x, top, lambda _: arrow, anim=False))
        from vlp.render.asset_plan import apply_visual_asset_plan
        elements = apply_visual_asset_plan(slide, elements, ctx, getattr(self.lesson, "path", None))
        raw_why_steps = slide.get("why_steps")
        why_step_count = (
            sum(
                1 for s in raw_why_steps
                if isinstance(s, dict) and str(s.get("cue") or "").strip() and str(s.get("text") or "").strip()
            )
            if isinstance(raw_why_steps, list) else 0
        )
        for el in elements:
            self.report.context = f"slide {index + 1} ({slide['kind']}) {el.name}"
            self._check_bounds(index + 1, el, el.image(0))
            if el.name == "why" and why_step_count > 1:
                for vi in range(1, why_step_count):
                    self._check_bounds(index + 1, el, el.image(vi))
        cues = dict(timing["cues"])
        cues["_timers"] = [a for a, _ in timing["timers"]]
        resolve_sync_words(elements, cues, timing)
        background = theme.background(head, label, header.get("footer", ""), self.logo, kind=slide["kind"],
                                       progress=(index + 1, len(self.lesson.slides)))
        return BuiltSlide(background, elements, cues, timing, theme, image_cache={})

    def _figure(self, slide: dict[str, Any], theme: Theme) -> tuple[Element, Placement, bool]:
        path = self.lesson.figure_path(slide)
        try:
            with Image.open(path, formats=["PNG"]) as source:
                figure = source.convert("RGBA")
        except (OSError, Image.DecompressionBombError) as exc:
            raise LessonError(f"cannot read PNG figure {path.name}: {exc}") from exc
        evidence = slide.get("figure_layout") == "evidence"
        wide = False
        if evidence:
            from vlp.figures import figure_quality

            placement, wide, _ = figure_quality.evidence_placement(
                figure_quality.evidence(self.lesson, slide), (self.W, self.H), theme, figure.size, self.style["qa"],
            )
        else:
            placement = figure_layout(slide["kind"], slide.get("figure_layout", "left"), (self.W, self.H), theme,
                                      figure.size, caption=bool(slide.get("body")))
        box, image = placement
        if evidence:
            if figure.size != image.size:
                figure = figure.resize(image.size, Image.Resampling.LANCZOS, reducing_gap=2.0)
            rim = 12
            card = Image.new("RGBA", (image.width + 2 * rim, image.height + 2 * rim))
            rrect(card, (0, 0, card.width - 1, card.height - 1), rim,
                  fill=(*theme.board[:3], 255), outline=(*theme.muted[:3], 150), width=2)
            card.alpha_composite(figure, (rim, rim))
            return Element("figure", "ans", image.x - rim, image.y - rim, lambda _: card, anim=False), placement, wide
        panel = Image.new("RGBA", box.size, "#F8FAFC")
        ImageDraw.Draw(panel).rounded_rectangle((0, 0, panel.width - 1, panel.height - 1), radius=14,
                                                outline="#CBD5E1", width=2)
        if figure.size != image.size:
            figure = figure.resize(image.size, Image.Resampling.LANCZOS, reducing_gap=2.0)
        panel.alpha_composite(figure, (image.x - box.x, image.y - box.y))
        return Element("figure", None, box.x, box.y, lambda _: panel, anim=False), placement, False

    # ---- output
    def render_chunk(self, index: int, timing: dict[str, Any], frames: int, audio: Path | None, out: Path,
                     work: Path) -> None:
        """Render one slide to a standalone MP4 of exactly `frames` frames.

        `timing` is the slide's timeline entry shifted so the chunk starts at 0 (cues, timers and `end` are
        chunk-relative), so the picture depends only on the slide and its own timing (and, for themes that draw a
        progress bar, its position: the chunk hash covers that). That is what makes a chunk cacheable."""
        built = self.build_slide(index, timing)
        at = sorted({min(frames - 1, max(0, int(t * self.fps + 0.5 + 1e-6))) for t in [0.0, *self.events(built)]})
        # Rounding down can sample just before a mark cue. Also sample its first eligible video frame.
        mark_frames = {math.ceil(built.cues[e.cue] * self.fps) for e in built.elements
                       if e.name == "figure-mark" and e.cue in built.cues}
        at = sorted(set(at) | {n for n in mark_frames if 0 <= n < frames})
        work.mkdir(parents=True, exist_ok=True)
        for old in work.glob("*.png"):
            old.unlink()
        lines = []
        for k, f in enumerate(at):
            nxt = at[k + 1] if k + 1 < len(at) else frames
            name = f"f{k:04d}.png"
            self.frame(built, f / self.fps).save(work / name, compress_level=1)
            lines += [f"file '{name}'", f"duration {(nxt - f) / self.fps:.6f}"]
        lines.append(f"file 'f{len(at) - 1:04d}.png'")
        listing = work / "frames.txt"
        listing.write_text("\n".join(lines) + "\n", encoding="utf-8")
        encode_video(listing, audio, out, self.style["video"], frames)
        for old in work.glob("*.png"):
            old.unlink()


def encode_args(video: dict[str, Any], fps: int | None = None) -> list[str]:
    """The one set of video encoder settings every chunk shares (so chunks can be joined with stream copy)."""
    return ["-c:v", "libx264", "-preset", str(video["preset"]), "-crf", str(video["crf"]), "-pix_fmt", "yuv420p",
            "-tune", "stillimage", "-r", str(fps or int(video["fps"])), "-g", str(2 * int(video["fps"])),
            "-bf", "0", "-sc_threshold", "0"]


def audio_args(video: dict[str, Any]) -> list[str]:
    return ["-c:a", "aac", "-b:a", str(video["audio_bitrate"]), "-ar", "48000", "-ac", "1"]


def encode_video(listing: Path, audio: Path | None, out: Path, video: dict[str, Any], frames: int) -> None:
    """Encode a frames.txt concat listing (+ optional wav) into a CFR H.264/AAC MP4 of exactly `frames` frames.

    Two steps (picture, then mux the sound): ffmpeg cuts a concat-demuxer picture short when a second
    input is attached in the same command."""
    fps = int(video["fps"])
    secs = f"{frames / fps:.6f}"
    pic, tmp = out.with_suffix(".pic.mp4"), out.with_suffix(".part.mp4")
    subprocess.run(["ffmpeg", "-y", "-nostdin", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
                    "-fps_mode", "cfr", *encode_args(video), "-frames:v", str(frames), str(pic)], check=True, timeout=3600)
    cmd = ["ffmpeg", "-y", "-nostdin", "-loglevel", "error", "-i", str(pic)]
    cmd += ["-i", str(audio)] if audio is not None else ["-f", "lavfi", "-t", secs, "-i", "anullsrc=r=48000:cl=mono"]
    cmd += ["-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", *audio_args(video), "-t", secs, "-movflags", "+faststart",
            str(tmp)]
    try:
        subprocess.run(cmd, check=True, timeout=3600)
    finally:
        pic.unlink(missing_ok=True)
    tmp.replace(out)
