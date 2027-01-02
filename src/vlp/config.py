"""Project layout and YAML configuration (channel, style, llm, series).

Everything specific to a channel, subject, language or style lives in these files, never in code.
"""

from __future__ import annotations

import copy
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from platformdirs import user_config_dir

PACKAGE_DIR = Path(__file__).resolve().parent
ASSETS_DIR = PACKAGE_DIR / "assets"
VALID_PRIVACY = ("private", "unlisted", "public")


class ConfigError(ValueError):
    """A configuration file is missing or invalid. The message says how to fix it."""


# chai_hybrid = ChaiCode Dark (concept/title/summary slides) + ChaiCode Warm Light (worked examples, quizzes).
# Also selectable: chai_dark, chai_light, masterji, amber_glow, editorial_cream, workbook, classroom, neon_blue, chalkboard,
# glass_purple and the legacy whiteboard / cards (`vlp themes` lists them; `vlp themes --preview x.png` shows them).
DEFAULT_THEME = "chai_hybrid"

DEFAULT_STYLE: dict[str, Any] = {
    "theme": DEFAULT_THEME,
    "video": {
        "width": 1920,
        "height": 1080,
        "fps": 30,
        "crf": 20,
        "preset": "veryfast",
        "workers": "auto",
        "audio_bitrate": "160k",
    },
    "text": {"backend": "auto", "min_size": 26, "safe_margin": 40},
    "fonts": {
        # Paths are relative to the package assets/fonts folder unless absolute.
        "whiteboard": {"regular": "Mukta-Regular.ttf", "bold": "Mukta-Bold.ttf"},
        "cards": {"regular": "NotoSansDevanagari-Regular.ttf", "bold": "NotoSansDevanagari-Bold.ttf"},
        "chai_hybrid": {"regular": "Mukta-Regular.ttf", "bold": "Mukta-Bold.ttf"},
        "chai_dark": {"regular": "Mukta-Regular.ttf", "bold": "Mukta-Bold.ttf"},
        "chai_light": {"regular": "Mukta-Regular.ttf", "bold": "Mukta-Bold.ttf"},
        "masterji": {"regular": "Mukta-Regular.ttf", "bold": "Mukta-Bold.ttf"},
        "amber_glow": {"regular": "Mukta-Regular.ttf", "bold": "Mukta-Bold.ttf"},
        "editorial_cream": {"regular": "Mukta-Regular.ttf", "bold": "Mukta-Bold.ttf"},
        "workbook": {"regular": "Mukta-Regular.ttf", "bold": "Mukta-Bold.ttf"},
        "classroom": {"regular": "Mukta-Regular.ttf", "bold": "Mukta-Bold.ttf"},
        "neon_blue": {"regular": "Mukta-Regular.ttf", "bold": "Mukta-Bold.ttf"},
        "chalkboard": {"regular": "Mukta-Regular.ttf", "bold": "Mukta-Bold.ttf"},
        "glass_purple": {"regular": "Mukta-Regular.ttf", "bold": "Mukta-Bold.ttf"},
        "fallbacks": ["NotoSansDevanagari-Regular.ttf", "NotoSansSymbols-Regular.ttf"],
    },
    "voices": {
        # Voice v2: one conversational Marathi voice (Aarohi, +10% / 0 Hz). Style offsets are added to
        # rate (%) and pitch (Hz); `lift` raises the pitch of the last two words of a question.
        "mr": {"provider": "edge", "voice": "mr-IN-AarohiNeural", "rate": "+10%", "pitch": "+0Hz", "volume": "+0%",
               "styles": {"n": {"rate": 0, "pitch": 0}, "hook": {"rate": 4, "pitch": 10},
                          "q": {"rate": 0, "pitch": 6, "lift": 0}, "ans": {"rate": -6, "pitch": 14},
                          "ex": {"rate": -12, "pitch": 0}}},
        # Keep language-specific text processing while sharing the series narrator.
        "en": {"provider": "edge", "voice": "mr-IN-AarohiNeural", "rate": "+10%", "pitch": "+0Hz", "volume": "+0%"},
        "hi": {"provider": "edge", "voice": "mr-IN-AarohiNeural", "rate": "+10%", "pitch": "+0Hz", "volume": "+0%"},
    },
    # English (and single letters) spoken in Devanagari by the Marathi voice. mode: voice keeps the
    # old behaviour (`en:` phrases are read by voices.en). Configure another language the same way.
    "translit": {
        "mr": {
            "mode": "devanagari", "from": ["en"], "maps": ["builtin:en-mr"],
            "words": {}, "letters": {},
            "spoken_normalize": True, "spoken_maps": ["builtin:mr-spoken"], "spoken_words": {},
        },
    },
    "speech_rules": {"mr": {"forbid_digits": True}},
    # Per-segment pause model: after each spoken segment a pause is owed. Explicit (`|0.8`, pause_after)
    # wins, then by_style, then sentence_end / phrase by the last character. `scale` multiplies all of them.
    "pauses": {
        "lead": 0.4, "tail": 1.5, "slide_gap": 0.35, "slide_end_max": 0.3, "slide_end_pad": 0.1,
        "phrase": 0.22, "sentence_end": 0.5, "lang_switch": 0.18, "before_pause": 0.25, "timer_pad": 0.25,
        "by_style": {"q": 0.85, "ans": 0.45, "hook": 0.4}, "scale": 1.0,
    },
    "music": {"enabled": True, "under_speech_db": -28.0, "in_gaps_db": -22.0, "seed": 4},
    "loudness": {"integrated": -14.0, "true_peak": -1.5, "lra": 11.0},
    "qa": {
        "figure_good_px": 36, "figure_acceptable_px": 28, "figure_warning_px": 22, "figure_line_pitch_to_em": 1.5,
        "duration_min": 180, "duration_max": 240, "loudness_tolerance": 1.0, "true_peak_max": -1.0,
        "music_under_min_db": -30.0, "music_under_max_db": -25.0, "min_chapters": 3,
    },
}

