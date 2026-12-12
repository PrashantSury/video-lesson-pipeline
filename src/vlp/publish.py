"""YouTube metadata, chapters and captions, with YouTube's real limits.

* title: 100 characters, no < or >
* description: 5000 BYTES (UTF-8). A Devanagari letter is 3 bytes, so ~1,600 Marathi letters max.
* tags: 500 characters total, counting commas and the quotes YouTube adds around tags with spaces.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from vlp.util import atomic_write_text, utf8_len

TITLE_MAX_CHARS = 100
DESCRIPTION_MAX_BYTES = 5000
TAGS_MAX_CHARS = 500


def ts(sec: float) -> str:
    sec = int(sec)
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}" if sec >= 3600 else f"{sec // 60}:{sec % 60:02d}"


def tag_len(tags: list[str]) -> int:
    return sum(len(t) + (2 if " " in t else 0) for t in tags) + max(0, len(tags) - 1)


def chapters(lesson: dict[str, Any], timeline: dict[str, Any]) -> list[tuple[float, str]]:
    out: list[tuple[float, str]] = []
    for i, (slide, t) in enumerate(zip(lesson["slides"], timeline["slides"], strict=True)):
        if slide.get("chapter"):
            out.append((0.0 if not out else t["start"], slide["chapter"]))
        _ = i
    return out


def limit_errors(title: str, description: str, tags: list[str]) -> list[str]:
    errors = []
    if len(title) > TITLE_MAX_CHARS:
        errors.append(f"title is {len(title)} characters (max {TITLE_MAX_CHARS})")
    if utf8_len(description) > DESCRIPTION_MAX_BYTES:
        errors.append(f"description is {utf8_len(description)} bytes (max {DESCRIPTION_MAX_BYTES} bytes, UTF-8)")
    if tag_len(tags) > TAGS_MAX_CHARS:
        errors.append(f"tags total {tag_len(tags)} characters (max {TAGS_MAX_CHARS})")
    for field_name, value in (("title", title), ("description", description)):
        if "<" in value or ">" in value:
            errors.append(f"{field_name} contains < or >, which YouTube rejects")
    return errors


def metadata(lesson: dict[str, Any], timeline: dict[str, Any], series: dict[str, Any],
             channel_yt: dict[str, Any] | None) -> dict[str, Any]:
    yt = lesson["youtube"]
    chs = chapters(lesson, timeline)
    parts = [yt.get("intro", "").strip()]
    if len(chs) >= 3:
        heading = series.get("labels", {}).get("chapters", "Chapters")
        parts.append(f"{heading}:\n" + "\n".join(f"{ts(a)} {b}" for a, b in chs))
    if yt.get("sources_note"):
        parts.append(yt["sources_note"])
    if series.get("description_footer"):
        parts.append(series["description_footer"].strip())
    if yt.get("hashtags"):
        parts.append(" ".join(yt["hashtags"]))
    description = "\n\n".join(p for p in parts if p)
    ch = channel_yt or {}
    return {
        "title": yt["title"], "description": description, "tags": list(yt.get("tags", [])),
        "categoryId": str(ch.get("category_id", series.get("category_id", "27"))),
        "defaultLanguage": ch.get("default_language", lesson.get("language", "en")),
        "defaultAudioLanguage": ch.get("default_audio_language", lesson.get("language", "en")),
        "privacyStatus": ch.get("default_privacy", "unlisted"),
        "selfDeclaredMadeForKids": ch.get("made_for_kids"),
        "containsSyntheticMedia": ch.get("contains_synthetic_media"),
        "chapters": chs, "description_bytes": utf8_len(description),
    }


def captions_srt(timeline: dict[str, Any]) -> str:
    def f(t: float) -> str:
        ms = int(round(t * 1000))
        return f"{ms // 3600000:02d}:{ms % 3600000 // 60000:02d}:{ms % 60000 // 1000:02d},{ms % 1000:03d}"
    out, n = [], 1
    for s in timeline["slides"]:
        for g in s["segs"]:
            out.append(f"{n}\n{f(g['t0'])} --> {f(g['t1'] + 0.1)}\n{g['text']}\n")
            n += 1
    return "\n".join(out)


def write_captions(timeline: dict[str, Any], path: Path) -> None:
    atomic_write_text(path, captions_srt(timeline))


def script_md(lesson: dict[str, Any], timeline: dict[str, Any] | None, items_by_slide: list[list[Any]],
              review_items: list[dict[str, Any]] | None = None) -> str:
    lines = [f"# {lesson.get('id', '')} · {lesson.get('title', '')}", "",
             "Review copy of the narration and on-screen answers. [lang] = voice used for that phrase.", ""]
    for i, (slide, items) in enumerate(zip(lesson["slides"], items_by_slide, strict=True), 1):
        when = ""
        if timeline:
            t = timeline["slides"][i - 1]
            when = f"  ({ts(t['start'])}–{ts(t['end'])})"
        lines.append(f"## {i}. {slide.get('chapter') or slide['kind']}{when}")
        if slide["kind"] in ("mcq", "practice"):
            if slide.get("tag"):
                lines.append(f"**{slide['tag']}**  ")
            lines.append(f"**Q:** {slide.get('q', '')} {slide.get('q2', '')}  ")
            for j, o in enumerate(slide.get("options", []), 1):
                lines.append(f"({j}) {o}{'  ✅' if j == slide.get('answer') else ''}  ")
            if slide.get("why"):
                lines.append(f"**Why:** {slide['why']}  ")
        lines.append("")
        for it in items:
            if hasattr(it, "text"):
                extra = ",".join(f"{k}={v}" for k, v in it.overrides.items())
                lines.append(f"- [{it.lang}{'|' + extra if extra else ''}{'|' + it.style if it.style != 'n' else ''}] {it.text}")
            elif it.timer:
                lines.append(f"- (thinking timer {it.duration:g} s)")
            else:
                lines.append(f"- (pause {it.duration:g} s)")
        lines.append("")
    if review_items:
        lines += ["## Needs human review", ""]
        for item in review_items:
            mark = "x" if item.get("signed_off") else " "
            lines.append(f"- [{mark}] **{item['id']}** ({item['kind']}): {item['detail']}")
    return "\n".join(lines) + "\n"
