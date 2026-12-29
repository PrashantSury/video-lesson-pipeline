"""Lesson format: loading, the `say` narration mini-language, and deterministic validation.

A lesson is a JSON file with slides. Each slide has a `kind` (hook, steps, flow, mcq, practice,
recap, text) and a `say` list that drives narration, timing and on-screen reveals.

`say` items are strings or objects:
  "@r1 Marathi text"                  cue r1 fires when this phrase starts, default language
  "en: English text"                  switch voice language for this phrase
  "en[rate=-15%,pitch=+2Hz]: text"    per-phrase overrides (rate, pitch, volume, voice)
  "~1.5"                              explicit pause in seconds
  "~5t"                               thinking timer of 5 s (countdown on screen, ticks)
  "@ans"                              a cue on its own (fires at the next item)
  {"text": "...", "lang": "en", "rate": "-10%", "pitch": "+0Hz", "voice": "...", "cue": "r1",
   "pause_after": 0.6}
  {"pause": 2.0}  or  {"timer": 5}
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from vlp.util import read_json, sha256_json

FIGURE_NAME = re.compile(r"[a-zA-Z0-9_-]+\.png")
SLIDE_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")
LESSON_SCHEMA_VERSIONS = {1, 2}
KINDS = ("hook", "steps", "flow", "mcq", "practice", "recap", "text")
QUESTION_KINDS = ("mcq", "practice")
OVERRIDE_KEYS = ("rate", "pitch", "volume", "voice")
DIGITS = re.compile(r"[0-9०-९%]")
# VLP 2.0 optional additive fields (Sprint 14). Absent in legacy v1/v2 lessons; validated only when present.
DEPTH_PROFILES = ("quick", "standard", "deep")
SOURCE_MODES = ("textbook", "syllabus", "combined", "textbookless_iq", "not_applicable", "blocked")
PEDAGOGY_STAGES = ("hook", "concept", "guided_application", "misconception", "practice", "recap")
V2_LESSON_FIELDS = ("depth_profile", "source_mode", "provenance_digest")
V2_SLIDE_FIELDS = ("depth_profile", "source_mode", "provenance_digest", "pedagogy_stage", "visual_intent")
_SHA256_HEX = re.compile(r"[0-9a-f]{64}")
_NON_RENDERED_SLIDE_KEYS = frozenset({
    "teaching_intent", "layout_family", "objective_refs",
    "say", "kind", "color", "icon", "question_ref", "research_refs", "origin", "answer",
    "id", "chapter", "content_id", "provenance", "sources", "derived_from", "narration_kind",
    "section_id", "section_title", "answer_text", "thinking_seconds", "reveal_after_s",
    "estimated_seconds", "source_url", "related_urls", "narration_is_explanation",
    "outline_slide_id", "entry_ids", "parent_content_id", "mapped_crop",
    # VLP 2.0 optional scene metadata (never drawn as slide text)
    "depth_profile", "source_mode", "provenance_digest", "pedagogy_stage", "visual_intent",
    "cue_bindings", "teaching_style", "asset_status", "visual_asset_plan",
})
_PREFIX = re.compile(r"^(?P<lang>[a-z]{2,3})?(?:\[(?P<opts>[^\]]*)\])?:\s*", re.IGNORECASE)
STYLES = ("hook", "q", "ans", "ex", "n")
_STYLE_PREFIX = re.compile(r"^(?P<style>hook|q|ans|ex|n)(?:\[(?P<opts>[^\]]*)\])?:\s*")
_TRAIL_PAUSE = re.compile(r"\|(\d+(?:\.\d+)?)\s*$")
_RATE = re.compile(r"^[+-]\d{1,3}%$")
_PITCH = re.compile(r"^[+-]\d{1,3}Hz$")


class LessonError(ValueError):
    pass


@dataclass
class Speech:
    text: str
    lang: str
    cues: list[str] = field(default_factory=list)
    overrides: dict[str, str] = field(default_factory=dict)
    pause_after: float | None = None
    style: str = "n"  # n | hook | q | ans | ex (voice style offsets, see style.voices.<lang>.styles)


@dataclass
class Pause:
    duration: float
    timer: bool = False
    cues: list[str] = field(default_factory=list)


_INLINE_SWITCH = re.compile(r"(?<=[.!?,।])\s+(?=(?:[a-z]{2}|hook|ans|q|n)(?:\[[^\]]*\])?:\s)")


def _parse_overrides(raw: str | None) -> dict[str, str]:
    out: dict[str, str] = {}
    if not raw:
        return out
    for part in raw.split(","):
        if not part.strip():
            continue
        if "=" not in part:
            raise LessonError(f"bad override '{part}' (use key=value)")
        key, value = (s.strip() for s in part.split("=", 1))
        if key not in OVERRIDE_KEYS:
            raise LessonError(f"unknown override '{key}' (allowed: {', '.join(OVERRIDE_KEYS)})")
        out[key] = value
    _check_overrides(out)
    return out


def _check_overrides(values: dict[str, str]) -> None:
    if "rate" in values and not _RATE.match(values["rate"]):
        raise LessonError(f"rate '{values['rate']}' must look like -10% or +5%")
    if "volume" in values and not _RATE.match(values["volume"]):
        raise LessonError(f"volume '{values['volume']}' must look like -10% or +5%")
    if "pitch" in values and not _PITCH.match(values["pitch"]):
        raise LessonError(f"pitch '{values['pitch']}' must look like +2Hz or -3Hz")


def parse_say(items: list[Any], default_lang: str) -> list[Speech | Pause]:
    out: list[Speech | Pause] = []
    pending: list[str] = []
    for raw in items:
        if isinstance(raw, dict):
            if "cue" in raw and raw["cue"] is not None and not isinstance(raw["cue"], str):
                raise LessonError("say cue must be a string")
            cues = pending + ([raw["cue"]] if raw.get("cue") else [])
            pending = []
            if "pause" in raw or "timer" in raw:
                timer = "timer" in raw
                out.append(Pause(float(raw["timer"] if timer else raw["pause"]), timer, cues))
                continue
            text = str(raw.get("text", "")).strip()
            if not text:
                raise LessonError(f"say object without text: {raw}")
            overrides = {k: str(raw[k]) for k in OVERRIDE_KEYS if raw.get(k)}
            _check_overrides(overrides)
            pa = raw.get("pause_after")
            style = str(raw.get("style", "n"))
            if style not in STYLES:
                raise LessonError(f"unknown style '{style}' (use one of {', '.join(STYLES)})")
            out.append(Speech(text, str(raw.get("lang", default_lang)), cues, overrides,
                              float(pa) if pa is not None else None, style))
            continue
        token = str(raw).strip()
        while token.startswith("@"):
            name, _, rest = token[1:].partition(" ")
            pending.append(name)
            token = rest.strip()
        if not token:
            continue
        if token.startswith("~"):
            value = token[1:]
            timer = value.endswith("t")
            try:
                duration = float(value.rstrip("t"))
            except ValueError as exc:
                raise LessonError(f"bad pause '{token}'") from exc
            out.append(Pause(duration, timer, pending))
            pending = []
            continue
        # trailing "|0.8" = explicit pause after this phrase (seconds)
        trail = _TRAIL_PAUSE.search(token)
        pause_after = float(trail.group(1)) if trail else None
        if trail:
            token = token[:trail.start()].rstrip()
        # "मराठी वाक्य. en: English sentence." switches voice mid-item (after . ! ? , or ।)
        for piece in _INLINE_SWITCH.split(token):
            lang, overrides, style = default_lang, {}, "n"
            sm = _STYLE_PREFIX.match(piece)
            if sm:
                style = sm.group("style")
                overrides = _parse_overrides(sm.group("opts"))
                piece = piece[sm.end():].strip()
            else:
                match = _PREFIX.match(piece)
                if match and (match.group("lang") or match.group("opts") is not None):
                    lang = (match.group("lang") or default_lang).lower()
                    overrides = _parse_overrides(match.group("opts"))
                    piece = piece[match.end():].strip()
            if not piece:
                raise LessonError(f"empty phrase in say item '{raw}'")
            out.append(Speech(piece, lang, pending, overrides, pause_after, style))
            pending = []
    if pending:
        out.append(Pause(0.01, False, pending))
    return out


@dataclass
class Lesson:
    path: Path
    data: dict[str, Any]

    @classmethod
    def load(cls, path: Path) -> Lesson:
        if not Path(path).is_file():
            raise LessonError(f"Lesson file not found: {path}")
        try:
            data = read_json(path)
        except ValueError as exc:
            raise LessonError(f"{path}: invalid JSON ({exc})") from exc
        if "schema_version" in data:
            ver = data["schema_version"]
            if type(ver) is not int or ver not in LESSON_SCHEMA_VERSIONS:
                raise LessonError(f"Unsupported lesson schema version: {ver!r}")
        return cls(Path(path), data)

    @property
    def language(self) -> str:
        return str(self.data.get("language", "en"))

    @property
    def slides(self) -> list[dict[str, Any]]:
        return list(self.data.get("slides", []))

    def sha256(self) -> str:
        figures = [self.figure_digest(slide) for slide in self.slides if "figure" in slide]
        return sha256_json([self.data, figures] if figures else self.data)

    def figure_path(self, slide: dict[str, Any]) -> Path:
        """Resolve a prepared graphic inside the episode's own asset folder."""
        name = slide["figure"]
        if not isinstance(name, str) or not FIGURE_NAME.fullmatch(name):
            raise LessonError("figure must be a PNG filename, such as cell-diagram.png")
        if slide.get("kind") not in {"text", "steps", "mcq", "practice"}:
            raise LessonError("figure is supported on text, steps, mcq and practice slides")
        folder = self.path.with_suffix(".assets").resolve()
        path = (folder / name).resolve()
        if not path.is_relative_to(folder) or not path.is_file():
            raise LessonError(f"figure not found in the lesson asset folder: {name}")
        return path

    def figure_digest(self, slide: dict[str, Any]) -> str:
        from vlp.util import sha256_file

        return sha256_file(self.figure_path(slide))

    def items(self, slide: dict[str, Any]) -> list[Speech | Pause]:
        return parse_say(slide.get("say", []), self.language)

    def questions(self) -> list[tuple[int, dict[str, Any]]]:
        return [(i, s) for i, s in enumerate(self.slides, 1) if s.get("kind") in QUESTION_KINDS]

    def all_text(self) -> list[tuple[str, str]]:
        """(where, text) for every string that is drawn on screen; used by the glyph check."""
        out: list[tuple[str, str]] = []

        def walk(where: str, value: Any) -> None:
            if isinstance(value, str):
                out.append((where, value))
            elif isinstance(value, list):
                for i, v in enumerate(value):
                    walk(f"{where}[{i}]", v)
            elif isinstance(value, dict):
                for k, v in value.items():
                    if k in ("figure_marks", "figure_mark_mode", "figure_layout"):
                        continue
                    if k not in _NON_RENDERED_SLIDE_KEYS:
                        walk(f"{where}.{k}", v)

        for i, slide in enumerate(self.slides, 1):
            walk(f"slide{i}", slide)
        for key in ("header", "thumb"):
            walk(key, self.data.get(key, {}))
        return out


