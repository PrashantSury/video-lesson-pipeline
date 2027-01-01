"""What is actually spoken: transliteration and spoken-form normalization into the voice's script.

Voice v2 reads English words with the single Marathi voice by writing them in Devanagari
("book" -> "बुक"), and normalizes formal/written Marathi spellings into natural spoken Marathi
("समजले" -> "समजलं", "पहिले तुमचे" -> "पहिलं तुमचं") for edge-tts. The slides keep the original
textbook text; only the *spoken* text changes. This is configured per language under `translit:`
in the style (see config/style.example.yaml):

    translit:
      mr:
        mode: devanagari      # devanagari = one voice reads everything; voice = `en:` switches to the en voice
        from: [en]            # languages whose `en:` phrases this voice reads (mode devanagari)
        maps: ["builtin:en-mr"]   # JSON files {"words": {...}, "letters": {...}}
        words: {}             # extra word -> spoken form (also: `translit` in a lesson file)
        letters: {}           # letter-name overrides
        spoken_normalize: true    # rewrite formal Marathi -> natural spoken Marathi for TTS
        spoken_maps: ["builtin:mr-spoken"]  # JSON files {"phrases": {...}, "words": {...}}
        spoken_words: {}      # extra Marathi spoken-form overrides (also: `spoken_mr` in a lesson file)

Order of lookup for an English word: lesson `translit` > style `words` > map files > single letters
(letter names) > left alone (and reported, so validation can fail instead of the voice mangling it).
Order of lookup for Marathi spoken forms: lesson `spoken_mr` > style `spoken_words` > `spoken_maps`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from vlp.config import ASSETS_DIR, ConfigError

LATIN = re.compile(r"[A-Za-z][A-Za-z']*")
_DEVANAGARI_BEFORE = r"(?<![\u0900-\u097F])"
_DEVANAGARI_AFTER = r"(?![\u0900-\u097F])"
_ARROW_RE = re.compile(r"\s*(?:→|->)\s*")
_EMDASH_RE = re.compile(r"\s*—\s*")
_OPTION_ABBR_RE = re.compile(r"पर्याय\s*क्र\.?\s*")
_QUESTION_ABBR_RE = re.compile(r"(?<![\u0900-\u097F])प्र\.?\s*(?=[0-9०-९])")
_MATH_TIMES_RE = re.compile(r"(?<=[0-9०-९])\s*[×✕]\s*(?=[0-9०-९])")
_WORD_PAIR_TIMES_RE = re.compile(r"(?<=[\u0900-\u097F])\s*[×✕⇄↔]\s*(?=[\u0900-\u097F])")
_MATH_SUBJECTS = frozenset({"mathematics", "maths", "math", "arithmetic", "गणित"})


def normalize_marathi_spoken_context(text: str, *, subject: str = "") -> str:
    """Context-aware Marathi spoken normalization without altering displayed slide text.

    - Ordinals: 'इयत्ता ४ थी' -> 'इयत्ता चौथी'
    - Option / question labels: 'पर्याय क्र. ३' -> 'पर्याय क्रमांक तीन', 'प्र. ८' -> 'प्रश्न आठ'
    - '×' separator: 'गुणिले' in Mathematics or between digits; 'विरुद्ध' between Devanagari words.
    """
    if not text:
        return text
    from vlp.audio.marathi_numbers import spell_ordinals

    out = spell_ordinals(text)
    out = _OPTION_ABBR_RE.sub("पर्याय क्रमांक ", out)
    out = _QUESTION_ABBR_RE.sub("प्रश्न ", out)
    subj = subject.strip().lower().replace("-", "_").replace(" ", "_")
    if subj in _MATH_SUBJECTS:
        out = re.sub(r"\s*[×✕]\s*", " गुणिले ", out)
    else:
        out = _MATH_TIMES_RE.sub(" गुणिले ", out)
        out = _WORD_PAIR_TIMES_RE.sub(" विरुद्ध ", out)
    return out
_MULTI_SPACE_RE = re.compile(r"\s+")
_SPACE_BEFORE_COMMA_RE = re.compile(r"\s+,")
_DUP_COMMA_RE = re.compile(r",\s*,+")
_CACHE: dict[str, dict[str, Any]] = {}

# Common Cyrillic / Armenian homoglyphs that LLMs occasionally leak inside Devanagari words.
_HOMOGLYPH_TO_DEVANAGARI: dict[str, str] = {
    "\u0430": "ा",  # Cyrillic а -> Devanagari vowel sign aa
    "\u0434": "द",  # Cyrillic д -> द
    "\u0435": "े",  # Cyrillic е -> े
    "\u043e": "ो",  # Cyrillic о -> ो
    "\u0576": "न",  # Armenian ն -> न
}
_DEVA_ADJACENT_RE = re.compile(
    r"(?<=[\u0900-\u097F])([\u0430\u0434\u0435\u043e\u0576])"
    r"|([\u0430\u0434\u0435\u043e\u0576])(?=[\u0900-\u097F])"
)


def sanitize_devanagari_homoglyphs(text: str) -> str:
    """Replace stray Cyrillic/Armenian homoglyphs only when adjacent to Devanagari characters."""
    if not text or not any(ch in _HOMOGLYPH_TO_DEVANAGARI for ch in text):
        return text
    prev = text
    while True:
        updated = _DEVA_ADJACENT_RE.sub(
            lambda m: _HOMOGLYPH_TO_DEVANAGARI.get(m.group(1) or m.group(2) or "", m.group(0)),
            prev,
        )
        if updated == prev:
            return updated
        prev = updated


_LATIN_DIGRAPHS: tuple[tuple[str, str], ...] = (
    ("tion", "शन"), ("sion", "झन"), ("tch", "च"), ("sh", "श"), ("ch", "च"),
    ("th", "थ"), ("ph", "फ"), ("kh", "ख"), ("gh", "घ"), ("dh", "ध"),
    ("bh", "भ"), ("ng", "ंग"), ("ck", "क"), ("qu", "क्व"), ("oo", "ू"),
    ("ee", "ी"), ("ai", "ै"), ("ou", "ाउ"), ("au", "ॉ"), ("ow", "ो"),
)
_LATIN_CHARS: dict[str, str] = {
    "a": "ा", "b": "ब", "c": "क", "d": "ड", "e": "े", "f": "फ", "g": "ग",
    "h": "ह", "i": "ि", "j": "ज", "k": "क", "l": "ल", "m": "म", "n": "न",
    "o": "ो", "p": "प", "q": "क", "r": "र", "s": "स", "t": "ट", "u": "ु",
    "v": "व्ह", "w": "व", "x": "क्स", "y": "य", "z": "झ",
}
_LATIN_INITIAL_VOWELS: dict[str, str] = {
    "a": "अ", "e": "ए", "i": "इ", "o": "ओ", "u": "उ",
}


def fallback_latin_to_devanagari(word: str) -> str:
    """Best-effort deterministic Latin->Devanagari fallback for unmapped loanwords."""
    low = re.sub(r"[^a-z]", "", (word or "").lower())
    if not low:
        return word
    out: list[str] = []
    i = 0
    while i < len(low):
        matched = False
        for src, dst in _LATIN_DIGRAPHS:
            if low.startswith(src, i):
                out.append(dst)
                i += len(src)
                matched = True
                break
        if matched:
            continue
        ch = low[i]
        if i == 0 and ch in _LATIN_INITIAL_VOWELS:
            out.append(_LATIN_INITIAL_VOWELS[ch])
        else:
            out.append(_LATIN_CHARS.get(ch, ""))
        i += 1
    return "".join(out) or word


def _load_map(ref: str, root: Path | None = None) -> dict[str, Any]:
    if ref in _CACHE:
        return _CACHE[ref]
    if ref.startswith("builtin:"):
        path = ASSETS_DIR / "translit" / f"{ref[8:]}.json"
    else:
        path = Path(ref).expanduser()
        if not path.is_absolute() and root is not None:
            path = root / path
    if not path.is_file():
        raise ConfigError(f"transliteration map not found: {ref} (looked at {path})")
    data = json.loads(path.read_text(encoding="utf-8"))
    _CACHE[ref] = data
    return data


class Transliterator:
    def __init__(self, cfg: dict[str, Any], lesson_words: dict[str, str] | None = None, root: Path | None = None):
        self.cfg = cfg
        self.mode = cfg.get("mode", "devanagari")
        self.sources = list(cfg.get("from", ["en"]))
        self.words: dict[str, str] = {}
        self.letters: dict[str, str] = {}
        for ref in cfg.get("maps", ["builtin:en-mr"]):
            data = _load_map(ref, root)
            self.words.update({k.lower(): v for k, v in data.get("words", {}).items()})
            self.letters.update({k.lower(): v for k, v in data.get("letters", {}).items()})
        self.words.update({k.lower(): v for k, v in (cfg.get("words") or {}).items()})
        self.words.update({k.lower(): v for k, v in (lesson_words or {}).items()})
        self.letters.update({k.lower(): v for k, v in (cfg.get("letters") or {}).items()})

    def to_spoken(self, text: str) -> str:
        text = text.replace("’", "'")

        def rep(m: re.Match[str]) -> str:
            word = m.group(0)
            low = word.lower()
            if low in self.words:
                return self.words[low]
            if len(word) == 1 and low in self.letters:
                return self.letters[low]
            return word

        return LATIN.sub(rep, text)

    def leftover(self, text: str) -> list[str]:
        return LATIN.findall(self.to_spoken(text))


class MarathiSpokenNormalizer:
    """Normalize formal/written Marathi spellings into natural spoken Marathi for TTS.

    Uses Devanagari-safe boundaries (?<![\u0900-\u097F]) / (?![\u0900-\u097F]) instead of \\b so
    combining matras and anusvara never break word boundaries and inflected words like केलेल्या or
    झालेले are never partially corrupted.
    """

    def __init__(
        self,
        cfg: dict[str, Any],
        lesson_spoken: dict[str, str] | None = None,
        root: Path | None = None,
    ):
        self.cfg = cfg
        self.enabled = bool(cfg.get("spoken_normalize", True))
        self.replacements: dict[str, str] = {}
        if self.enabled:
            for ref in cfg.get("spoken_maps", ["builtin:mr-spoken"]):
                data = _load_map(ref, root)
                for key, val in (data.get("words") or {}).items():
                    if key:
                        self.replacements[str(key)] = str(val)
                for key, val in (data.get("phrases") or {}).items():
                    if key:
                        self.replacements[str(key)] = str(val)
            for key, val in (cfg.get("spoken_words") or {}).items():
                if key:
                    self.replacements[str(key)] = str(val)
            for key, val in (cfg.get("spoken_phrases") or {}).items():
                if key:
                    self.replacements[str(key)] = str(val)
            for key, val in (lesson_spoken or {}).items():
                if key:
                    self.replacements[str(key)] = str(val)

        if self.enabled and self.replacements:
            ordered = sorted(self.replacements.keys(), key=len, reverse=True)
            alternation = "|".join(re.escape(k) for k in ordered)
            self._pattern: re.Pattern[str] | None = re.compile(
                f"{_DEVANAGARI_BEFORE}(?:{alternation}){_DEVANAGARI_AFTER}"
            )
        else:
            self._pattern = None

    def normalize(self, text: str, *, subject: str = "") -> str:
        if not self.enabled or not text:
            return text
        out = normalize_marathi_spoken_context(text, subject=subject)
        out = _ARROW_RE.sub(" म्हणजे ", out)
        out = _EMDASH_RE.sub(", ", out)
        if self._pattern is not None:
            out = self._pattern.sub(lambda m: self.replacements[m.group(0)], out)
        out = _SPACE_BEFORE_COMMA_RE.sub(",", out)
        out = _DUP_COMMA_RE.sub(",", out)
        out = _MULTI_SPACE_RE.sub(" ", out).strip()
        return out


def resolve(
    lang: str,
    text: str,
    style: dict[str, Any],
    lesson_words: dict[str, str] | None = None,
    root: Path | None = None,
    base_lang: str | None = None,
    lesson_spoken: dict[str, str] | None = None,
) -> tuple[str, str]:
    """(voice language, spoken text) for a phrase tagged with `lang` in a lesson whose language is `base_lang`.

    `from` languages are only redirected inside a lesson written in the target language, so an
    English lesson keeps its English voice."""
    for target, cfg in (style.get("translit") or {}).items():
        if cfg.get("mode", "devanagari") != "devanagari":
            continue
        if lang == target or (lang in cfg.get("from", ["en"]) and base_lang in (None, target)):
            spoken = Transliterator(cfg, lesson_words, root).to_spoken(text)
            if target == "mr" or cfg.get("spoken_maps") or cfg.get("spoken_words") or lesson_spoken:
                spoken = MarathiSpokenNormalizer(cfg, lesson_spoken, root).normalize(spoken)
            return target, spoken
    if lang == "mr":
        mr_cfg = (style.get("translit") or {}).get("mr") or {}
        if mr_cfg.get("spoken_normalize", True) and (mr_cfg or lesson_spoken):
            return lang, MarathiSpokenNormalizer(mr_cfg, lesson_spoken, root).normalize(text)
    return lang, text


def leftover_latin(
    lang: str,
    text: str,
    style: dict[str, Any],
    lesson_words: dict[str, str] | None = None,
    root: Path | None = None,
    base_lang: str | None = None,
    lesson_spoken: dict[str, str] | None = None,
) -> list[str]:
    """Latin words that would still be spoken as-is by a transliterating voice (empty = fine)."""
    target, spoken = resolve(lang, text, style, lesson_words, root, base_lang, lesson_spoken)
    if target not in (style.get("translit") or {}) or (style["translit"][target].get("mode") != "devanagari"):
        return []
    return LATIN.findall(spoken)


def apply_voice_cfg(style: dict[str, Any], lesson_data: dict[str, Any]) -> dict[str, Any]:
    """Merge a lesson's optional `voice_cfg` into the style.

    voice_cfg: {"voice": "mr-IN-AarohiNeural", "rate": 21, "pitch": -30, "lift": 26, "pause_scale": 1.0}
    (rate in %, pitch in Hz, applied to the lesson language's voice)."""
    import copy

    vc = lesson_data.get("voice_cfg")
    if not vc:
        return style
    out = copy.deepcopy(style)
    lang = str(lesson_data.get("language", "en"))
    voice = out["voices"].setdefault(lang, {})
    if "voice" in vc:
        voice["voice"] = vc["voice"]
    if "rate" in vc:
        voice["rate"] = f"{int(vc['rate']):+d}%"
    if "pitch" in vc:
        voice["pitch"] = f"{int(vc['pitch']):+d}Hz"
    if "lift" in vc:
        voice.setdefault("styles", {}).setdefault("q", {})["lift"] = int(vc["lift"])
    if "pause_scale" in vc:
        out["pauses"]["scale"] = float(vc["pause_scale"])
    return out
