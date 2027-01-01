"""Reusable Pillow icons, reading illustrations and packaged Fluent artwork.

Zero external dependencies. Draws crisp, antialiased colorful icons for:
- Antonym & vocabulary pair cards (sun, moon, happy, sad, check_badge, cross_badge,
  slow_clock, fast_bolt, near_pin, far_horizon, start_play, finish_flag, arrow_up,
  arrow_down, big_circle, small_circle).
- Pedagogical callout headers & stage cards (lightbulb, warning_shield, target,
  trophy_star, question_badge).
"""

from __future__ import annotations

import json
import math
import re
import unicodedata
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

RGB = tuple[int, int, int]

CONCEPT_ICON_KEYS: tuple[str, ...] = (
    "bird", "water", "tree", "house",
    "sun",
    "moon",
    "happy",
    "sad",
    "check_badge",
    "cross_badge",
    "slow_clock",
    "fast_bolt",
    "near_pin",
    "far_horizon",
    "start_play",
    "finish_flag",
    "arrow_up",
    "arrow_down",
    "big_circle",
    "small_circle",
)

PEDAGOGY_ICON_KEYS: tuple[str, ...] = (
    "lightbulb",
    "warning_shield",
    "target",
    "trophy_star",
    "question_badge",
    "book_open",
    "magnifier",
)

_ASSETS = Path(__file__).resolve().parents[1] / "assets" / "icons"
_CATALOG: dict[str, dict[str, Any]] = json.loads((_ASSETS / "catalog.json").read_text(encoding="utf-8"))
_BIRD_POSES = ("bird_injured", "bird_flying", "bird_resting")
ICON_KEYS = CONCEPT_ICON_KEYS + PEDAGOGY_ICON_KEYS + _BIRD_POSES + tuple(_CATALOG)


@lru_cache(maxsize=4)
def _sheet(index: int) -> Image.Image:
    with Image.open(_ASSETS / f"{index:02}.webp") as sheet:
        return sheet.convert("RGBA")


