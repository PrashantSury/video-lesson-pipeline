"""What is actually spoken: transliteration of foreign-script words into the voice's script.

Voice v2 reads English words with the single Marathi voice by writing them in Devanagari
("book" -> "बुक"). The slides keep the English text; only the *spoken* text changes. This is
configured per language under `translit:` in the style (see config/style.example.yaml):

    translit:
      mr:
        mode: devanagari      # devanagari = one voice reads everything; voice = `en:` switches to the en voice
        from: [en]            # languages whose `en:` phrases this voice reads (mode devanagari)
        maps: ["builtin:en-mr"]   # JSON files {"words": {...}, "letters": {...}}
        words: {}             # extra word -> spoken form (also: `translit` in a lesson file)
        letters: {}           # letter-name overrides

Order of lookup for a word: lesson `translit` > style `words` > map files > single letters (letter
names) > left alone (and reported, so validation can fail instead of the voice mangling it).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from vlp.config import ASSETS_DIR, ConfigError

LATIN = re.compile(r"[A-Za-z][A-Za-z']*")
_CACHE: dict[str, dict[str, Any]] = {}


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


def resolve(lang: str, text: str, style: dict[str, Any], lesson_words: dict[str, str] | None = None,
            root: Path | None = None, base_lang: str | None = None) -> tuple[str, str]:
    """(voice language, spoken text) for a phrase tagged with `lang` in a lesson whose language is `base_lang`.

    `from` languages are only redirected inside a lesson written in the target language, so an
    English lesson keeps its English voice."""
    for target, cfg in (style.get("translit") or {}).items():
        if cfg.get("mode", "devanagari") != "devanagari":
            continue
        if lang == target or (lang in cfg.get("from", ["en"]) and base_lang in (None, target)):
            return target, Transliterator(cfg, lesson_words, root).to_spoken(text)
    return lang, text


def leftover_latin(lang: str, text: str, style: dict[str, Any], lesson_words: dict[str, str] | None = None,
                   root: Path | None = None, base_lang: str | None = None) -> list[str]:
    """Latin words that would still be spoken as-is by a transliterating voice (empty = fine)."""
    target, spoken = resolve(lang, text, style, lesson_words, root, base_lang)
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