def known_cues(slide: dict[str, Any]) -> set[str]:
    cues = _layout_cues(slide)
    marks = slide.get("figure_marks")
    if isinstance(marks, list):
        cues.update(m["cue"] for m in marks if isinstance(m, dict) and isinstance(m.get("cue"), str))
    return cues


def _layout_cues(slide: dict[str, Any]) -> set[str]:
    """Element names a slide can reveal with @cue (must match render/layouts.py)."""
    kind = slide.get("kind")
    n = {"steps": len(slide.get("rows", [])), "flow": len(slide.get("steps", [])),
         "recap": len(slide.get("points", [])), "text": len(slide.get("body", []) if isinstance(slide.get("body"), list)
                                                           else [1])}
    if kind == "hook":
        return {"title", "badge"}
    if kind in QUESTION_KINDS:
        cues = {"q", "ans", "why", *(f"o{k}" for k in range(1, len(slide.get("options", [])) + 1))}
        why_steps = slide.get("why_steps")
        if isinstance(why_steps, list):
            for step in why_steps:
                if isinstance(step, dict) and isinstance(step.get("cue"), str) and step["cue"].strip():
                    cues.add(step["cue"].strip())
        return cues
    prefix = {"steps": "r", "flow": "r", "recap": "p", "text": "b"}[kind]
    extra = set({"steps": {"tip"}, "recap": {"next"}}.get(kind, set()))
    if kind == "text":
        rc = slide.get("reveal_cue")
        if isinstance(rc, str) and rc.strip():
            extra.add(rc.strip())
    return extra | {f"{prefix}{k}" for k in range(1, n[kind] + 1)}