DEFAULT_LLM: dict[str, Any] = {"provider": "manual", "max_attempts": 3, "timeout_s": 120}


def deep_merge(base: dict[str, Any], override: dict[str, Any] | None) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


_YAML_CACHE: dict[tuple[str, int, int], dict[str, Any]] = {}
_YAML_LOADER: Any = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def parse_yaml(source: str | bytes) -> Any:
    """Parse a fresh configuration snapshot using the available safe loader."""
    return yaml.load(source, Loader=_YAML_LOADER)


def load_yaml(path: Path) -> dict[str, Any]:
    p = Path(path)
    try:
        st = p.stat()
        key: tuple[str, int, int] | None = (str(p.resolve()), st.st_mtime_ns, st.st_size)
    except OSError:
        key = None
    if key is not None:
        cached = _YAML_CACHE.get(key)
        if cached is not None:
            return copy.deepcopy(cached)
    try:
        data = parse_yaml(p.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"{path}: invalid YAML ({exc})") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"{path}: expected a mapping at the top level")
    if key is not None:
        if len(_YAML_CACHE) >= 256:
            _YAML_CACHE.clear()
        _YAML_CACHE[key] = copy.deepcopy(data)
    return data


def user_dir() -> Path:
    """Per-user folder for OAuth client files and tokens. Never inside the repo."""
    override = os.environ.get("VLP_USER_DIR")
    return Path(override) if override else Path(user_config_dir("vlp", appauthor=False))


@dataclass
class Project:
    root: Path
    _cache: dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def find(cls, start: Path | None = None) -> Project:
        env = os.environ.get("VLP_ROOT")
        if env:
            return cls(Path(env).resolve())
        here = (start or Path.cwd()).resolve()
        for candidate in (here, *here.parents):
            if (candidate / "config").is_dir() and (candidate / "content").is_dir():
                return cls(candidate)
        return cls(here)

    # ---- folders
    @property
    def config_dir(self) -> Path:
        return self.root / "config"

    @property
    def output_dir(self) -> Path:
        return self.root / "output"

    def _config_file(self, name: str, *, required: bool) -> Path | None:
        real = self.config_dir / f"{name}.yaml"
        if real.is_file():
            return real
        example = self.config_dir / f"{name}.example.yaml"
        if not required and example.is_file():
            return example
        if required:
            raise ConfigError(
                f"Missing {real}. Copy {example.name} to {real.name} and fill it in "
                f"(e.g. `copy config\\{example.name} config\\{real.name}` on Windows)."
            )
        return None

    # ---- configs
    def style(self) -> dict[str, Any]:
        if "style" not in self._cache:
            path = self._config_file("style", required=False)
            self._cache["style"] = deep_merge(DEFAULT_STYLE, load_yaml(path) if path else {})
        return self._cache["style"]

    def llm(self) -> dict[str, Any]:
        if "llm" not in self._cache:
            path = self._config_file("llm", required=False)
            self._cache["llm"] = deep_merge(DEFAULT_LLM, load_yaml(path) if path else {})
        return self._cache["llm"]

    def channel(self) -> dict[str, Any]:
        """Channel config is required for upload. It has no silent defaults for legal declarations."""
        if "channel" not in self._cache:
            path = self._config_file("channel", required=True)
            assert path is not None
            self._cache["channel"] = validate_channel(load_yaml(path), path)
        return self._cache["channel"]

    def series_path(self, name_or_path: str) -> Path:
        candidate = Path(name_or_path)
        if not candidate.is_absolute():
            candidate = self.root / candidate
        if candidate.suffix in (".yaml", ".yml") and candidate.is_file():
            return candidate
        named = self.root / "content" / "series" / f"{name_or_path}.yaml"
        if named.is_file():
            return named
        raise ConfigError(f"Series '{name_or_path}' not found (looked for {candidate} and {named}).")

    def series(self, name_or_path: str) -> Series:
        path = self.series_path(name_or_path)
        return Series.load(self, path)