def _fluent(key: str, size: int) -> Image.Image:
    index = int(_CATALOG[key]["index"])
    x, y = index % 8 * 160, index % 64 // 8 * 160
    tile = _sheet(index // 64).crop((x, y, x + 160, y + 160))
    return tile.resize((size, size), Image.Resampling.LANCZOS)

_WORD_TO_ICON: dict[str, str] = {
    "bird": "bird", "birds": "bird", "पक्षी": "bird", "पक्ष्याला": "bird", "पक्ष्याने": "bird",
    "पक्ष्याच्या": "bird", "पाखरू": "bird", "पाखराच्या": "bird",
    "water": "water", "पाणी": "water", "पाण्याचा": "water",
    "tree": "tree", "trees": "tree", "झाड": "tree", "झाडे": "tree", "वृक्ष": "tree",
    "house": "house", "home": "house", "घर": "house", "घरी": "house", "घरात": "house",
    # sun / day
    "दिवस": "sun", "सूर्य": "sun", "उजेड": "sun", "सकाळ": "sun", "प्रकाश": "sun",
    "day": "sun", "sun": "sun", "light": "sun", "morning": "sun", "bright": "sun",
    # moon / night
    "रात्र": "moon", "चंद्र": "moon", "अंधार": "moon", "संध्याकाळ": "moon",
    "night": "moon", "moon": "moon", "dark": "moon", "evening": "moon",
    # happy / joy
    "आनंद": "happy", "सुख": "happy", "हसणे": "happy", "हसू": "happy", "प्रसन्न": "happy",
    "happy": "happy", "joy": "happy", "smile": "happy", "glad": "happy",
    # sad / sorrow
    "दुःख": "sad", "दुख": "sad", "रडणे": "sad", "उदास": "sad", "शोक": "sad",
    "sad": "sad", "sorrow": "sad", "cry": "sad", "unhappy": "sad",
    # check / true
    "खरे": "check_badge", "सत्य": "check_badge", "बरोबर": "check_badge",
    "योग्य": "check_badge", "अचूक": "check_badge",
    "true": "check_badge", "right": "check_badge", "correct": "check_badge", "yes": "check_badge",
    # cross / false
    "खोटे": "cross_badge", "असत्य": "cross_badge", "चुकीचे": "cross_badge",
    "चूक": "cross_badge", "अयोग्य": "cross_badge",
    "false": "cross_badge", "wrong": "cross_badge", "incorrect": "cross_badge", "no": "cross_badge",
    # slow / clock
    "विलंब": "slow_clock", "उशीर": "slow_clock", "हळू": "slow_clock", "मंद": "slow_clock",
    "slow": "slow_clock", "late": "slow_clock", "delay": "slow_clock",
    # fast / bolt
    "घाई": "fast_bolt", "वेग": "fast_bolt", "जलद": "fast_bolt", "लवकर": "fast_bolt", "तातडी": "fast_bolt",
    "fast": "fast_bolt", "quick": "fast_bolt", "hurry": "fast_bolt", "speed": "fast_bolt",
    # near / far
    "जवळ": "near_pin", "नजीक": "near_pin", "समीप": "near_pin", "near": "near_pin", "close": "near_pin",
    "दूर": "far_horizon", "लांब": "far_horizon", "far": "far_horizon", "away": "far_horizon", "distant": "far_horizon",
    # start / finish
    "सुरुवात": "start_play", "आरंभ": "start_play", "प्रारंभ": "start_play", "start": "start_play", "begin": "start_play",
    "शेवट": "finish_flag", "अंत": "finish_flag", "समाप्ती": "finish_flag", "end": "finish_flag", "finish": "finish_flag",
    # up / down
    "वर": "arrow_up", "उंच": "arrow_up", "वरती": "arrow_up", "चढ": "arrow_up",
    "up": "arrow_up", "high": "arrow_up", "top": "arrow_up", "tall": "arrow_up",
    "खाली": "arrow_down", "नीच": "arrow_down", "उतार": "arrow_down",
    "down": "arrow_down", "low": "arrow_down", "bottom": "arrow_down", "short": "arrow_down",
    # big / small
    "मोठा": "big_circle", "मोठे": "big_circle", "विशाल": "big_circle", "भव्य": "big_circle",
    "big": "big_circle", "large": "big_circle", "huge": "big_circle",
    "लहान": "small_circle", "छोटा": "small_circle", "छोटे": "small_circle", "सूक्ष्म": "small_circle",
    "small": "small_circle", "tiny": "small_circle", "little": "small_circle",
}

PEDAGOGY_ICON_MAP: dict[str, str] = {
    "concept": "lightbulb",
    "split_callout": "lightbulb",
    "common_mistake": "warning_shield",
    "exam_trap_callout": "warning_shield",
    "practice": "target",
    "independent_practice": "target",
    "revision": "trophy_star",
    "takeaway_checklist": "trophy_star",
}

_MARKUP_RE = re.compile(r"\[\[|\]\]|\*\*|__|`|[().,!?]")
_BLANK_RE = re.compile(r"^[?_\-–—\s]+$")
_PAIR_SEPS = (" × ", "×", " ⇄ ", "⇄", " ↔ ", "↔", " – ", " — ", " - ", " : ")


def _clean_token(text: str) -> str:
    return _MARKUP_RE.sub("", text or "").strip().lower()


def _words(text: str) -> list[str]:
    text = unicodedata.normalize("NFC", text.casefold()).replace("\u200d", "").replace("\u200c", "")
    return re.findall(r"[a-z]+|[\u0900-\u0963\u0970-\u097f]+", text)


# CLDR short names only. Matching every related keyword would turn abstract terms into unrelated pictures.
_NAMES: dict[str, str] = {}
for _key, _item in _CATALOG.items():
    for _name in (_key[7:].replace("_", " "), *(_item.get(lang, "") for lang in ("en", "mr", "hi"))):
        _label = " ".join(_words(_name))
        if _label and not any(c.isdigit() for c in _name):
            _NAMES.setdefault(_label, _key)

_ALIASES = {
    "child": "मूल मुले मुलं मुलांना बच्चे बच्चा children",
    "boy": "मुलगा मुलाला मुलाने मुलाच्या मुलाकडे बालक लड़का लड़के boys",
    "girl": "मुलगी मुलीने मुलीला मुलीच्या बालिका लड़की girls",
    "teacher": "शिक्षक शिक्षिका गुरु अध्यापक teachers", "farmer": "शेतकरी किसान farmers",
    "health_worker": "डॉक्टर वैद्य doctor", "school": "शाळा शाळेत शाळेच्या शाळेतून विद्यालय स्कूल",
    "backpack": "दप्तर पिशवी बस्ता schoolbag", "straight_ruler": "पट्टी मोजपट्टी ruler",
    "red_apple": "apple apples सफरचंद सफरचंदे सेब", "banana": "केळे केळी केला केले bananas",
    "mango": "आंबा आंबे आम mangoes", "grapes": "द्राक्षे अंगूर", "tangerine": "संत्रे संत्री संतरा",
    "glass_of_milk": "milk दूध", "ear_of_corn": "मका कणीस मक्का corn",
    "basket": "टोपली टोपलीत टोपलीतून टोकरी", "beans": "डाळ कडधान्य दाल",
    "sheaf_of_rice": "धान्य दाणे गहू तांदूळ गेहूँ grain grains", "cooked_rice": "भात चावल rice",
    "sunflower": "सूर्यफूल सूरजमुखी", "test_tube": "परीक्षानळी परखनली", "magnet": "चुंबक",
    "dog": "कुत्रा कुत्र्याने कुत्र्याला कुत्रे कुत्ता dogs", "cat": "मांजर मांजरीने मांजरीला बिल्ली cats",
    "cow": "गाय गायी गाई गायीने cows", "ox": "बैल", "water_buffalo": "म्हैस भैंस buffalo",
    "elephant": "हत्ती हत्तीने हाथी elephants", "rabbit": "ससा सशाने सशाला खरगोश rabbits",
    "peacock": "मोर मोराने", "parrot": "पोपट पोपटाने तोता", "blackbird": "कावळा कावळ्याने कौआ crow",
    "butterfly": "फुलपाखरू फुलपाखरे तितली butterflies", "fish": "मासा मासे मछली",
    "horse": "घोडा घोडे घोड़ा horses", "lion": "सिंह शेर", "tiger": "वाघ बाघ",
    "seedling": "रोप रोपटे रोपटं पौधा plant sapling", "blossom": "फूल फुलं फुले फूलों flower flowers",
    "fallen_leaf": "पान पाने पत्ता leaf leaves", "cloud_with_rain": "पाऊस पावसात बारिश rain raining",
    "cloud": "ढग ढगांनी बादल clouds", "rainbow": "इंद्रधनुष्य इंद्रधनुष",
    "globe_showing_asia_australia": "पृथ्वी धरती earth globe", "microscope": "सूक्ष्मदर्शक",
    "automobile": "मोटार कार car cars", "bicycle": "सायकल सायकलीने साइकिल cycle bike",
    "train": "रेल्वे आगगाडी रेल", "sailboat": "होडी नौका नावेत boat", "airplane": "विमान विमानाने plane",
    "soccer_ball": "चेंडू गेंद ball football", "cricket_game": "क्रिकेट",
    "laptop": "संगणक कंप्यूटर computer", "person_running": "धावतो धावते धावला धावणे दौड़ना running",
    "person_swimming": "पोहणे पोहतो पोहते तैरना swimming", "person_walking": "चालणे walking",
}
for _noun, _forms in _ALIASES.items():
    _NAMES.update(dict.fromkeys(_forms.split(), "fluent_" + _noun))

for _noun, _forms in {
    "bird": "पक्ष्याचे पक्ष्याचा पक्ष्यांना पक्ष्याची पाखराला चिमणी चिड़िया",
    "tree": "झाडाखाली झाडावर झाडाला झाडाच्या झाडावरून पेड़",
    "water": "पाण्याने पाण्यात पाण्याचे पानी",
    "house": "घरभर घराच्या घरातून",
    "book_open": "पुस्तक पुस्तके किताब book books",
}.items():
    _WORD_TO_ICON.update(dict.fromkeys(_words(_forms), _noun))
_READING_GROUPS = {"Animals & Nature", "People & Body", "Objects", "Travel & Places", "Food & Drink", "Activities"}
_AMBIGUOUS = set(_words("पान पाने केले पर पट्टी नाव घरचा कळा bat bank key right left watch can orange fly light lightest"))
_NAMES.update({"school bus": "fluent_bus", "school bag": "fluent_backpack", "train station": "fluent_station"})


def _bird_pose(words: list[str], i: int) -> str:
    if {"नाही", "नाहीत", "नव्हता", "नहीं", "not", "never"}.intersection(words[max(0, i - 3):i + 5]):
        return "bird"
    nearby = set(words[max(0, i - 2):i + 3])
    if nearby.intersection({"जखमी", "घायाळ", "दुखापत", "जखमेवर", "घायल", "injured", "wounded", "hurt"}):
        return "bird_injured"
    if nearby.intersection({"उडणारा", "उडणारे", "उडाला", "उडाली", "उडतो", "उड़ता", "flying", "flew", "flies"}):
        return "bird_flying"
    if nearby.intersection({"बसलेला", "बसला", "बसली", "बसले", "बैठा", "perched", "rested", "resting", "sitting"}):
        return "bird_resting"
    return "bird"


def _matched(text: str, *, reading: bool) -> list[str]:
    words = _words(text)
    result: list[str] = []
    i = 0
    while i < len(words):
        for count in range(min(5, len(words) - i), 0, -1):
            phrase = " ".join(words[i:i + count])
            if reading and len(words) > 1 and phrase in _AMBIGUOUS:
                continue
            key = _WORD_TO_ICON.get(phrase) or _NAMES.get(phrase)
            if not key:
                continue
            if key == "bird":
                key = _bird_pose(words, i)
            if (reading and key not in {"bird", *_BIRD_POSES, "tree", "water", "house", "sun", "moon", "book_open"}
                    and _CATALOG.get(key, {}).get("category") not in _READING_GROUPS):
                continue
            if key not in result:
                result.append(key)
            i += count
            break
        else:
            i += 1
    return result


def resolve_word_icon(text: str) -> str | None:
    """Resolve a Marathi or English vocabulary word/phrase to a deterministic icon key."""
    raw = (text or "").strip()
    if not raw:
        return None
    if _BLANK_RE.fullmatch(raw) and ("_" in raw or "?" in raw):
        return "question_badge"
    cleaned = _clean_token(raw)
    if cleaned in _WORD_TO_ICON:
        return _WORD_TO_ICON[cleaned]
    phrase = " ".join(_words(raw))
    if not phrase or any(c.isdigit() for c in raw):
        return None
    return _WORD_TO_ICON.get(phrase) or _NAMES.get(phrase)


def resolve_callout_icon(
    *,
    stage: str = "",
    layout_family: str = "",
    purpose: str = "",
    tone: str = "",
    title: str = "",
) -> str:
    """Pick the contextual pedagogical icon for a callout card or slide header."""
    for key in (purpose, stage, layout_family):
        norm = (key or "").strip().lower()
        if norm in PEDAGOGY_ICON_MAP:
            return PEDAGOGY_ICON_MAP[norm]
    low_title = (title or "").strip().lower()
    if any(w in low_title for w in ("चूक", "सावधान", "trap", "mistake", "alert")):
        return "warning_shield"
    if any(w in low_title for w in ("सराव", "विचार", "practice", "think", "try")):
        return "target"
    if any(w in low_title for w in ("उजळणी", "लक्षात", "revision", "recap", "remember", "key")):
        return "trophy_star"
    if (tone or "").strip().lower() == "red":
        return "warning_shield"
    if (tone or "").strip().lower() == "green":
        return "trophy_star"
    return "lightbulb"


def reading_icons(line: str) -> list[str]:
    """Keep the subject's described state visible even when a sentence names several objects."""
    keys = _matched(line, reading=True)
    keys.sort(key=lambda key: key not in _BIRD_POSES)
    return keys[:3]


def reading_focus(lines: list[str]) -> dict[int, str]:
    """Select the subject once, or show distinct changes of state at their own cues."""
    candidates = [reading_icons(line) for line in lines]
    changes: dict[int, str] = {}
    for i, keys in enumerate(candidates):
        if keys and keys[0] in _BIRD_POSES and keys[0] not in changes.values():
            changes[i] = keys[0]
    if changes:
        return changes
    # One-off mentions in running prose are weak evidence of a teaching need.
    counts: dict[str, int] = {}
    for keys in candidates:
        for key in keys:
            counts[key] = counts.get(key, 0) + 1
    if counts:
        best = max(counts.values())
        leaders = [key for key, count in counts.items() if count == best]
        if best >= 2 and len(leaders) == 1:
            return {next(i for i, row in enumerate(candidates) if leaders[0] in row): leaders[0]}
        if len(lines) == len(counts) == 1 and len(_words(lines[0])) <= 4:
            return {0: leaders[0]}
    return {}


def resolve_slide_icons(slide: Mapping[str, Any]) -> list[str]:
    """Return ordered unique icon keys resolved for a slide (for visual_asset_plan metadata)."""
    found: list[str] = []

    def add(key: str | None) -> None:
        if key and key in ICON_KEYS and key not in found:
            found.append(key)

    intent = slide.get("visual_intent")
    intent_map = intent if isinstance(intent, Mapping) else {}
    family = str(intent_map.get("layout_family") or intent_map.get("purpose") or "")
    purpose = str(intent_map.get("purpose") or "")
    stage = str(slide.get("stage") or slide.get("pedagogy_stage") or "")
    if family == "vocab_card_grid" and slide.get("kind") == "steps":
        for row in slide.get("rows") or []:
            pair = row.get("pair") if isinstance(row, Mapping) else None
            if isinstance(pair, list) and len(pair) == 2:
                add(resolve_word_icon(str(pair[0])))
        return found
    if stage == "source_material" and not intent_map.get("callout"):
        body = slide.get("body") or []
        lines = [body] if isinstance(body, str) else [str(line) for line in body]
        for key in reading_focus(lines).values():
            add(key)
        return found

    callout = intent_map.get("callout")
    if isinstance(callout, Mapping):
        add(resolve_callout_icon(
            stage=stage,
            layout_family=family,
            purpose=purpose,
            tone=str(callout.get("tone") or callout.get("accent") or ""),
            title=str(callout.get("title") or ""),
        ))
    elif family in ("split_callout", "exam_trap_callout", "takeaway_checklist"):
        add(resolve_callout_icon(stage=stage, layout_family=family, purpose=purpose))

    raw_items: list[str] = []
    for field in ("body", "points", "reveal_body"):
        val = slide.get(field)
        if isinstance(val, list):
            raw_items.extend(str(x).strip() for x in val if str(x).strip())
        elif isinstance(val, str) and val.strip():
            raw_items.append(val.strip())

    for item in raw_items:
        matched_pair = False
        for sep in _PAIR_SEPS:
            if sep in item:
                left, right = item.split(sep, 1)
                add(resolve_word_icon(left))
                add(resolve_word_icon(right))
                matched_pair = True
                break
        if not matched_pair and family == "pair_card_grid":
            add(resolve_word_icon(item))

    return found


# --------------------------------------------------------------------------- drawing helpers


def _star4(d: ImageDraw.ImageDraw, cx: float, cy: float, r: float, fill: tuple[int, int, int, int]) -> None:
    ir = r * 0.34
    pts = [
        (cx, cy - r), (cx + ir, cy - ir), (cx + r, cy), (cx + ir, cy + ir),
        (cx, cy + r), (cx - ir, cy + ir), (cx - r, cy), (cx - ir, cy - ir),
    ]
    d.polygon(pts, fill=fill)


def _star5(d: ImageDraw.ImageDraw, cx: float, cy: float, r: float, fill: tuple[int, int, int, int]) -> None:
    pts: list[tuple[float, float]] = []
    for i in range(10):
        ang = math.radians(-90 + i * 36)
        rad = r if i % 2 == 0 else r * 0.44
        pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
    d.polygon(pts, fill=fill)


def _draw_sun(im: Image.Image, s: int) -> None:
    d = ImageDraw.Draw(im)
    c = s / 2
    d.ellipse((c - s * 0.46, c - s * 0.46, c + s * 0.46, c + s * 0.46), fill=(255, 224, 130, 58))
    for i in range(12):
        ang = math.radians(i * 30)
        r0 = s * 0.30
        r1 = s * (0.45 if i % 2 == 0 else 0.40)
        w = max(3, int(s * (0.048 if i % 2 == 0 else 0.036)))
        col = (245, 158, 11, 255) if i % 2 == 0 else (251, 191, 36, 255)
        d.line([(c + r0 * math.cos(ang), c + r0 * math.sin(ang)),
                (c + r1 * math.cos(ang), c + r1 * math.sin(ang))], fill=col, width=w)
    cr = s * 0.24
    d.ellipse((c - cr, c - cr, c + cr, c + cr), fill=(251, 191, 36, 255),
              outline=(234, 88, 12, 255), width=max(2, s // 30))
    hr = s * 0.10
    d.ellipse((c - cr * 0.55, c - cr * 0.55, c - cr * 0.55 + hr, c - cr * 0.55 + hr),
              fill=(254, 243, 199, 210))


def _draw_moon(im: Image.Image, s: int) -> None:
    d = ImageDraw.Draw(im)
    c = s / 2
    r_bg = s * 0.44
    d.ellipse((c - r_bg, c - r_bg, c + r_bg, c + r_bg), fill=(30, 41, 90, 255),
              outline=(99, 102, 241, 230), width=max(2, s // 32))
    cr = s * 0.26
    mx, my = c - s * 0.03, c + s * 0.01
    d.ellipse((mx - cr, my - cr, mx + cr, my + cr), fill=(253, 224, 71, 255))
    ox, oy = mx + cr * 0.42, my - cr * 0.22
    d.ellipse((ox - cr * 0.88, oy - cr * 0.88, ox + cr * 0.88, oy + cr * 0.88), fill=(30, 41, 90, 255))
    _star4(d, c + s * 0.20, c - s * 0.20, s * 0.085, (254, 249, 195, 255))
    _star4(d, c + s * 0.26, c + s * 0.05, s * 0.055, (199, 210, 254, 240))
    d.ellipse((c + s * 0.08, c - s * 0.30, c + s * 0.13, c - s * 0.25), fill=(254, 249, 195, 230))


def _draw_happy(im: Image.Image, s: int) -> None:
    d = ImageDraw.Draw(im)
    c = s / 2
    r = s * 0.42
    d.ellipse((c - r, c - r, c + r, c + r), fill=(253, 224, 71, 255),
              outline=(217, 119, 6, 255), width=max(3, s // 26))
    ch_r = s * 0.065
    for dx in (-0.21, 0.21):
        d.ellipse((c + dx * s - ch_r, c + 0.04 * s - ch_r, c + dx * s + ch_r, c + 0.04 * s + ch_r),
                  fill=(251, 146, 60, 140))
    er = s * 0.052
    for dx in (-0.15, 0.15):
        d.ellipse((c + dx * s - er, c - 0.11 * s - er, c + dx * s + er, c - 0.11 * s + er),
                  fill=(66, 32, 6, 255))
    sw = max(4, s // 18)
    d.arc((c - s * 0.23, c - s * 0.12, c + s * 0.23, c + s * 0.26),
          start=18, end=162, fill=(66, 32, 6, 255), width=sw)


def _draw_sad(im: Image.Image, s: int) -> None:
    d = ImageDraw.Draw(im)
    c = s / 2
    r = s * 0.42
    d.ellipse((c - r, c - r, c + r, c + r), fill=(191, 219, 254, 255),
              outline=(59, 130, 246, 255), width=max(3, s // 26))
    er = s * 0.05
    for dx in (-0.15, 0.15):
        d.ellipse((c + dx * s - er, c - 0.10 * s - er, c + dx * s + er, c - 0.10 * s + er),
                  fill=(30, 58, 138, 255))
    tx, ty = c + s * 0.18, c + s * 0.04
    d.polygon([(tx, ty - s * 0.07), (tx - s * 0.045, ty + s * 0.02), (tx + s * 0.045, ty + s * 0.02)],
              fill=(37, 99, 235, 255))
    d.ellipse((tx - s * 0.045, ty - s * 0.01, tx + s * 0.045, ty + s * 0.075), fill=(37, 99, 235, 255))
    sw = max(4, s // 18)
    d.arc((c - s * 0.20, c + s * 0.09, c + s * 0.20, c + s * 0.36),
          start=200, end=340, fill=(30, 58, 138, 255), width=sw)


def _draw_check_badge(im: Image.Image, s: int) -> None:
    d = ImageDraw.Draw(im)
    c = s / 2
    r = s * 0.43
    d.ellipse((c - r, c - r, c + r, c + r), fill=(22, 163, 74, 255),
              outline=(21, 128, 61, 255), width=max(3, s // 28))
    w = max(5, int(s * 0.095))
    pts = [(c - s * 0.20, c + s * 0.01), (c - s * 0.04, c + s * 0.17), (c + s * 0.22, c - s * 0.16)]
    d.line(pts, fill=(255, 255, 255, 255), width=w, joint="curve")


def _draw_cross_badge(im: Image.Image, s: int) -> None:
    d = ImageDraw.Draw(im)
    c = s / 2
    r = s * 0.43
    d.ellipse((c - r, c - r, c + r, c + r), fill=(220, 38, 38, 255),
              outline=(185, 28, 28, 255), width=max(3, s // 28))
    w = max(5, int(s * 0.095))
    d1 = s * 0.17
    d.line([(c - d1, c - d1), (c + d1, c + d1)], fill=(255, 255, 255, 255), width=w)
    d.line([(c + d1, c - d1), (c - d1, c + d1)], fill=(255, 255, 255, 255), width=w)


def _draw_slow_clock(im: Image.Image, s: int) -> None:
    d = ImageDraw.Draw(im)
    c = s / 2
    cy = c + s * 0.04
    r = s * 0.37
    d.rounded_rectangle((c - s * 0.10, cy - r - s * 0.09, c + s * 0.10, cy - r + s * 0.02),
                        radius=max(2, s // 24), fill=(15, 118, 110, 255))
    d.ellipse((c - r, cy - r, c + r, cy + r), fill=(255, 255, 255, 255),
              outline=(13, 148, 136, 255), width=max(4, s // 16))
    tw = max(2, s // 34)
    for ang_deg in (0, 90, 180, 270):
        ang = math.radians(ang_deg)
        d.line([(c + r * 0.68 * math.cos(ang), cy + r * 0.68 * math.sin(ang)),
                (c + r * 0.84 * math.cos(ang), cy + r * 0.84 * math.sin(ang))],
               fill=(100, 116, 139, 255), width=tw)
    hw = max(3, s // 20)
    d.line([(c, cy), (c, cy - r * 0.52)], fill=(15, 23, 42, 255), width=hw)
    d.line([(c, cy), (c + r * 0.42, cy + r * 0.16)], fill=(234, 88, 12, 255), width=hw)
    pr = s * 0.045
    d.ellipse((c - pr, cy - pr, c + pr, cy + pr), fill=(15, 23, 42, 255))


def _draw_fast_bolt(im: Image.Image, s: int) -> None:
    d = ImageDraw.Draw(im)
    c = s / 2
    r = s * 0.43
    d.ellipse((c - r, c - r, c + r, c + r), fill=(254, 243, 199, 255),
              outline=(234, 88, 12, 255), width=max(3, s // 26))
    pts = [
        (c + s * 0.04, c - s * 0.31),
        (c - s * 0.17, c + s * 0.03),
        (c - s * 0.01, c + s * 0.03),
        (c - s * 0.07, c + s * 0.31),
        (c + s * 0.19, c - s * 0.05),
        (c + s * 0.02, c - s * 0.05),
    ]
    d.polygon(pts, fill=(234, 88, 12, 255), outline=(154, 52, 18, 255))


def _draw_near_pin(im: Image.Image, s: int) -> None:
    d = ImageDraw.Draw(im)
    c = s / 2
    r = s * 0.43
    d.ellipse((c - r, c - r, c + r, c + r), fill=(204, 251, 241, 255),
              outline=(13, 148, 136, 255), width=max(3, s // 26))
    dr = s * 0.095
    d.ellipse((c - s * 0.18 - dr, c - dr, c - s * 0.18 + dr, c + dr), fill=(13, 148, 136, 255))
    d.ellipse((c + s * 0.18 - dr, c - dr, c + s * 0.18 + dr, c + dr), fill=(15, 118, 110, 255))
    w = max(3, s // 24)
    d.line([(c - s * 0.06, c), (c + s * 0.06, c)], fill=(15, 23, 42, 255), width=w)


def _draw_far_horizon(im: Image.Image, s: int) -> None:
    d = ImageDraw.Draw(im)
    c = s / 2
    r = s * 0.43
    d.ellipse((c - r, c - r, c + r, c + r), fill=(224, 231, 255, 255),
              outline=(79, 70, 229, 255), width=max(3, s // 26))
    dr = s * 0.075
    d.ellipse((c - s * 0.27 - dr, c - dr, c - s * 0.27 + dr, c + dr), fill=(79, 70, 229, 255))
    d.ellipse((c + s * 0.27 - dr, c - dr, c + s * 0.27 + dr, c + dr), fill=(99, 102, 241, 255))
    w = max(3, s // 28)
    for dx in (-0.11, 0.0, 0.11):
        d.line([(c + (dx - 0.035) * s, c), (c + (dx + 0.035) * s, c)], fill=(79, 70, 229, 220), width=w)


def _draw_start_play(im: Image.Image, s: int) -> None:
    d = ImageDraw.Draw(im)
    c = s / 2
    r = s * 0.43
    d.ellipse((c - r, c - r, c + r, c + r), fill=(22, 163, 74, 255),
              outline=(21, 128, 61, 255), width=max(3, s // 28))
    pts = [(c - s * 0.13, c - s * 0.20), (c - s * 0.13, c + s * 0.20), (c + s * 0.22, c)]
    d.polygon(pts, fill=(255, 255, 255, 255))


def _draw_finish_flag(im: Image.Image, s: int) -> None:
    d = ImageDraw.Draw(im)
    c = s / 2
    r = s * 0.43
    d.ellipse((c - r, c - r, c + r, c + r), fill=(254, 226, 226, 255),
              outline=(220, 38, 38, 255), width=max(3, s // 26))
    px = c - s * 0.18
    d.line([(px, c - s * 0.25), (px, c + s * 0.28)], fill=(30, 41, 59, 255), width=max(4, s // 20))
    fw, fh = s * 0.36, s * 0.24
    x0, y0 = px + s * 0.02, c - s * 0.24
    cw, ch = fw / 3, fh / 2
    for row in range(2):
        for col in range(3):
            fill = (30, 41, 59, 255) if (row + col) % 2 == 0 else (255, 255, 255, 255)
            d.rectangle((x0 + col * cw, y0 + row * ch, x0 + (col + 1) * cw, y0 + (row + 1) * ch), fill=fill)
    d.rectangle((x0, y0, x0 + fw, y0 + fh), outline=(30, 41, 59, 255), width=max(2, s // 40))


def _draw_arrow_up(im: Image.Image, s: int) -> None:
    d = ImageDraw.Draw(im)
    c = s / 2
    r = s * 0.43
    d.ellipse((c - r, c - r, c + r, c + r), fill=(37, 99, 235, 255),
              outline=(29, 78, 216, 255), width=max(3, s // 28))
    w = max(5, int(s * 0.09))
    d.line([(c, c + s * 0.21), (c, c - s * 0.16)], fill=(255, 255, 255, 255), width=w)
    d.polygon([(c, c - s * 0.26), (c - s * 0.18, c - s * 0.05), (c + s * 0.18, c - s * 0.05)],
              fill=(255, 255, 255, 255))


def _draw_arrow_down(im: Image.Image, s: int) -> None:
    d = ImageDraw.Draw(im)
    c = s / 2
    r = s * 0.43
    d.ellipse((c - r, c - r, c + r, c + r), fill=(234, 88, 12, 255),
              outline=(194, 65, 12, 255), width=max(3, s // 28))
    w = max(5, int(s * 0.09))
    d.line([(c, c - s * 0.21), (c, c + s * 0.16)], fill=(255, 255, 255, 255), width=w)
    d.polygon([(c, c + s * 0.26), (c - s * 0.18, c + s * 0.05), (c + s * 0.18, c + s * 0.05)],
              fill=(255, 255, 255, 255))


def _draw_big_circle(im: Image.Image, s: int) -> None:
    d = ImageDraw.Draw(im)
    c = s / 2
    r = s * 0.42
    d.ellipse((c - r, c - r, c + r, c + r), fill=(124, 58, 237, 255),
              outline=(91, 33, 182, 255), width=max(3, s // 26))
    r2 = s * 0.26
    d.ellipse((c - r2, c - r2, c + r2, c + r2), outline=(233, 213, 255, 230), width=max(3, s // 28))


def _draw_small_circle(im: Image.Image, s: int) -> None:
    d = ImageDraw.Draw(im)
    c = s / 2
    r_out = s * 0.40
    d.ellipse((c - r_out, c - r_out, c + r_out, c + r_out), fill=(243, 232, 255, 210),
              outline=(167, 139, 250, 220), width=max(2, s // 34))
    r_in = s * 0.16
    d.ellipse((c - r_in, c - r_in, c + r_in, c + r_in), fill=(124, 58, 237, 255))


def _draw_lightbulb(im: Image.Image, s: int) -> None:
    d = ImageDraw.Draw(im)
    c = s / 2
    for ang_deg in (-150, -120, -90, -60, -30):
        ang = math.radians(ang_deg)
        d.line([(c + s * 0.30 * math.cos(ang), c - s * 0.08 + s * 0.30 * math.sin(ang)),
                (c + s * 0.41 * math.cos(ang), c - s * 0.08 + s * 0.41 * math.sin(ang))],
               fill=(245, 158, 11, 255), width=max(3, s // 26))
    br = s * 0.23
    by = c - s * 0.07
    d.ellipse((c - br, by - br, c + br, by + br), fill=(253, 224, 71, 255),
              outline=(217, 119, 6, 255), width=max(3, s // 28))
    d.rectangle((c - s * 0.11, by + br * 0.65, c + s * 0.11, c + s * 0.24), fill=(253, 224, 71, 255))
    d.rounded_rectangle((c - s * 0.12, c + s * 0.20, c + s * 0.12, c + s * 0.34),
                        radius=max(2, s // 24), fill=(100, 116, 139, 255))
    d.rounded_rectangle((c - s * 0.08, c + s * 0.32, c + s * 0.08, c + s * 0.40),
                        radius=max(2, s // 28), fill=(71, 85, 105, 255))
    d.ellipse((c - br * 0.50, by - br * 0.50, c - br * 0.10, by - br * 0.10), fill=(255, 255, 255, 210))


def _draw_warning_shield(im: Image.Image, s: int) -> None:
    d = ImageDraw.Draw(im)
    c = s / 2
    pts = [
        (c, c - s * 0.43),
        (c + s * 0.36, c - s * 0.27),
        (c + s * 0.31, c + s * 0.14),
        (c, c + s * 0.43),
        (c - s * 0.31, c + s * 0.14),
        (c - s * 0.36, c - s * 0.27),
    ]
    d.polygon(pts, fill=(220, 38, 38, 255), outline=(153, 27, 27, 255))
    w = max(5, int(s * 0.095))
    d.line([(c, c - s * 0.22), (c, c + s * 0.06)], fill=(255, 255, 255, 255), width=w)
    dr = s * 0.058
    d.ellipse((c - dr, c + s * 0.18 - dr, c + dr, c + s * 0.18 + dr), fill=(255, 255, 255, 255))


def _draw_target(im: Image.Image, s: int) -> None:
    d = ImageDraw.Draw(im)
    c = s / 2
    for frac, col in ((0.43, (239, 68, 68, 255)), (0.30, (255, 255, 255, 255)),
                      (0.18, (239, 68, 68, 255)), (0.07, (255, 255, 255, 255))):
        r = s * frac
        d.ellipse((c - r, c - r, c + r, c + r), fill=col)
    w = max(3, s // 22)
    d.line([(c + s * 0.36, c - s * 0.36), (c + s * 0.03, c - s * 0.03)], fill=(30, 41, 59, 255), width=w)
    d.polygon([(c, c), (c + s * 0.12, c - s * 0.03), (c + s * 0.03, c - s * 0.12)], fill=(30, 41, 59, 255))


def _draw_trophy_star(im: Image.Image, s: int) -> None:
    d = ImageDraw.Draw(im)
    c = s / 2
    hw = max(3, s // 22)
    d.arc((c - s * 0.38, c - s * 0.28, c - s * 0.14, c + s * 0.04),
          start=90, end=270, fill=(217, 119, 6, 255), width=hw)
    d.arc((c + s * 0.14, c - s * 0.28, c + s * 0.38, c + s * 0.04),
          start=270, end=90, fill=(217, 119, 6, 255), width=hw)
    pts = [
        (c - s * 0.26, c - s * 0.34), (c + s * 0.26, c - s * 0.34),
        (c + s * 0.19, c + s * 0.08), (c - s * 0.19, c + s * 0.08),
    ]
    d.polygon(pts, fill=(250, 204, 21, 255), outline=(217, 119, 6, 255))
    d.rectangle((c - s * 0.06, c + s * 0.08, c + s * 0.06, c + s * 0.25), fill=(217, 119, 6, 255))
    d.rounded_rectangle((c - s * 0.22, c + s * 0.24, c + s * 0.22, c + s * 0.36),
                        radius=max(2, s // 26), fill=(180, 83, 9, 255))
    _star5(d, c, c - s * 0.14, s * 0.11, (255, 255, 255, 255))


def _draw_question_badge(im: Image.Image, s: int) -> None:
    d = ImageDraw.Draw(im)
    c = s / 2
    r = s * 0.42
    d.ellipse((c - r, c - r, c + r, c + r), fill=(254, 243, 199, 255),
              outline=(234, 88, 12, 255), width=max(3, s // 24))
    w = max(5, int(s * 0.085))
    d.arc((c - s * 0.16, c - s * 0.24, c + s * 0.16, c + s * 0.02),
          start=190, end=75, fill=(194, 65, 12, 255), width=w)
    d.line([(c, c - s * 0.01), (c, c + s * 0.10)], fill=(194, 65, 12, 255), width=w)
    dr = s * 0.052
    d.ellipse((c - dr, c + s * 0.22 - dr, c + dr, c + s * 0.22 + dr), fill=(194, 65, 12, 255))


_DRAWERS: dict[str, Any] = {
    "sun": _draw_sun,
    "moon": _draw_moon,
    "happy": _draw_happy,
    "sad": _draw_sad,
    "check_badge": _draw_check_badge,
    "cross_badge": _draw_cross_badge,
    "slow_clock": _draw_slow_clock,
    "fast_bolt": _draw_fast_bolt,
    "near_pin": _draw_near_pin,
    "far_horizon": _draw_far_horizon,
    "start_play": _draw_start_play,
    "finish_flag": _draw_finish_flag,
    "arrow_up": _draw_arrow_up,
    "arrow_down": _draw_arrow_down,
    "big_circle": _draw_big_circle,
    "small_circle": _draw_small_circle,
    "lightbulb": _draw_lightbulb,
    "warning_shield": _draw_warning_shield,
    "target": _draw_target,
    "trophy_star": _draw_trophy_star,
    "question_badge": _draw_question_badge,
}


def _reading_art(key: str, size: int) -> Image.Image:
    canvas = Image.new("RGBA", (320, 320))
    d = ImageDraw.Draw(canvas)
    navy, sky, gold = "#153653", "#46bce8", "#ffb53c"
    d.ellipse((10, 10, 310, 310), fill="#e0f6f1")
    if key == "bird" or key in _BIRD_POSES:
        if key != "bird_flying":
            d.line([(134, 225), (134, 255), (150, 255)], fill=navy, width=7)
            d.line([(178, 225), (178, 255), (194, 255)], fill=navy, width=7)
        d.polygon([(92, 167), (30, 140), (68, 212), (123, 215)], fill="#176aab", outline=navy, width=6)
        d.polygon([(223, 104), (290, 130), (222, 145)], fill=gold, outline=navy, width=5)
        d.ellipse((77, 100, 238, 244), fill=sky, outline=navy, width=6)
        d.ellipse((131, 57, 250, 171), fill=sky, outline=navy, width=6)
        d.ellipse((142, 118, 223, 192), fill=sky)
        d.ellipse((199, 94, 223, 118), fill=navy)
        d.ellipse((205, 97, 213, 105), fill="white")
        d.ellipse((78, 137, 176, 209), fill="#227ac2", outline=navy, width=5)
        d.arc((89, 144, 152, 188), 34, 150, fill="#9ceaff", width=5)
        if key == "bird_injured":
            d.line((197, 87, 222, 78), fill=navy, width=6)
            d.arc((213, 131, 252, 158), 190, 340, fill=navy, width=5)
            for angle in (-38, 38):
                patch = Image.new("RGBA", (96, 40))
                band = ImageDraw.Draw(patch)
                band.rounded_rectangle((1, 1, 94, 38), 16, fill="#fff2d6", outline=navy, width=4)
                band.rounded_rectangle((33, 6, 62, 33), 6, fill="#efac65")
                canvas.alpha_composite(patch.rotate(angle, expand=True), (77, 131))
        elif key == "bird_flying":
            d.polygon([(97, 180), (33, 60), (78, 83), (86, 43), (153, 135), (157, 180)],
                      fill="#227ac2", outline=navy, width=6)
            d.line([(56, 245), (100, 245)], fill="#227ac2", width=6)
            d.line([(75, 266), (125, 266)], fill="#227ac2", width=6)
        elif key == "bird_resting":
            d.line((44, 266, 269, 255), fill="#854826", width=17)
            d.ellipse((223, 223, 273, 250), fill="#208356")
            d.ellipse((194, 90, 227, 122), fill=sky)
            d.arc((194, 90, 225, 116), 0, 180, fill=navy, width=6)
    elif key == "tree":
        d.ellipse((55, 245, 265, 276), fill="#8dd9af")
        d.rounded_rectangle((139, 152, 181, 262), 8, fill="#c98248", outline=navy, width=5)
        for x, y in [(65, 85), (146, 85), (104, 35)]:
            d.ellipse((x, y, x + 112, y + 118), fill="#42b888", outline=navy, width=5)
        d.ellipse((105, 94, 214, 179), fill="#42b888")
        d.line([(160, 218), (160, 116)], fill=navy, width=6)
        d.line([(125, 138), (160, 170), (198, 132)], fill=navy, width=6)
    elif key == "house":
        d.rectangle((74, 126, 246, 254), fill="#fff3cf", outline=navy, width=6)
        d.polygon([(40, 144), (160, 42), (280, 144)], fill="#ef7455", outline=navy, width=7)
        d.rectangle((102, 171, 157, 254), fill=gold, outline=navy, width=5)
        d.rectangle((181, 171, 223, 215), fill=sky, outline=navy, width=5)
    elif key == "book_open":
        d.ellipse((10, 10, 310, 310), fill="#dbeafe")
        d.polygon([(44, 96), (156, 118), (156, 240), (44, 218)], fill="#ffffff", outline=navy, width=6)
        d.polygon([(276, 96), (164, 118), (164, 240), (276, 218)], fill="#fff7ed", outline=navy, width=6)
        d.line([(160, 116), (160, 244)], fill=gold, width=8)
        for dy in (142, 168, 194):
            d.line([(68, dy), (138, dy + 14)], fill="#64748b", width=5)
            d.line([(182, dy + 14), (252, dy)], fill="#64748b", width=5)
    elif key == "magnifier":
        d.ellipse((10, 10, 310, 310), fill="#fef3c7")
        d.line([(194, 194), (264, 264)], fill="#92400e", width=22)
        d.line([(194, 194), (264, 264)], fill=gold, width=10)
        d.ellipse((64, 64, 214, 214), fill="#e0f2fe", outline=navy, width=12)
        d.ellipse((78, 78, 200, 200), outline=gold, width=6)
        d.arc((92, 92, 174, 174), 205, 290, fill="#ffffff", width=10)
    else:
        d.polygon([(160, 34), (83, 153), (237, 153)], fill=sky, outline=navy, width=6)
        d.ellipse((71, 107, 249, 279), fill=sky, outline=navy, width=6)
        d.polygon([(160, 49), (92, 160), (228, 160)], fill=sky)
        d.arc((101, 131, 220, 246), 95, 163, fill="white", width=12)
    return canvas.resize((size, size), Image.Resampling.LANCZOS)


def resolve_step_icon(text: str, index: int = 0) -> str | None:
    """Choose a meaningful pedagogy/concept icon for a diagram step card."""
    low = (text or "").strip().lower()
    if any(k in low for k in ("वाचन", "वाचा", "उतारा", "कविता", "read", "passage", "poem")):
        return "book_open"
    if any(k in low for k in ("प्रश्न", "ओळखा", "question", "spot cue", "cue")):
        return "question_badge"
    if any(k in low for k in ("पुरावा", "शोध", "clue", "evidence", "find")):
        return "magnifier"
    if any(k in low for k in ("तपासा", "उत्तर", "पर्याय", "compare", "check", "verify")):
        return "check_badge"
    if any(k in low for k in ("विरुद्ध", "opposite")):
        return "cross_badge"
    if any(k in low for k in ("मूळ", "समान", "word", "similar")):
        return "lightbulb"
    return resolve_word_icon(low)


@lru_cache(maxsize=256)
def _render_cached(key: str, size: int) -> Image.Image:
    sz = max(16, int(size))
    if key in _CATALOG:
        return _fluent(key, sz)
    if key in {"bird", *_BIRD_POSES, "water", "tree", "house", "book_open", "magnifier"}:
        return _reading_art(key, sz)
    hi = sz * 2
    canvas = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
    drawer = _DRAWERS.get(key, _draw_lightbulb)
    drawer(canvas, hi)
    return canvas.resize((sz, sz), Image.Resampling.LANCZOS)


def draw_icon(key: str, size: int = 48) -> Image.Image:
    """Return a crisp, antialiased 2x-supersampled RGBA icon of (size, size) pixels."""
    return _render_cached(key, max(16, int(size))).copy()