def accepted_answers(slide: dict[str, Any]) -> list[int]:
    raw = slide.get("answer")
    if type(raw) is int:
        return [raw]
    if isinstance(raw, list) and raw and all(type(item) is int for item in raw):
        return list(raw)
    return []


def _v2_field_errors(where: str, data: dict[str, Any], fields: tuple[str, ...]) -> list[str]:
    """Validate optional VLP 2.0 fields when present (None means unset). Legacy lessons have none."""
    errors: list[str] = []
    for name in fields:
        if name not in data or data[name] is None:
            continue
        value = data[name]
        if name == "depth_profile" and (not isinstance(value, str) or value not in DEPTH_PROFILES):
            errors.append(f"{where}: depth_profile {value!r} not in {DEPTH_PROFILES}")
        elif name == "source_mode" and (not isinstance(value, str) or value not in SOURCE_MODES):
            errors.append(f"{where}: source_mode {value!r} not in {SOURCE_MODES}")
        elif name == "provenance_digest" and (not isinstance(value, str) or not _SHA256_HEX.fullmatch(value)):
            errors.append(f"{where}: provenance_digest must be a 64-character lowercase SHA-256 hex digest")
        elif name == "pedagogy_stage" and (not isinstance(value, str) or value not in PEDAGOGY_STAGES):
            errors.append(f"{where}: pedagogy_stage {value!r} not in {PEDAGOGY_STAGES}")
        elif name == "visual_intent":
            if isinstance(value, str):
                if not value.strip():
                    errors.append(f"{where}: visual_intent must not be empty")
            elif isinstance(value, dict):
                purpose = value.get("purpose", value.get("kind"))
                if not isinstance(purpose, str) or not purpose.strip():
                    errors.append(f"{where}: visual_intent object needs a non-empty 'purpose'")
            else:
                errors.append(f"{where}: visual_intent must be a string or an object")
    return errors