def validate_channel(data: dict[str, Any], path: Path) -> dict[str, Any]:
    yt = data.get("youtube") or {}
    errors = []
    if "made_for_kids" not in yt or not isinstance(yt.get("made_for_kids"), bool):
        errors.append(
            "youtube.made_for_kids must be set to true or false. There is no default: it is a legal "
            "declaration (COPPA) and you must choose it for your channel."
        )
    privacy = yt.get("default_privacy", "unlisted")
    if privacy not in VALID_PRIVACY:
        errors.append(f"youtube.default_privacy must be one of {VALID_PRIVACY}")
    if privacy == "public" and not yt.get("allow_public", False):
        errors.append("default_privacy is public but allow_public is not true. Public needs an explicit opt-in.")
    if not yt.get("category_id"):
        errors.append("youtube.category_id is required (27 = Education).")
    if not yt.get("default_language"):
        errors.append("youtube.default_language is required (e.g. mr, en, hi).")
    if "contains_synthetic_media" in yt and not isinstance(yt["contains_synthetic_media"], bool):
        errors.append("youtube.contains_synthetic_media must be true or false when set.")
    if errors:
        raise ConfigError(f"{path}:\n- " + "\n- ".join(errors))
    yt.setdefault("default_privacy", "unlisted")
    yt.setdefault("default_audio_language", yt["default_language"])
    yt.setdefault("allow_public", False)
    data["youtube"] = yt
    data.setdefault("quota", {})
    return data


@dataclass
class Series:
    project: Project
    path: Path
    data: dict[str, Any]

    @classmethod
    def load(cls, project: Project, path: Path) -> Series:
        data = load_yaml(path)
        for key in ("name", "episodes"):
            if key not in data:
                raise ConfigError(f"{path}: '{key}' is required")
        ids = [ep.get("id") for ep in data["episodes"]]
        if any(not i for i in ids) or len(set(ids)) != len(ids):
            raise ConfigError(f"{path}: every episode needs a unique 'id'")
        return cls(project, path, data)

    @property
    def name(self) -> str:
        return str(self.data["name"])

    @property
    def language(self) -> str:
        return str(self.data.get("language", "en"))

    @property
    def out_dir(self) -> Path:
        return self.project.output_dir / self.name

    @property
    def sources_root(self) -> Path:
        root = Path(self.data.get("sources_root", "sources"))
        return root if root.is_absolute() else self.project.root / root

    @property
    def sources_ref(self) -> str:
        s = self.data.get("sources", {})
        return "/".join(str(s[k]) for k in ("exam", "class", "paper", "subject") if s.get(k))

    @property
    def subject_dir(self) -> Path:
        return self.sources_root / self.sources_ref

    def style(self) -> dict[str, Any]:
        return deep_merge(self.project.style(), self.data.get("style"))

    @property
    def voice_preset(self) -> str:
        if self.data.get("voice_preset"):
            return str(self.data["voice_preset"])
        voice = self.style().get("voices", {}).get(self.language, {})
        if voice.get("provider") == "gemini":
            return f"{self.language}-gemini-{voice['voice'].lower()}"
        return ""

    def episode(self, episode_id: str) -> dict[str, Any]:
        for ep in self.data["episodes"]:
            if ep["id"] == episode_id:
                return ep
        raise ConfigError(f"Episode '{episode_id}' is not in series {self.name}. Known: "
                          + ", ".join(e["id"] for e in self.data["episodes"]))

    def lesson_path(self, episode_id: str) -> Path:
        return self.lesson_path_for(self.episode(episode_id))

    def lesson_path_for(self, ep: Mapping[str, Any]) -> Path:
        """Resolve an entry already read from this series without a second episode search."""
        rel = Path(ep.get("lesson", f"content/lessons/{self.name}/{ep['id']}.json"))
        return rel if rel.is_absolute() else self.project.root / rel

    def episode_dir(self, episode_id: str) -> Path:
        return self.out_dir / episode_id


def font_path(name: str) -> Path:
    path = Path(name)
    return path if path.is_absolute() else ASSETS_DIR / "fonts" / name
