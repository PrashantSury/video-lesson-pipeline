"""Automated quality gate. Writes qa.json; any failed check keeps the episode out of qa_passed."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from vlp import figure_quality
from vlp.audio import integrated_loudness
from vlp.lesson import DIGITS, Lesson, Speech
from vlp.publish import limit_errors, tag_len, utf8_len
from vlp.render.text import FontBook
from vlp.speech import leftover_latin, resolve

THUMB_MAX = 2 * 1024 * 1024


def probe(path: Path) -> dict[str, Any]:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration",
                        "-of", "json", str(path)], capture_output=True, text=True, timeout=120, check=True)
    return json.loads(r.stdout)


def gate(ep_dir: Path, lesson: Lesson, meta: dict[str, Any], layout: dict[str, Any], mix_stats: dict[str, Any],
         style: dict[str, Any], thumbnail: Path, *, theme: str | None = None, sources_root: Path | None = None) -> dict[str, Any]:
    q = style["qa"]
    res: dict[str, Any] = {}
    ok = True

    def chk(name: str, cond: Any, value: Any) -> None:
        nonlocal ok
        res[name] = {"pass": bool(cond), "value": value}
        ok = ok and bool(cond)

    video = ep_dir / "final.mp4"
    pr = probe(video)
    vs = [s for s in pr["streams"] if s["codec_type"] == "video"]
    want = (int(style["video"]["width"]), int(style["video"]["height"]))
    got = (vs[0]["width"], vs[0]["height"]) if vs else (0, 0)
    chk(f"resolution_{want[0]}x{want[1]}", got == want, f"{got[0]}x{got[1]}")
    dur = float(pr["format"]["duration"])
    raw_meta = lesson.data.get("meta")
    meta_block: dict[str, Any] = raw_meta if isinstance(raw_meta, dict) else {}
    is_exam_prep = (
        meta_block.get("generation_mode") == "exam_prep"
        or meta_block.get("generated_by") == "exam_prep"
        or meta_block.get("lesson_origin") == "auto_exam_prep"
    )
    raw_qg = meta_block.get("quality_gate")
    qg_block: dict[str, Any] = raw_qg if isinstance(raw_qg, dict) else {}
    raw_stats = meta_block.get("stats")
    stats_block: dict[str, Any] = raw_stats if isinstance(raw_stats, dict) else {}
    short_justified = bool(
        is_exam_prep
        and dur < q["duration_min"]
        and (meta_block.get("duration_short_justified") or stats_block.get("duration_short_justified"))
        and qg_block.get("usable") is True
    )
    dur_ok = (dur <= q["duration_max"]) if short_justified else (q["duration_min"] <= dur <= q["duration_max"])
    chk(f"duration_{q['duration_min']}_{q['duration_max']}s", dur_ok, round(dur, 1))
    chk("audio_present", any(s["codec_type"] == "audio" for s in pr["streams"]), True)
    integrated, peak = integrated_loudness(video)
    target = style["loudness"]["integrated"]
    chk(f"loudness_{target:g}_LUFS", abs(integrated - target) <= q["loudness_tolerance"], integrated)
    chk(f"true_peak_<={q['true_peak_max']:g}dB", peak <= q["true_peak_max"], peak)
    if style["music"].get("enabled", True):
        under = mix_stats.get("music_under_speech_db_rel_voice")
        chk("music_under_voice_db", under is not None and q["music_under_min_db"] <= under <= q["music_under_max_db"],
            under)
    bad, english = [], []
    words = lesson.data.get("translit") or {}
    for slide in lesson.slides:
        for it in lesson.items(slide):
            if not isinstance(it, Speech):
                continue
            vlang, _ = resolve(it.lang, it.text, style, words, base_lang=lesson.language)
            rules = style.get("speech_rules", {}).get(vlang, {})
            if rules.get("forbid_digits") and DIGITS.search(it.text):
                bad.append(it.text[:60])
            english += leftover_latin(it.lang, it.text, style, words, base_lang=lesson.language)
    chk("no_digits_in_spoken_text", not bad, bad)
    chk("no_untransliterated_english_in_speech", not english, sorted(set(english)))
    errs = limit_errors(meta["title"], meta["description"], meta["tags"])
    chk("youtube_limits", not errs, errs or {"title_chars": len(meta["title"]),
                                             "description_bytes": utf8_len(meta["description"]),
                                             "tags_chars": tag_len(meta["tags"])})
    ch = meta["chapters"]
    chk("chapters_valid", not ch or (ch[0][0] == 0 and len(ch) >= q["min_chapters"]
                                     and all(ch[i + 1][0] - ch[i][0] >= 10 for i in range(len(ch) - 1))),
        [[round(a, 1), b] for a, b in ch])
    with Image.open(thumbnail) as tim:
        size = tim.size
    chk("thumbnail_1280x720_<2MB", size == (1280, 720) and thumbnail.stat().st_size < THUMB_MAX,
        f"{size} {thumbnail.stat().st_size}B")
    chk("glyphs_all_covered", not layout.get("missing_glyphs"), layout.get("missing_glyphs"))
    chk("no_text_overflow", not layout.get("overflow"), layout.get("overflow"))
    res["_info"] = {"drawn_symbols": layout.get("drawn_symbols"), "fallback_font_chars": layout.get("fallback_font_chars"),
                    "audio_mix": mix_stats}
    warnings = list(figure_quality.advisories(
        lesson, style, theme or lesson.data.get("theme") or style["theme"], sources_root
    ))
    existing_details = {str(item.get("detail") or "") for item in warnings if isinstance(item, dict)}
    for w in qg_block.get("warnings") or []:
        if isinstance(w, str) and w and w not in existing_details:
            warnings.append({"check": "outline_warning", "detail": w})
            existing_details.add(w)
    note = meta_block.get("duration_note") or stats_block.get("duration_note")
    if short_justified and isinstance(note, str) and note and note not in existing_details:
        warnings.append({"check": "duration_note", "detail": note})
    elif is_exam_prep and dur > q["duration_max"]:
        warnings.append({
            "check": "duration_note",
            "detail": (
                f"Lesson duration ({round(dur, 1)}s) exceeds {q['duration_max']}s "
                "because all source-backed slides were kept."
            ),
        })
    res["_warnings"] = warnings
    res["_pass"] = ok
    return res


def lesson_glyph_problems(lesson: Lesson, book: FontBook) -> dict[str, list[str]]:
    """Characters in on-screen text that no bundled font covers and that have no drawn fallback."""
    out: dict[str, list[str]] = {}
    for where, text in lesson.all_text():
        for ch in book.missing_in(text):
            out.setdefault(ch, []).append(where)
    return out


def contact_sheet(stills: list[Image.Image], labels: list[str], path: Path, book: FontBook, cols: int = 4) -> None:
    tw, th = 480, 270
    rows = (len(stills) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tw, max(1, rows) * (th + 40)), (255, 255, 255))
    d = ImageDraw.Draw(sheet)
    font = book.get(24, False)
    for i, (im, lab) in enumerate(zip(stills, labels, strict=True)):
        x, y = (i % cols) * tw, (i // cols) * (th + 40)
        sheet.paste(im.convert("RGB").resize((tw, th), Image.Resampling.LANCZOS), (x, y))
        d.rectangle([x, y, x + tw - 1, y + th - 1], outline=(200, 200, 200))
        font.draw(sheet, (x + 8, y + th + 20), lab, (30, 30, 30), "lm")
    sheet.save(path)


def _srt_end(path: Path) -> tuple[int, float]:
    """(number of cues, latest end time in seconds over all cues) of an .srt file. Cues may be out of order."""
    import re

    text = path.read_text(encoding="utf-8-sig")
    ends = re.findall(r"-->\s*(\d+):(\d+):(\d+)[,.](\d+)", text)
    if not ends:
        return 0, 0.0
    latest = max(int(h) * 3600 + int(m) * 60 + int(sec) + int(ms.ljust(3, "0")[:3]) / 1000 for h, m, sec, ms in ends)
    return len(ends), latest


def gate_imported(ep_dir: Path, meta: dict[str, Any], style: dict[str, Any]) -> dict[str, Any]:
    """QA for a finished video that vlp did not render: what can be checked from the files alone.

    Checks: resolution (16:9, at least qa.import_min_height), duration, an audio track, title, description
    (bytes), tags, thumbnail (size and 2 MB), captions in range. Loudness is reported; it only fails
    the gate if qa.import_enforce_loudness is true."""
    q = style["qa"]
    res: dict[str, Any] = {}
    ok = True

    def chk(name: str, cond: Any, value: Any) -> None:
        nonlocal ok
        res[name] = {"pass": bool(cond), "value": value}
        ok = ok and bool(cond)

    video = ep_dir / "final.mp4"
    pr = probe(video)
    vs = [s for s in pr["streams"] if s["codec_type"] == "video"]
    w, h = (vs[0]["width"], vs[0]["height"]) if vs else (0, 0)
    min_h = int(q.get("import_min_height", 720))
    chk(f"resolution_16x9_min_{min_h}p", h >= min_h and abs(w / max(h, 1) - 16 / 9) < 0.02, f"{w}x{h}")
    dur = float(pr["format"]["duration"])
    lo = float(q.get("import_duration_min") or q["duration_min"])
    hi = float(q.get("import_duration_max") or q["duration_max"])
    chk(f"duration_{lo:g}_{hi:g}s", lo <= dur <= hi, round(dur, 1))
    chk("audio_present", any(s["codec_type"] == "audio" for s in pr["streams"]), True)
    integrated, peak = integrated_loudness(video)
    target = style["loudness"]["integrated"]
    loud_ok = abs(integrated - target) <= float(q.get("import_loudness_tolerance", 2.0)) and peak <= q["true_peak_max"]
    if q.get("import_enforce_loudness", False):
        chk(f"loudness_{target:g}_LUFS", loud_ok, {"integrated": integrated, "true_peak": peak})
    else:
        res["loudness_report"] = {"pass": True, "value": {"integrated_lufs": integrated, "true_peak_db": peak,
                                                          "target": target, "within_tolerance": loud_ok}}
    errs = limit_errors(meta["title"], meta["description"], meta["tags"])
    chk("youtube_limits", not errs, errs or {"title_chars": len(meta["title"]),
                                             "description_bytes": utf8_len(meta["description"]),
                                             "tags_chars": tag_len(meta["tags"])})
    thumb_name = meta.get("thumbnail")
    if thumb_name:
        thumb = ep_dir / thumb_name
        with Image.open(thumb) as tim:
            tw, th = tim.size
        chk("thumbnail_16x9_min_1280x720_<=2MB",
            tw >= 1280 and th >= 720 and abs(tw / th - 16 / 9) < 0.02 and thumb.stat().st_size <= THUMB_MAX,
            f"{tw}x{th} {thumb.stat().st_size}B")
    else:
        res["thumbnail"] = {"pass": True, "value": "none (YouTube will pick a frame)"}
    cap_name = meta.get("captions")
    if cap_name:
        n, end = _srt_end(ep_dir / cap_name)
        chk("captions_in_range", n > 0 and end <= dur + 2, {"cues": n, "last_end_s": round(end, 1)})
    res["_info"] = {"imported": True}
    res["_pass"] = ok
    return res