def validate(lesson: Lesson, speech_rules: dict[str, Any], voices: dict[str, Any],
             style: dict[str, Any] | None = None, *, theme: str | None = None) -> list[str]:
    """Deterministic structural checks. Returns error strings (empty = valid).

    With `style` given, also checks that every English word spoken by a transliterating voice has a
    spoken form (lesson `translit`, style `translit.<lang>.words` or the built-in map)."""
    from vlp.audio.speech import leftover_latin, resolve

    words = lesson.data.get("translit") or {}
    spoken_mr = lesson.data.get("spoken_mr") or {}
    d = lesson.data
    errors: list[str] = []
    if "schema_version" in d:
        ver = d["schema_version"]
        if type(ver) is not int or ver not in LESSON_SCHEMA_VERSIONS:
            errors.append(f"unsupported lesson schema version: {ver!r}")
    errors.extend(_v2_field_errors("lesson", d, V2_LESSON_FIELDS))
    for key in ("id", "title", "slides", "youtube"):
        if key not in d:
            errors.append(f"missing top-level '{key}'")
    if errors:
        return errors
    yt = d["youtube"]
    if not yt.get("title"):
        errors.append("youtube.title is required")
    if not d["slides"]:
        errors.append("at least one slide is required")
    chapters = 0
    seen_ids: set[str] = set()
    seen_content_ids: set[str] = set()
    for i, slide in enumerate(d["slides"], 1):
        kind = slide.get("kind")
        if isinstance(slide, dict):
            errors.extend(_v2_field_errors(f"slide {i}", slide, V2_SLIDE_FIELDS))
        if "layout_family" in slide:
            from vlp.lessons.teaching import family

            if slide["layout_family"] != family(slide):
                errors.append(f"slide {i}: layout family does not match the teaching structure")
        if slide.get("id") is not None:
            sid = str(slide["id"])
            if not SLIDE_ID.fullmatch(sid):
                errors.append(f"slide {i}: id '{sid}' must be lowercase letters, digits, - or _ (max 40 characters)")
            elif sid in seen_ids:
                errors.append(f"slide {i}: id '{sid}' is used by another slide")
            seen_ids.add(sid)
        if slide.get("content_id") is not None:
            cid = str(slide["content_id"]).strip()
            if not cid:
                errors.append(f"slide {i}: content_id must be a non-empty string")
            elif cid in seen_content_ids:
                errors.append(f"slide {i}: duplicate content_id '{cid}' is used by another slide")
            seen_content_ids.add(cid)
        if kind not in KINDS:
            errors.append(f"slide {i}: kind '{kind}' not in {KINDS}")
            continue
        if "figure_layout" in slide:
            if "figure" not in slide or slide["figure_layout"] not in ("left", "full", "evidence"):
                errors.append(f"slide {i}: figure_layout requires a figure and must be left, full or evidence")
            elif slide["figure_layout"] == "evidence" and kind != "mcq":
                errors.append(f"slide {i}: evidence figure_layout requires an MCQ")
            elif slide["figure_layout"] == "full":
                heading = slide.get("heading")
                if kind != "text" or slide.get("layout") == "question" or not isinstance(heading, str) or not heading.strip():
                    errors.append(f"slide {i}: full figure_layout requires a text slide with a heading and no question layout")
                body = slide.get("body", [])
                body = [body] if isinstance(body, str) else body
                if not isinstance(body, list) or len(body) > 1 or any(
                    not isinstance(line, str) or not line.strip() or len(line.splitlines()) != 1 for line in body
                ):
                    errors.append(f"slide {i}: full figure_layout accepts at most one short caption")
                    continue
                if body and style:
                    from vlp.render.figure_layout import fit_caption
                    from vlp.render.text import FontBook
                    from vlp.render.theme import make_theme, resolve_theme

                    name = resolve_theme(theme, d.get("theme"), style=style.get("theme"))
                    book = FontBook(style, name)
                    video = style["video"]
                    page = make_theme(name, book, int(video["width"]), int(video["height"])).for_kind("text", slide)
                    fit_caption(book, page.X1 - page.X0, body[0])
                    if book.report.overflow:
                        errors.append(f"slide {i}: figure caption does not fit one line in {name}")
        if slide.get("chapter"):
            chapters += 1
        try:
            items = parse_say(slide.get("say", []), lesson.language)
        except LessonError as exc:
            errors.append(f"slide {i}: {exc}")
            continue
        if not any(isinstance(it, Speech) for it in items):
            errors.append(f"slide {i}: no narration in 'say'")
        for it in items:
            if isinstance(it, Speech):
                vlang, _spoken = resolve(it.lang, it.text, style or {}, words, base_lang=lesson.language, lesson_spoken=spoken_mr)
                if vlang not in voices:
                    errors.append(f"slide {i}: no voice configured for language '{vlang}'")
                rules = speech_rules.get(vlang, {})
                if rules.get("forbid_digits") and DIGITS.search(it.text):
                    errors.append(f"slide {i}: digits or % in '{vlang}' speech ('{it.text[:40]}'): "
                                  "write numbers as words so the voice reads them correctly")
                if style:
                    left = leftover_latin(it.lang, it.text, style, words, base_lang=lesson.language, lesson_spoken=spoken_mr)
                    if left:
                        errors.append(f"slide {i}: English word(s) {sorted(set(left))} have no spoken Devanagari form: add them "
                                      "to the lesson's \"translit\" or style translit.<lang>.words")
                for word in rules.get("forbid_words", []):
                    if word and word in it.text:
                        errors.append(f"slide {i}: '{word}' is in speech_rules.{vlang}.forbid_words")
        used = {c for it in items for c in it.cues}
        if "figure_marks" in slide or "figure_mark_mode" in slide or slide.get("figure_layout") == "evidence":
            from vlp.figures.figure_marks import resolve_marks

            try:
                resolve_marks(lesson, slide, used)
            except LessonError as exc:
                errors.append(f"slide {i}: {exc}")
        unknown = used - known_cues(slide)
        if unknown:
            errors.append(f"slide {i}: unknown cue(s) {sorted(unknown)}; this {kind} slide has "
                          f"{sorted(known_cues(slide))}")
        if kind in QUESTION_KINDS:
            options = slide.get("options")
            ans_list = accepted_answers(slide)
            if not isinstance(options, list) or len(options) < 2:
                errors.append(f"slide {i}: needs a list of options")
            elif (
                not ans_list
                or len(set(ans_list)) != len(ans_list)
                or any(not 1 <= a <= len(options) for a in ans_list)
            ):
                errors.append(f"slide {i}: answer must be an option number 1..{len(options)}")
            elif len({str(o).strip().lower() for o in options}) != len(options):
                errors.append(f"slide {i}: options must be distinct")
            elif len(ans_list) > 1 and (
                not isinstance(slide.get("question_ref"), dict)
                or not slide["question_ref"].get("key")
                or type(slide["question_ref"].get("q")) is not int
            ):
                errors.append(f"slide {i}: multiple answers require a verified official question_ref")
            cues = {c for it in items for c in it.cues}
            if "ans" not in cues:
                errors.append(f"slide {i}: say must contain an @ans cue where the answer is revealed")
            timer_indexes = [idx for idx, it in enumerate(items) if isinstance(it, Pause) and it.timer and it.duration > 0]
            if not timer_indexes:
                errors.append(f"slide {i}: add a thinking timer (e.g. \"~5t\") before the answer")
            else:
                ans_indexes = [idx for idx, it in enumerate(items) if "ans" in it.cues or "why" in it.cues]
                option_indexes = [
                    idx for idx, it in enumerate(items)
                    if any(c == "q" or (c.startswith("o") and c[1:].isdigit()) for c in it.cues)
                ]
                if ans_indexes and min(timer_indexes) >= min(ans_indexes):
                    errors.append(f"slide {i}: thinking timer must appear before @ans reveal")
                if option_indexes and max(timer_indexes) <= max(option_indexes):
                    errors.append(f"slide {i}: thinking timer must follow question and option narration")
            ref = slide.get("question_ref")
            if ref is not None and (not isinstance(ref, dict) or "key" not in ref or "q" not in ref):
                errors.append(f"slide {i}: question_ref must be {{'key': 'exam/class/paper/subject/YEAR-SET', 'q': N}}")
    if chapters and chapters < 3:
        errors.append("YouTube needs at least 3 chapters; mark 3+ slides with 'chapter' or none")
    return errors
