"""Automated quality gate. Writes qa.json; any failed check keeps the episode out of qa_passed."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from vlp.audio.audio import integrated_loudness
from vlp.audio.speech import leftover_latin, resolve
from vlp.delivery.publish import limit_errors, tag_len, utf8_len
from vlp.figures import figure_quality
from vlp.lessons.lesson import DIGITS, QUESTION_KINDS, Lesson, Pause, Speech
from vlp.render.text import FontBook

THUMB_MAX = 2 * 1024 * 1024


def probe(path: Path) -> dict[str, Any]:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration",
                        "-of", "json", str(path)], capture_output=True, text=True, timeout=120, check=True)
    return json.loads(r.stdout)


def _exam_prep_completeness(
    ep_dir: Path,
    lesson: Lesson,
    dur: float,
    qg_block: dict[str, Any],
    stats_block: dict[str, Any],
) -> tuple[bool, list[str]]:
    """Verify an exam-prep video has complete usable educational content and untruncated rendering."""
    issues: list[str] = []
    if qg_block.get("usable") is not True or qg_block.get("errors") or qg_block.get("error_categories"):
        issues.append("outline did not pass usability check")
    mc = qg_block.get("meaningful_content")
    if isinstance(mc, dict) and (
        not mc.get("has_meaningful_content", True) or mc.get("meaningful_items", len(lesson.slides)) == 0
    ):
        issues.append("no meaningful source-backed content")
    if len(lesson.slides) < 2:
        issues.append("missing educational slides beyond hook")
    expected_count = stats_block.get("slide_count")
    if isinstance(expected_count, int) and len(lesson.slides) < expected_count:
        issues.append(f"rendered {len(lesson.slides)} slides, expected {expected_count}")
    if dur < max(10.0, len(lesson.slides) * 1.5):
        issues.append(f"video duration {dur:.1f}s is truncated for {len(lesson.slides)} slides")

    for idx, slide in enumerate(lesson.slides, 1):
        items = lesson.items(slide)
        if not any(isinstance(it, Speech) and it.text.strip() for it in items):
            issues.append(f"slide {idx} is missing spoken narration")
        if slide.get("kind") in QUESTION_KINDS:
            cues_seen = {c for it in items for c in it.cues}
            ans_pos = next((j for j, it in enumerate(items) if isinstance(it, Speech) and "ans" in it.cues), None)
            has_timer_before_ans = ans_pos is not None and any(
                isinstance(it, Pause) and it.timer and it.duration > 0 for it in items[:ans_pos]
            )
            if "q" not in cues_seen or ans_pos is None or not has_timer_before_ans:
                issues.append(f"slide {idx} is missing required MCQ phases or reveal")

    tl_path = ep_dir / "work" / "timeline.json"
    if tl_path.is_file():
        try:
            tl = json.loads(tl_path.read_text(encoding="utf-8"))
            tl_slides = tl.get("slides") or []
            if len(tl_slides) != len(lesson.slides):
                issues.append("timeline slide count does not match lesson slides")
            tl_end = max((float(s.get("end", 0.0)) for s in tl_slides), default=0.0)
            if tl_end > dur + 1.5:
                issues.append(f"rendered video ({dur:.1f}s) ended before timeline ({tl_end:.1f}s)")
        except (OSError, ValueError, TypeError):
            issues.append("timeline metadata could not be read")

    manifest_path = ep_dir / "chunks" / "manifest.json"
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            chunk_recs = manifest.get("chunks") or []
            if len(chunk_recs) != len(lesson.slides):
                issues.append(f"chunk manifest has {len(chunk_recs)} chunks for {len(lesson.slides)} slides")
        except (OSError, ValueError, TypeError):
            issues.append("chunk manifest could not be read")

    return not issues, issues



def _slide_display_text(slide: dict[str, Any]) -> str:
    parts: list[str] = []
    seen: set[str] = set()

    def _add(raw: str) -> None:
        cleaned = " ".join(raw.split())
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            parts.append(cleaned)

    for key in ("heading", "q", "q2", "body", "points", "rows", "options", "reveal_body"):
        val = slide.get(key)
        if isinstance(val, str):
            _add(val)
        elif isinstance(val, list):
            for item in val:
                if isinstance(item, str):
                    _add(item)
                elif isinstance(item, dict):
                    for v in item.values():
                        if isinstance(v, str):
                            _add(v)
    return " ".join(parts)


def pronunciation_report(ep_dir: Path, lesson: Lesson) -> dict[str, Any]:
    """Run voice_sync_qa.check_pronunciation per slide: spoken narration vs displayed slide text."""
    from vlp.audio.voice_sync_qa import check_pronunciation

    tl_path = Path(ep_dir) / "work" / "timeline.json"
    try:
        timeline = json.loads(tl_path.read_text(encoding="utf-8"))
        slides_tl = timeline.get("slides") or []
    except (OSError, ValueError):
        return {"pass": True, "status": "SKIPPED", "value": "timeline.json not available", "defects": [],
                "advisories": []}
    subject = str(lesson.data.get("subject") or "")
    defects: list[dict[str, Any]] = []
    notes: list[dict[str, Any]] = []
    checked = 0
    for idx, slide in enumerate(lesson.slides):
        if idx >= len(slides_tl) or not isinstance(slides_tl[idx], dict):
            continue
        segs = slides_tl[idx].get("segs") or []
        spoken = " ".join(str(g.get("text") or "") for g in segs if isinstance(g, dict)).strip()
        if not spoken:
            continue  # silent / custom slides have nothing to pronounce
        checked += 1
        result = check_pronunciation(spoken, _slide_display_text(slide), subject=subject)
        for d in result.defects:
            item = {"slide": idx + 1, "code": d.code, "message": d.message}
            # Narration explains rather than reads the slide, so spoken/displayed number-word
            # differences are advisory only; unexpanded symbols, markup, URLs and missing speech count.
            (notes if d.code == "SPOKEN_DISPLAYED_NUMBER_MISMATCH" else defects).append(item)
    return {"pass": not defects, "status": "PASS" if not defects else "FAIL",
            "value": {"slides_checked": checked, "defect_count": len(defects), "advisory_count": len(notes)},
            "defects": defects, "advisories": notes}


def check_instruction_frames(ep_dir: Path, lesson: Lesson) -> list[str]:
    """Sample the encoded content area after the introduction, excluding title and footer."""
    path = ep_dir / "work" / "timeline.json"
    if not path.is_file():
        return ["Missing render timeline. Rebuild before checking instructional frames."]
    issues: list[str] = []
    try:
        timings = json.loads(path.read_text(encoding="utf-8"))["slides"]
        for slide, timing in zip(lesson.slides, timings, strict=True):
            if slide.get("stage") not in {"examples", "source_material"}:
                continue
            start, end = float(timing["start"]), float(timing["end"])
            if end - start < 4:
                continue
            for fraction in (0.35, 0.7):
                at = start + fraction * (end - start)
                frame = subprocess.run(
                    ["ffmpeg", "-v", "error", "-ss", f"{at:.3f}", "-i", str(ep_dir / "final.mp4"),
                     "-frames:v", "1", "-vf", "scale=320:180,crop=300:110:10:50,format=gray",
                     "-f", "rawvideo", "-"], capture_output=True, check=True, timeout=30,
                ).stdout
                if len(frame) != 33000 or max(frame) - min(frame) < 35:
                    issues.append(f"{slide.get('id')} at {at:.1f}s: empty or low-contrast teaching area. Check cues.")
    except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError) as exc:
        issues.append(f"Cannot verify instructional frames: {exc}")
    return issues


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
    exam_complete = True
    completeness_issues: list[str] = []
    if is_exam_prep:
        exam_complete, completeness_issues = _exam_prep_completeness(ep_dir, lesson, dur, qg_block, stats_block)
    budget = meta_block.get("duration_budget")
    if meta_block.get("lesson_mode") == "syllabus_concept" and isinstance(budget, dict) and budget.get("max_seconds"):
        # Task 5: length follows syllabus weight. A shorter complete lesson is allowed (no padding).
        budget_max = float(budget["max_seconds"])
        chk(f"duration_syllabus_weight_max_{int(budget_max)}s", dur <= budget_max, round(dur, 1))
    else:
        short_justified = bool(is_exam_prep and dur < q["duration_min"] and exam_complete)
        dur_ok = (dur <= q["duration_max"]) if short_justified else (q["duration_min"] <= dur <= q["duration_max"])
        chk(f"duration_{q['duration_min']}_{q['duration_max']}s", dur_ok, round(dur, 1))
    if is_exam_prep and not exam_complete:
        chk("exam_prep_completeness", False, completeness_issues)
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
    spoken_mr = lesson.data.get("spoken_mr") or {}
    for slide in lesson.slides:
        for it in lesson.items(slide):
            if not isinstance(it, Speech):
                continue
            vlang, _ = resolve(it.lang, it.text, style, words, base_lang=lesson.language, lesson_spoken=spoken_mr)
            rules = style.get("speech_rules", {}).get(vlang, {})
            if rules.get("forbid_digits") and DIGITS.search(it.text):
                bad.append(it.text[:60])
            english += leftover_latin(it.lang, it.text, style, words, base_lang=lesson.language, lesson_spoken=spoken_mr)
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
    info_block: dict[str, Any] = {
        "drawn_symbols": layout.get("drawn_symbols"),
        "fallback_font_chars": layout.get("fallback_font_chars"),
        "audio_mix": mix_stats,
        "actual_seconds": round(dur, 1),
    }
    if is_exam_prep:
        info_block["exam_prep_complete"] = exam_complete
    if isinstance(stats_block.get("estimated_seconds"), (int, float)):
        info_block["estimated_seconds"] = round(float(stats_block["estimated_seconds"]), 2)
    res["_info"] = info_block
    warnings = list(figure_quality.advisories(
        lesson, style, theme or lesson.data.get("theme") or style["theme"], sources_root
    ))
    existing_details = {str(item.get("detail") or "") for item in warnings if isinstance(item, dict)}
    for w in qg_block.get("warnings") or []:
        if isinstance(w, str) and w and w not in existing_details:
            warnings.append({"check": "outline_warning", "detail": w})
            existing_details.add(w)
    if is_exam_prep:
        from vlp.lessons.exam_lesson import measured_duration_note

        mcq_count = sum(1 for s in lesson.slides if s.get("kind") in QUESTION_KINDS)
        has_vocab = any(s.get("section_id") == "words_and_meanings" for s in lesson.slides)
        note, long_warn = measured_duration_note(
            dur,
            style=style,
            usable=True if qg_block.get("usable") is None else bool(qg_block.get("usable")),
            render_complete=exam_complete,
            mcq_count=mcq_count,
            has_vocab=has_vocab,
            poem=bool(meta_block.get("poem")),
            slide_count=len(lesson.slides),
        )
        if (dur < q["duration_min"] or not exam_complete) and note and note not in existing_details:
            warnings.append({"check": "duration_note", "detail": note})
        elif long_warn and long_warn not in existing_details:
            warnings.append({"check": "duration_note", "detail": long_warn})
    from vlp.qa.timeline_qa_adapter import run_v2_qa_checks

    v2_qa = run_v2_qa_checks(ep_dir, lesson, style)
    res["_v2_qa"] = v2_qa
    g1a_status = str((v2_qa.get("g1a_numeric") or {}).get("status") or "").upper()
    chk("g1a_numeric_consistency", g1a_status in {"PASS", "NOT_TESTED"}, g1a_status or "missing")
    g1b_status = str((v2_qa.get("g1b_voice_sync") or {}).get("status") or "").upper()
    chk("g1b_voice_sync", g1b_status == "PASS", g1b_status or "missing")
    for finding in v2_qa["g1a_numeric"]["findings"]:
        msg = str(finding.get("message") or "")
        if msg and msg not in existing_details:
            warnings.append({"check": "v2_g1a_numeric", "detail": msg})
            existing_details.add(msg)
    if g1b_status != "PASS":
        for defect in v2_qa["g1b_voice_sync"]["defects"]:
            msg = str(defect.get("message") or "")
            if msg and msg not in existing_details:
                warnings.append({"check": "v2_g1b_voice_sync", "detail": msg})
                existing_details.add(msg)
    struct_qa = v2_qa.get("lesson_structure") or {}
    struct_findings = list(struct_qa.get("findings") or [])
    struct_passed = bool(struct_qa.get("passed", True))
    if meta_block.get("lesson_mode") == "syllabus_concept" or not struct_passed:
        if meta_block.get("lesson_mode") == "syllabus_concept":
            frame_issues = check_instruction_frames(ep_dir, lesson)
            chk("instruction_frames", not frame_issues, frame_issues)
        res["lesson_structure"] = {
            "pass": struct_passed,
            "value": [str(f.get("message") or "") for f in struct_findings],
        }
        ok = ok and struct_passed
    for finding in struct_findings:
        msg = str(finding.get("message") or "")
        if msg and msg not in existing_details:
            warnings.append({"check": "lesson_structure", "detail": msg})
            existing_details.add(msg)
    try:
        pron = pronunciation_report(ep_dir, lesson)
    except Exception as exc:  # never let the advisory pronunciation check crash the gate
        pron = {"pass": True, "status": "ERROR", "value": str(exc), "defects": []}
    res["pronunciation"] = pron
    for d in pron.get("defects") or []:
        warnings.append({"check": "pronunciation", "detail": f"slide {d['slide']}: {d['message']}"})
    from vlp.sources.source_review import mode

    policy = mode()
    if policy == "enforce" and meta.get("captions") != "captions.srt":
        chk("delivery_integrity", False, "Generated caption track missing")
    if policy != "off" and meta.get("captions") == "captions.srt":
        issues = delivery_issues(ep_dir, lesson, style, dur)
        if policy == "enforce":
            issues.extend(encoded_media_issues(ep_dir))
            chk("delivery_integrity", not issues, issues)
            chk("voice_verified", v2_qa["g1b_voice_sync"]["status"] == "PASS" and pron["status"] == "PASS",
                [v2_qa["g1b_voice_sync"]["status"], pron["status"]])
        else:
            warnings.extend({"check": "delivery_integrity", "detail": issue} for issue in issues)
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


def delivery_issues(out: Path, lesson: Lesson, style: dict[str, Any], duration: float) -> list[str]:
    """Compare the actual subtitle track and speech plan with the lesson and movie length."""
    from vlp.delivery.publish import captions_srt

    problems: list[str] = []
    try:
        timeline = json.loads((out / "work/timeline.json").read_text(encoding="utf-8"))
        if captions_srt(timeline).strip() != (out / "captions.srt").read_text(encoding="utf-8").strip():
            problems.append("Captions differ from the rendered timeline")
        if abs(timeline["total"] - duration) > 0.5:
            problems.append("Timeline duration differs from final.mp4")
        previous = 0.0
        for index, (slide, row) in enumerate(zip(lesson.slides, timeline["slides"], strict=True), 1):
            if row.get("custom"):
                problems.append(f"Slide {index}: inspect replacement clip manually")
                continue
            expected = [resolve(it.lang, it.text, style, lesson.data.get("translit") or {},
                                base_lang=lesson.language, lesson_spoken=lesson.data.get("spoken_mr") or {})
                        for it in lesson.items(slide) if isinstance(it, Speech)]
            if expected != [(seg["lang"], seg["text"]) for seg in row["segs"]]:
                problems.append(f"Slide {index}: narration differs from lesson")
            for seg in row["segs"]:
                if not previous <= seg["t0"] < seg["t1"] <= duration + 0.1:
                    problems.append(f"Slide {index}: narration timing outside video or overlapping")
                previous = seg["t1"]
    except (KeyError, ValueError, TypeError, OSError, AttributeError, OverflowError):
        problems.append("Timeline or captions missing, incomplete or unreadable")
    return problems


def encoded_media_issues(out: Path) -> list[str]:
    """Compare decoded audio and representative slide frames with the approved render inputs."""
    import numpy as np
    from PIL import ImageChops, ImageStat

    from vlp.delivery import chunks
    from vlp.util import sha256_file

    def audio(path: Path) -> Any:
        result = subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "8000",
             "-t", "3600", "-f", "f32le", "-"], capture_output=True, timeout=120, check=True,
        )
        return np.frombuffer(result.stdout, dtype="<f4")

    issues: list[str] = []
    try:
        video = out / "final.mp4"
        manifest = chunks.load_manifest(out / "chunks")
        stitched = manifest["stitched"]
        rows = manifest["chunks"]
        if (not rows or stitched["video_sha256"] != sha256_file(video)
                or stitched["chunk_hashes"] != [row["hash"] for row in rows]):
            return ["Stitched video or chunk selection has changed"]
        expected, actual = audio(out / "work/final.wav"), audio(video)
        if abs(len(expected) - len(actual)) > 800 or not len(expected) or len(expected) >= 3600 * 8000:
            return ["Encoded audio duration could not be verified"]
        timeline = json.loads((out / "work/timeline.json").read_text(encoding="utf-8"))
        for i, (row, timing) in enumerate(zip(rows, timeline["slides"], strict=True)):
            name = row["file"]
            if Path(name).name != name or not name.endswith(".mp4") or (out / "chunks" / name).is_symlink():
                return ["Invalid chunk path"]
            start, end = (0.0 if i == 0 else timing["start"]), timing["end"]
            if abs(start - row["start"]) > .01 or abs(end - row["end"]) > .01 or not 0 <= start < end:
                return ["Slide boundaries differ from the rendered timeline"]
            for segment in timing["segs"]:
                a, b = round(segment["t0"] * 8000), round(segment["t1"] * 8000)
                x, y = expected[a:b], actual[a:b]
                if (len(x) != len(y) or not x.size or float(x @ x) < 1e-6
                        or not float(x @ y) >= .95 * float(np.linalg.norm(x) * np.linalg.norm(y))
                        or float(y @ y) < 1e-6):
                    issues.append(f"{row['id']}: encoded speech differs from the mix or is silent")
                    break
            when = max(start, end - min(.6, (end - start) / 2))
            frame = chunks.extract_frame(video, when)
            original = chunks.extract_frame(out / "chunks" / name, when - start)
            diff = ImageChops.difference(frame, original).convert("L")
            if ImageStat.Stat(diff).rms[0] > 8:
                issues.append(f"{row['id']}: encoded frame differs from source chunk")
    except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError, AttributeError, OverflowError):
        issues.append("Could not verify encoded audio and video. Rebuild the affected lesson.")
    return issues
