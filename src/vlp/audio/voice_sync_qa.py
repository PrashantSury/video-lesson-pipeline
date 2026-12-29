"""Sprint 16 Package D3: voiced G1b, pronunciation / caption-cue sync QA and comparative pilot contract.

VLP 2.0 Sprint 16 (Phase D) requires *actual voiced* G1b evidence and forbids any false audio pass
(see docs/vlp-2.0/19-execution-plan.md Sprint 16 / D3 and docs/vlp-2.0/phase-a/02-teacher-quality-rubric.md).
This module is deterministic and local-only: pure Python stdlib (wave, struct, math ...) plus the
existing vlp.educational_qa number parsing. It never installs dependencies and never calls paid cloud APIs.

Status policy (core invariant: no false audio pass):
- BLOCKED: the audio path is absent / missing, or required sync evidence (caption cues, spoken transcript)
  is missing. Missing evidence is never a pass.
- FAIL: zero-byte / corrupt / unreadable / unsupported WAV, silent audio, spoken-vs-displayed numeric or label
  mismatch (regression: ref2.mp4 01:35, spoken ४४९१ vs displayed ५४९१), caption drift, excessive dead air /
  padding, or broken practice pause / reveal alignment.
- PASS: only real, non-silent audio whose pronunciation, caption sync and semantic cue alignment were all
  actually checked and passed. A machine PASS never replaces the required teacher listening review.

This module is read-only QA: it never renders, approves, or uploads anything.
"""

from __future__ import annotations

import hashlib
import importlib.util
import itertools
import json
import math
import re
import shutil
import struct
import unicodedata
import wave
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from vlp.qa.educational_qa import find_spoken_numbers, normalize_number

Status = Literal["PASS", "FAIL", "BLOCKED"]
PASS: Status = "PASS"
FAIL: Status = "FAIL"
BLOCKED: Status = "BLOCKED"

DEFAULT_SILENCE_THRESHOLD_DB = -45.0
DEFAULT_FRAME_MS = 20
SILENT_PEAK_DB = -55.0
SILENT_RATIO = 0.95
SILENCE_FLOOR_DB = -120.0
DEFAULT_MAX_DRIFT_MS = 300
DEFAULT_MAX_DEAD_AIR_MS = 2500
DEFAULT_MIN_PRACTICE_PAUSE_MS = 3000
DEFAULT_MIN_WPM = 60.0
DEFAULT_MAX_WPM = 220.0

CONTRACT_KEYS: tuple[str, ...] = ("status", "checks", "defects", "provenance_digest")

_STATUS_RANK: dict[str, int] = {PASS: 0, BLOCKED: 1, FAIL: 2}


class AudioAnalysisError(ValueError):
    """Raised when a WAV file cannot be analysed. The ``code`` attribute classifies the failure.

    ``missing`` / ``no_path`` are blocked conditions (evidence absent); every other code (``zero_byte``,
    ``corrupt``, ``zero_frames``, ``invalid_format``, ``unsupported_format``, ``unreadable``) is a failed one.
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class VoiceSyncInputError(ValueError):
    """Raised for malformed QA inputs (bad cue dictionaries, unknown subject, ...)."""


def _as_status(value: object) -> Status:
    text = str(value)
    if text == PASS:
        return PASS
    if text == BLOCKED:
        return BLOCKED
    return FAIL


def _worst(statuses: Iterable[str]) -> Status:
    worst: str = PASS
    rank = 0
    for status in statuses:
        value = _STATUS_RANK.get(status, 2)
        if value > rank:
            rank = value
            worst = status if status in _STATUS_RANK else FAIL
    return _as_status(worst)


def _canonical_digest(payload: Any) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 16), b""):
            digest.update(block)
    return digest.hexdigest()


# ---------------------------------------------------------------------------------------------
# 1. Audio metrics (stdlib wave + struct + math)
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class AudioTrackMetrics:
    """Measured properties of a real PCM WAV track."""

    duration_ms: int
    rms_db: float
    peak_db: float
    silence_ratio: float
    is_silent: bool
    speech_rate_wpm: float | None
    sample_rate_hz: int
    channels: int
    source_path: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "duration_ms": self.duration_ms,
            "rms_db": self.rms_db,
            "peak_db": self.peak_db,
            "silence_ratio": self.silence_ratio,
            "is_silent": self.is_silent,
            "speech_rate_wpm": self.speech_rate_wpm,
            "sample_rate_hz": self.sample_rate_hz,
            "channels": self.channels,
            "source_path": self.source_path,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> AudioTrackMetrics:
        wpm = data.get("speech_rate_wpm")
        return cls(
            duration_ms=int(data["duration_ms"]),
            rms_db=float(data["rms_db"]),
            peak_db=float(data["peak_db"]),
            silence_ratio=float(data["silence_ratio"]),
            is_silent=bool(data["is_silent"]),
            speech_rate_wpm=None if wpm is None else float(wpm),
            sample_rate_hz=int(data["sample_rate_hz"]),
            channels=int(data["channels"]),
            source_path=str(data["source_path"]),
        )


@dataclass(frozen=True)
class _AudioDetail:
    metrics: AudioTrackMetrics
    frame_silent: tuple[bool, ...]
    frame_ms: int
    sha256: str

    @property
    def leading_silence_ms(self) -> int:
        count = 0
        for silent in self.frame_silent:
            if not silent:
                break
            count += 1
        return count * self.frame_ms

    @property
    def trailing_silence_ms(self) -> int:
        count = 0
        for silent in reversed(self.frame_silent):
            if not silent:
                break
            count += 1
        return count * self.frame_ms

    def longest_internal_silence_ms(self, exempt: Sequence[tuple[int, int]] = ()) -> int:
        """Longest silent run between the first and last speech, ignoring frames inside exempt windows
        (e.g. an intentional practice pause)."""
        flags = list(self.frame_silent)
        for a, b in exempt:
            for i in range(max(0, a // self.frame_ms), min(len(flags), -(-b // self.frame_ms))):
                flags[i] = False
        start = 0
        while start < len(flags) and flags[start]:
            start += 1
        end = len(flags)
        while end > start and flags[end - 1]:
            end -= 1
        longest = run = 0
        for silent in flags[start:end]:
            run = run + 1 if silent else 0
            longest = max(longest, run)
        return longest * self.frame_ms


def _decode_pcm(raw: bytes, sample_width: int) -> list[int]:
    """Decode interleaved PCM samples to signed integers (8-bit unsigned, 16/24/32-bit signed)."""
    count = len(raw) // sample_width
    if sample_width == 1:
        return [value - 128 for value in raw[:count]]
    if sample_width == 2:
        return list(struct.unpack(f"<{count}h", raw[: count * 2]))
    if sample_width == 4:
        return list(struct.unpack(f"<{count}i", raw[: count * 4]))
    if sample_width == 3:
        out: list[int] = []
        for i in range(count):
            value = raw[3 * i] | (raw[3 * i + 1] << 8) | (raw[3 * i + 2] << 16)
            if value & 0x800000:
                value -= 0x1000000
            out.append(value)
        return out
    raise AudioAnalysisError("unsupported_format", f"Unsupported PCM sample width {sample_width * 8} bits.")


def _db(amplitude: float, full_scale: float) -> float:
    if amplitude <= 0:
        return SILENCE_FLOOR_DB
    return max(SILENCE_FLOOR_DB, round(20.0 * math.log10(amplitude / full_scale), 2))


def _analyze(
    wav_path: Path | str | None,
    *,
    word_count: int | None,
    silence_threshold_db: float,
    frame_ms: int,
) -> _AudioDetail:
    if wav_path is None or str(wav_path).strip() == "":
        raise AudioAnalysisError("no_path", "No audio path was supplied.")
    path = Path(wav_path)
    if not path.exists() or not path.is_file():
        raise AudioAnalysisError("missing", f"Audio file does not exist: {path}")
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise AudioAnalysisError("unreadable", f"Audio file cannot be read: {path} ({exc})") from exc
    if size == 0:
        raise AudioAnalysisError("zero_byte", f"Audio file is zero bytes: {path}")
    if frame_ms <= 0:
        raise VoiceSyncInputError("frame_ms must be positive.")
    try:
        with wave.open(str(path), "rb") as handle:
            channels = handle.getnchannels()
            sample_width = handle.getsampwidth()
            rate = handle.getframerate()
            frame_count = handle.getnframes()
            compression = handle.getcomptype()
            raw = handle.readframes(frame_count)
    except (wave.Error, EOFError, OSError, struct.error) as exc:
        raise AudioAnalysisError("corrupt", f"Audio file is not a readable WAV: {path} ({exc})") from exc
    if compression != "NONE":
        raise AudioAnalysisError("unsupported_format", f"Compressed WAV ({compression}) is not supported: {path}")
    if channels <= 0 or rate <= 0:
        raise AudioAnalysisError("invalid_format", f"Invalid WAV header (channels={channels}, rate={rate}): {path}")
    if sample_width not in (1, 2, 3, 4):
        raise AudioAnalysisError("unsupported_format", f"Unsupported PCM sample width {sample_width * 8} bits: {path}")
    if frame_count <= 0:
        raise AudioAnalysisError("zero_frames", f"WAV contains zero audio frames: {path}")
    samples = _decode_pcm(raw, sample_width)
    usable = len(samples) // channels
    if usable <= 0:
        raise AudioAnalysisError("zero_frames", f"WAV contains no decodable samples: {path}")
    samples = samples[: usable * channels]
    full_scale = float(1 << (8 * sample_width - 1))

    total_sq = 0.0
    peak = 0
    for value in samples:
        total_sq += float(value) * float(value)
        peak = max(peak, abs(value))
    rms_db = _db(math.sqrt(total_sq / len(samples)), full_scale)
    peak_db = _db(float(peak), full_scale)

    window = max(1, round(rate * frame_ms / 1000)) * channels
    frame_silent: list[bool] = []
    for start in range(0, len(samples), window):
        chunk = samples[start : start + window]
        chunk_db = _db(math.sqrt(sum(float(v) * float(v) for v in chunk) / len(chunk)), full_scale)
        frame_silent.append(chunk_db <= silence_threshold_db)
    silence_ratio = round(sum(frame_silent) / len(frame_silent), 4) if frame_silent else 1.0
    is_silent = rms_db <= silence_threshold_db or silence_ratio >= SILENT_RATIO or peak_db <= SILENT_PEAK_DB
    duration_ms = round(usable * 1000 / rate)
    wpm: float | None = None
    if word_count is not None and duration_ms > 0:
        wpm = round(word_count / (duration_ms / 60000.0), 2)
    metrics = AudioTrackMetrics(
        duration_ms=duration_ms,
        rms_db=rms_db,
        peak_db=peak_db,
        silence_ratio=silence_ratio,
        is_silent=is_silent,
        speech_rate_wpm=wpm,
        sample_rate_hz=rate,
        channels=channels,
        source_path=str(path),
    )
    return _AudioDetail(metrics, tuple(frame_silent), frame_ms, _file_sha256(path))


def analyze_wav_metrics(
    wav_path: Path | str,
    *,
    word_count: int | None = None,
    silence_threshold_db: float = DEFAULT_SILENCE_THRESHOLD_DB,
    frame_ms: int = DEFAULT_FRAME_MS,
) -> AudioTrackMetrics:
    """Measure a PCM WAV (8-bit unsigned, 16/24/32-bit signed; mono or multi-channel).

    Raises AudioAnalysisError for missing, zero-byte, corrupt, empty or invalid files.
    speech_rate_wpm is computed only when word_count is given.
    """
    return _analyze(wav_path, word_count=word_count, silence_threshold_db=silence_threshold_db, frame_ms=frame_ms).metrics


# ---------------------------------------------------------------------------------------------
# 2. Pronunciation / spoken-vs-displayed consistency
# ---------------------------------------------------------------------------------------------

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_URL = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
_MARKUP = re.compile(r"<[^>]+>|\{\{.*?\}\}|\*\*|__|\[[^\]]*\]\([^)]*\)|`")
_RAW_SYMBOL = re.compile(r"[_#@|^~\\{}\[\]<>]")
_WORD = re.compile(r"[^\W_]+", re.UNICODE)


def normalize_digits(text: str) -> str:
    """Map Devanagari digits ०-९ to ASCII 0-9 (after NFC normalization)."""
    return unicodedata.normalize("NFC", text).translate(_DEVANAGARI_DIGITS)


def extract_numbers(text: str) -> list[str]:
    """Canonical numbers in text: digit literals (Arabic/Devanagari, grouped like 4,491) and number words.

    A bare Marathi/English "one" (एक / one), which usually means "a/an", is ignored unless the text also
    contains the digit 1.
    """
    found = find_spoken_numbers(normalize_digits(text))
    has_digit_one = any(n.value == "1" and not n.ambiguous_one for n in found)
    return [normalize_number(n.value) for n in found if not (n.ambiguous_one and not has_digit_one)]


def count_words(text: str | None) -> int:
    return len(_WORD.findall(normalize_digits(text or "")))


def _norm_term(term: str) -> str:
    return re.sub(r"\s+", " ", normalize_digits(term)).strip().casefold()


def _contains_term(haystack: str, term: str) -> bool:
    needle = _norm_term(term)
    return bool(needle) and needle in _norm_term(haystack)


def _num_sort(value: str) -> tuple[int, float, str]:
    try:
        return (0, float(value), value)
    except ValueError:
        return (1, 0.0, value)


@dataclass(frozen=True)
class Defect:
    code: str
    message: str
    check: str
    severity: str = "blocking"
    details: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "check": self.check,
            "severity": self.severity,
            "message": self.message,
            "details": dict(self.details),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Defect:
        return cls(
            code=str(data["code"]),
            message=str(data.get("message", "")),
            check=str(data.get("check", "")),
            severity=str(data.get("severity", "blocking")),
            details=dict(data.get("details") or {}),
        )


@dataclass(frozen=True)
class PronunciationCheck:
    status: Status
    spoken_text: str
    displayed_text: str
    spoken_numbers: tuple[str, ...]
    displayed_numbers: tuple[str, ...]
    mismatches: tuple[dict[str, Any], ...]
    defects: tuple[Defect, ...]
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "check": "pronunciation",
            "status": self.status,
            "spoken_text": self.spoken_text,
            "displayed_text": self.displayed_text,
            "spoken_numbers": list(self.spoken_numbers),
            "displayed_numbers": list(self.displayed_numbers),
            "mismatches": [dict(m) for m in self.mismatches],
            "defects": [d.to_dict() for d in self.defects],
            "reason": self.reason,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> PronunciationCheck:
        return cls(
            status=_as_status(data.get("status")),
            spoken_text=str(data.get("spoken_text", "")),
            displayed_text=str(data.get("displayed_text", "")),
            spoken_numbers=tuple(str(n) for n in data.get("spoken_numbers") or ()),
            displayed_numbers=tuple(str(n) for n in data.get("displayed_numbers") or ()),
            mismatches=tuple(dict(m) for m in data.get("mismatches") or ()),
            defects=tuple(Defect.from_dict(d) for d in data.get("defects") or ()),
            reason=str(data.get("reason", "")),
        )


_LANGUAGE_SUBJECTS = frozenset({
    "marathi", "marathi_prose", "marathi_poetry", "english", "hindi", "sanskrit", "मराठी",
})


def _extract_pronunciation_numbers(text: str, *, subject: str = "") -> list[str]:
    """Extract numbers for pronunciation comparison.

    For language subjects (e.g. Marathi/English), keep all digit-written numbers and multi-digit
    spoken numbers (>= 10) while ignoring single-digit conversational word counts ('दोन शब्द',
    'सहा उदाहरणे', 'पर्याय एक..चार') that naturally appear in teacher narration.
    """
    subj = subject.strip().lower().replace("-", "_").replace(" ", "_")
    if subj not in _LANGUAGE_SUBJECTS:
        return extract_numbers(text)
    normalized = normalize_digits(text)
    out: list[str] = []
    for item in find_spoken_numbers(normalized):
        if item.ambiguous_one:
            continue
        try:
            numeric = abs(float(item.value))
        except ValueError:
            numeric = 0.0
        if numeric >= 10:
            out.append(normalize_number(item.value))
    return out


def check_pronunciation(
    spoken_text: str | None,
    displayed_text: str | None,
    *,
    key_terms: Sequence[str] = (),
    displayed_key_terms: Sequence[str] | None = None,
    speech_rate_wpm: float | None = None,
    min_wpm: float = DEFAULT_MIN_WPM,
    max_wpm: float = DEFAULT_MAX_WPM,
    subject: str = "",
) -> PronunciationCheck:
    """Compare what is spoken with what is displayed and check script hygiene.

    Numbers are compared as multisets after Devanagari/ASCII digit and comma-grouping normalization, so
    ४४९१ vs 4,491 agrees but ४४९१ spoken vs ५४९१ displayed fails. Each key term must occur in both texts;
    each displayed key term (a label that must be on screen) must occur in the displayed text.
    """
    spoken = "" if spoken_text is None else str(spoken_text)
    displayed = "" if displayed_text is None else str(displayed_text)
    defects: list[Defect] = []
    mismatches: list[dict[str, Any]] = []

    if not spoken.strip():
        defects.append(Defect("MISSING_SPOKEN_TEXT", "No spoken transcript/script text although voiced audio is expected.",
                              "pronunciation"))
        return PronunciationCheck(BLOCKED, spoken, displayed, (), tuple(extract_numbers(displayed)), (), tuple(defects),
                                  "Spoken text missing; pronunciation cannot be verified.")

    spoken_numbers = tuple(_extract_pronunciation_numbers(spoken, subject=subject))
    displayed_numbers = tuple(_extract_pronunciation_numbers(displayed, subject=subject))
    spoken_only = sorted((Counter(spoken_numbers) - Counter(displayed_numbers)).elements(), key=_num_sort)
    displayed_only = sorted((Counter(displayed_numbers) - Counter(spoken_numbers)).elements(), key=_num_sort)
    if spoken_only or displayed_only:
        for i in range(max(len(spoken_only), len(displayed_only))):
            s = spoken_only[i] if i < len(spoken_only) else None
            d = displayed_only[i] if i < len(displayed_only) else None
            mismatches.append({"kind": "number", "spoken": s, "displayed": d, "expected": d if d is not None else s})
        defects.append(Defect(
            "SPOKEN_DISPLAYED_NUMBER_MISMATCH",
            f"Spoken number(s) {spoken_only or ['-']} do not match displayed number(s) {displayed_only or ['-']} "
            f"(spoken: {spoken.strip()!r}; displayed: {displayed.strip()!r}).",
            "pronunciation",
            details={"spoken_only": spoken_only, "displayed_only": displayed_only,
                     "spoken_numbers": list(spoken_numbers), "displayed_numbers": list(displayed_numbers)},
        ))

    for term in key_terms:
        in_spoken = _contains_term(spoken, term)
        in_displayed = _contains_term(displayed, term)
        if not (in_spoken and in_displayed):
            where = "spoken" if not in_spoken else "displayed"
            mismatches.append({"kind": "label", "term": term, "in_spoken": in_spoken, "in_displayed": in_displayed})
            defects.append(Defect("SPOKEN_DISPLAYED_LABEL_MISMATCH",
                                  f"Key label/term {term!r} is missing from the {where} text.", "pronunciation",
                                  details={"term": term, "in_spoken": in_spoken, "in_displayed": in_displayed}))
    for term in displayed_key_terms or ():
        if not _contains_term(displayed, term):
            mismatches.append({"kind": "label", "term": term, "in_spoken": _contains_term(spoken, term),
                               "in_displayed": False})
            defects.append(Defect("DISPLAYED_LABEL_MISSING", f"Required on-screen label {term!r} is not displayed.",
                                  "pronunciation", details={"term": term}))

    hygiene = ((_URL, "UNPRONOUNCEABLE_URL", "URL"), (_MARKUP, "UNEXPANDED_MARKUP", "markup"),
               (_RAW_SYMBOL, "UNEXPANDED_SYMBOL", "raw symbol"))
    for pattern, code, label in hygiene:
        found = sorted({m.group(0) for m in pattern.finditer(spoken)})
        if found:
            defects.append(Defect(code, f"Spoken text contains unexpanded {label}: {', '.join(found)}.", "pronunciation",
                                  details={"found": found}))

    if speech_rate_wpm is not None and not (min_wpm <= speech_rate_wpm <= max_wpm):
        defects.append(Defect("SPEECH_RATE_OUT_OF_RANGE",
                              f"Speech rate {speech_rate_wpm} wpm is outside {min_wpm}-{max_wpm} wpm.", "pronunciation",
                              details={"speech_rate_wpm": speech_rate_wpm, "min_wpm": min_wpm, "max_wpm": max_wpm}))

    status: Status = FAIL if defects else PASS
    reason = "; ".join(d.message for d in defects) if defects else "Spoken and displayed numbers/labels agree; hygiene ok."
    return PronunciationCheck(status, spoken, displayed, spoken_numbers, displayed_numbers, tuple(mismatches), tuple(defects),
                              reason)


# ---------------------------------------------------------------------------------------------
# 3. Caption sync and semantic cue alignment
# ---------------------------------------------------------------------------------------------


def _ms(cue: Mapping[str, Any], *keys: str) -> int | None:
    for key in keys:
        if key in cue and cue[key] is not None:
            value = cue[key]
            if isinstance(value, bool):
                raise VoiceSyncInputError(f"Cue field {key!r} must be a number of milliseconds.")
            try:
                return round(float(value))
            except (TypeError, ValueError) as exc:
                raise VoiceSyncInputError(f"Cue field {key!r} is not numeric: {value!r}") from exc
    return None


def _cue_id(cue: Mapping[str, Any], index: int) -> str:
    return str(cue.get("cue_id", cue.get("id", index)))


@dataclass(frozen=True)
class CaptionSyncCheck:
    status: Status
    cue_count: int
    max_drift_ms: int
    max_observed_drift_ms: int | None
    drifts: tuple[dict[str, Any], ...]
    dead_air: Mapping[str, int]
    defects: tuple[Defect, ...]
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "check": "caption_sync",
            "status": self.status,
            "cue_count": self.cue_count,
            "max_drift_ms": self.max_drift_ms,
            "max_observed_drift_ms": self.max_observed_drift_ms,
            "drifts": [dict(d) for d in self.drifts],
            "dead_air": dict(self.dead_air),
            "defects": [d.to_dict() for d in self.defects],
            "reason": self.reason,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> CaptionSyncCheck:
        observed = data.get("max_observed_drift_ms")
        return cls(
            status=_as_status(data.get("status")),
            cue_count=int(data.get("cue_count", 0)),
            max_drift_ms=int(data.get("max_drift_ms", DEFAULT_MAX_DRIFT_MS)),
            max_observed_drift_ms=None if observed is None else int(observed),
            drifts=tuple(dict(d) for d in data.get("drifts") or ()),
            dead_air={str(k): int(v) for k, v in (data.get("dead_air") or {}).items()},
            defects=tuple(Defect.from_dict(d) for d in data.get("defects") or ()),
            reason=str(data.get("reason", "")),
        )


def _effective_gap_ms(
    start_ms: int,
    end_ms: int,
    allowed_pause_windows: Sequence[tuple[int, int]],
) -> int:
    """Subtract intentional practice-pause / countdown windows from an inter-caption gap."""
    raw = max(0, end_ms - start_ms)
    if raw == 0 or not allowed_pause_windows:
        return raw
    covered = 0
    for p_start, p_end in allowed_pause_windows:
        ov_start = max(start_ms, p_start)
        ov_end = min(end_ms, p_end)
        if ov_end > ov_start:
            covered += ov_end - ov_start
    if covered > 0:
        # Allow small natural breath/transition margin around a declared thinking timer.
        return max(0, raw - covered - 600)
    return raw


def check_caption_sync(
    caption_cues: Sequence[Mapping[str, Any]] | None,
    *,
    audio_duration_ms: int | None = None,
    audio_dead_air: Mapping[str, int] | None = None,
    max_drift_ms: int = DEFAULT_MAX_DRIFT_MS,
    max_dead_air_ms: int = DEFAULT_MAX_DEAD_AIR_MS,
    allowed_pause_windows: Sequence[tuple[int, int]] = (),
) -> CaptionSyncCheck:
    """Check caption timing drift against spoken boundaries and flag dead air / arbitrary padding.

    Each caption cue: {cue_id, start_ms, end_ms, spoken_start_ms, spoken_end_ms}.
    No caption cues -> BLOCKED (sync not verified). Cues without spoken boundaries -> BLOCKED unless a defect fails.
    """
    if not caption_cues:
        missing = Defect("CAPTION_CUES_MISSING", "No caption cues supplied; caption sync not verified.", "caption_sync")
        return CaptionSyncCheck(BLOCKED, 0, max_drift_ms, None, (), dict(audio_dead_air or {}), (missing,),
                                "Caption cues missing.")
    defects: list[Defect] = []
    drifts: list[dict[str, Any]] = []
    max_observed: int | None = None
    unverified = False
    spans: list[tuple[int, int]] = []
    for index, cue in enumerate(caption_cues):
        cue_id = _cue_id(cue, index)
        start = _ms(cue, "start_ms", "caption_start_ms")
        end = _ms(cue, "end_ms", "caption_end_ms")
        spoken_start = _ms(cue, "spoken_start_ms")
        spoken_end = _ms(cue, "spoken_end_ms")
        if start is None or end is None:
            defects.append(Defect("CAPTION_CUE_INVALID", f"Caption cue {cue_id} lacks start/end timing.", "caption_sync",
                                  details={"cue_id": cue_id}))
            continue
        if end < start or start < 0:
            defects.append(Defect("CAPTION_CUE_INVALID", f"Caption cue {cue_id} has invalid timing {start}-{end} ms.",
                                  "caption_sync", details={"cue_id": cue_id}))
        if audio_duration_ms is not None and end > audio_duration_ms + max_drift_ms:
            defects.append(Defect("CAPTION_BEYOND_AUDIO",
                                  f"Caption cue {cue_id} ends at {end} ms after audio ends ({audio_duration_ms} ms).",
                                  "caption_sync", details={"cue_id": cue_id}))
        spans.append((start, end))
        if spoken_start is None or spoken_end is None:
            unverified = True
            drifts.append({"cue_id": cue_id, "start_drift_ms": None, "end_drift_ms": None})
            continue
        start_drift = abs(start - spoken_start)
        end_drift = abs(end - spoken_end)
        observed = max(start_drift, end_drift)
        max_observed = observed if max_observed is None else max(max_observed, observed)
        drifts.append({"cue_id": cue_id, "start_drift_ms": start_drift, "end_drift_ms": end_drift})
        if observed > max_drift_ms:
            defects.append(Defect("CAPTION_DRIFT",
                                  f"Caption cue {cue_id} drifts {observed} ms from spoken boundaries "
                                  f"(limit {max_drift_ms} ms).", "caption_sync",
                                  details={"cue_id": cue_id, "start_drift_ms": start_drift, "end_drift_ms": end_drift,
                                           "max_drift_ms": max_drift_ms}))

    dead_air: dict[str, int] = dict(audio_dead_air or {})
    ordered = sorted(spans)
    gaps = [_effective_gap_ms(a[1], b[0], allowed_pause_windows) for a, b in itertools.pairwise(ordered)]
    if gaps:
        dead_air["max_inter_caption_gap_ms"] = max(gaps)
    if "leading_silence_ms" not in dead_air and ordered:
        dead_air["leading_caption_gap_ms"] = max(0, ordered[0][0])
    if "trailing_silence_ms" not in dead_air and ordered and audio_duration_ms is not None:
        dead_air["trailing_caption_gap_ms"] = max(0, audio_duration_ms - ordered[-1][1])
    for name, value in dead_air.items():
        if value > max_dead_air_ms:
            defects.append(Defect("EXCESSIVE_DEAD_AIR",
                                  f"{name.replace('_', ' ')} of {value} ms exceeds the {max_dead_air_ms} ms budget "
                                  "(dead air / arbitrary padding).", "caption_sync",
                                  details={"kind": name, "duration_ms": value, "max_dead_air_ms": max_dead_air_ms}))

    status: Status
    if defects:
        status = FAIL
    elif unverified:
        status = BLOCKED
        defects.append(Defect("SPOKEN_BOUNDARIES_MISSING", "Caption cues lack spoken boundaries; drift not verified.",
                              "caption_sync"))
    else:
        status = PASS
    reason = "; ".join(d.message for d in defects) if defects else f"{len(caption_cues)} caption cue(s) in sync."
    return CaptionSyncCheck(status, len(caption_cues), max_drift_ms, max_observed, tuple(drifts), dead_air, tuple(defects),
                            reason)


_QUESTION_KINDS = frozenset({"practice_question", "practice_prompt", "question", "practice"})
_PAUSE_KINDS = frozenset({"practice_pause", "pause", "think_pause", "countdown"})
_REVEAL_KINDS = frozenset({"practice_reveal", "reveal", "answer", "answer_reveal"})


@dataclass(frozen=True)
class SemanticCueAlignmentCheck:
    status: Status
    cue_count: int
    practice_sequences: tuple[dict[str, Any], ...]
    defects: tuple[Defect, ...]
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "check": "semantic_alignment",
            "status": self.status,
            "cue_count": self.cue_count,
            "practice_sequences": [dict(s) for s in self.practice_sequences],
            "defects": [d.to_dict() for d in self.defects],
            "reason": self.reason,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> SemanticCueAlignmentCheck:
        return cls(
            status=_as_status(data.get("status")),
            cue_count=int(data.get("cue_count", 0)),
            practice_sequences=tuple(dict(s) for s in data.get("practice_sequences") or ()),
            defects=tuple(Defect.from_dict(d) for d in data.get("defects") or ()),
            reason=str(data.get("reason", "")),
        )


def check_semantic_cue_alignment(
    semantic_cues: Sequence[Mapping[str, Any]] | None,
    *,
    audio_duration_ms: int | None = None,
    practice_expected: bool = False,
    min_practice_pause_ms: int = DEFAULT_MIN_PRACTICE_PAUSE_MS,
    tolerance_ms: int = 100,
) -> SemanticCueAlignmentCheck:
    """Verify semantic cue timing, especially practice question -> pause -> reveal ordering.

    Each cue: {cue_id, kind, start_ms, end_ms[, spoken_start_ms]}. Kinds: practice_question, practice_pause,
    practice_reveal (aliases question/pause/countdown/reveal/answer). No cues at all -> BLOCKED when a practice
    sequence is expected, otherwise PASS with reason 'not applicable'.
    """
    if not semantic_cues:
        if practice_expected:
            missing = Defect("SEMANTIC_CUES_MISSING",
                             "Practice pause/reveal cues expected but no semantic cues supplied.", "semantic_alignment")
            return SemanticCueAlignmentCheck(BLOCKED, 0, (), (missing,), "Semantic cues missing.")
        return SemanticCueAlignmentCheck(PASS, 0, (), (), "No semantic cues supplied; not applicable.")
    defects: list[Defect] = []
    parsed: list[tuple[str, str, int, int]] = []
    for index, cue in enumerate(semantic_cues):
        cue_id = _cue_id(cue, index)
        kind = str(cue.get("kind", "")).strip().lower()
        start = _ms(cue, "start_ms")
        end = _ms(cue, "end_ms")
        if start is None:
            defects.append(Defect("SEMANTIC_CUE_INVALID", f"Semantic cue {cue_id} lacks start timing.",
                                  "semantic_alignment", details={"cue_id": cue_id}))
            continue
        end = start if end is None else end
        if start < 0 or end < start:
            defects.append(Defect("SEMANTIC_CUE_INVALID", f"Semantic cue {cue_id} has invalid timing {start}-{end} ms.",
                                  "semantic_alignment", details={"cue_id": cue_id}))
        if audio_duration_ms is not None and max(start, end) > audio_duration_ms + tolerance_ms:
            defects.append(Defect("SEMANTIC_CUE_BEYOND_AUDIO",
                                  f"Semantic cue {cue_id} ({kind}) at {start}-{end} ms lies outside the audio duration "
                                  f"({audio_duration_ms} ms).", "semantic_alignment",
                                  details={"cue_id": cue_id, "kind": kind}))
        spoken_start = _ms(cue, "spoken_start_ms")
        if spoken_start is not None and abs(start - spoken_start) > DEFAULT_MAX_DRIFT_MS:
            defects.append(Defect("SEMANTIC_CUE_DRIFT",
                                  f"Semantic cue {cue_id} is {abs(start - spoken_start)} ms away from its spoken boundary.",
                                  "semantic_alignment", details={"cue_id": cue_id}))
        parsed.append((cue_id, kind, start, end))

    questions = sorted((c for c in parsed if c[1] in _QUESTION_KINDS), key=lambda c: c[2])
    pauses = sorted((c for c in parsed if c[1] in _PAUSE_KINDS), key=lambda c: c[2])
    reveals = sorted((c for c in parsed if c[1] in _REVEAL_KINDS), key=lambda c: c[2])
    sequences: list[dict[str, Any]] = []
    if practice_expected and not questions:
        defects.append(Defect("PRACTICE_QUESTION_MISSING", "A practice question cue was expected but none was found.",
                              "semantic_alignment"))
    claimed_reveals: set[str] = set()
    for qi, (qid, _kind, q_start, _q_end) in enumerate(questions):
        next_q_start = questions[qi + 1][2] if qi + 1 < len(questions) else math.inf
        prev_q_start = questions[qi - 1][2] if qi > 0 else -math.inf
        pause = next((p for p in pauses if q_start <= p[2] < next_q_start), None)
        reveal = next((r for r in reveals if q_start <= r[2] < next_q_start), None)
        early = [r for r in reveals if prev_q_start <= r[2] < q_start]
        if reveal is not None:
            claimed_reveals.add(reveal[0])
        seq: dict[str, Any] = {
            "question_cue": qid,
            "pause_cue": pause[0] if pause else None,
            "reveal_cue": reveal[0] if reveal else (early[0][0] if early else None),
            "pause_duration_ms": (pause[3] - pause[2]) if pause else None,
        }
        sequences.append(seq)
        if pause is None:
            defects.append(Defect("PRACTICE_PAUSE_MISSING",
                                  f"Practice question {qid} has no pause window before the reveal.",
                                  "semantic_alignment", details=seq))
        else:
            pause_len = pause[3] - pause[2]
            if pause_len < min_practice_pause_ms:
                defects.append(Defect("PRACTICE_PAUSE_TOO_SHORT",
                                      f"Practice pause {pause[0]} lasts {pause_len} ms; at least "
                                      f"{min_practice_pause_ms} ms required.", "semantic_alignment", details=seq))
        if reveal is None:
            if early:
                claimed_reveals.add(early[0][0])
                defects.append(Defect("REVEAL_BEFORE_QUESTION",
                                      f"Reveal cue {early[0][0]} precedes practice question {qid}.",
                                      "semantic_alignment", details=seq))
            else:
                defects.append(Defect("PRACTICE_REVEAL_MISSING", f"Practice question {qid} has no reveal cue.",
                                      "semantic_alignment", details=seq))
        elif pause is not None and reveal[2] < pause[3] - tolerance_ms:
            defects.append(Defect("REVEAL_BEFORE_PAUSE",
                                  f"Reveal cue {reveal[0]} at {reveal[2]} ms starts before the pause {pause[0]} ends "
                                  f"({pause[3]} ms).", "semantic_alignment", details=seq))
    if not questions and (pauses or reveals):
        defects.append(Defect("PRACTICE_QUESTION_MISSING", "Pause/reveal cues exist without a practice question cue.",
                              "semantic_alignment"))
    for r in reveals:
        if questions and r[0] not in claimed_reveals and r[2] < questions[0][2]:
            defects.append(Defect("REVEAL_BEFORE_QUESTION", f"Reveal cue {r[0]} precedes the first practice question.",
                                  "semantic_alignment", details={"reveal_cue": r[0]}))

    status: Status = FAIL if defects else PASS
    reason = "; ".join(d.message for d in defects) if defects else f"{len(parsed)} semantic cue(s) aligned."
    return SemanticCueAlignmentCheck(status, len(semantic_cues), tuple(sequences), tuple(defects), reason)


# ---------------------------------------------------------------------------------------------
# 4. Voiced G1b report
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class VoicedG1bReport:
    status: Status
    checks: list[dict[str, Any]]
    defects: list[dict[str, Any]]
    provenance_digest: str
    audio_metrics: AudioTrackMetrics | None = None
    pronunciation: PronunciationCheck | None = None
    caption_sync: CaptionSyncCheck | None = None
    semantic_alignment: SemanticCueAlignmentCheck | None = None
    case_id: str = ""
    subject: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "checks": [dict(c) for c in self.checks],
            "defects": [dict(d) for d in self.defects],
            "provenance_digest": self.provenance_digest,
            "audio_metrics": self.audio_metrics.to_dict() if self.audio_metrics else None,
            "pronunciation": self.pronunciation.to_dict() if self.pronunciation else None,
            "caption_sync": self.caption_sync.to_dict() if self.caption_sync else None,
            "semantic_alignment": self.semantic_alignment.to_dict() if self.semantic_alignment else None,
            "case_id": self.case_id,
            "subject": self.subject,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> VoicedG1bReport:
        metrics = data.get("audio_metrics")
        pron = data.get("pronunciation")
        cap = data.get("caption_sync")
        sem = data.get("semantic_alignment")
        return cls(
            status=_as_status(data.get("status")),
            checks=[dict(c) for c in data.get("checks") or ()],
            defects=[dict(d) for d in data.get("defects") or ()],
            provenance_digest=str(data.get("provenance_digest", "")),
            audio_metrics=AudioTrackMetrics.from_dict(metrics) if metrics else None,
            pronunciation=PronunciationCheck.from_dict(pron) if pron else None,
            caption_sync=CaptionSyncCheck.from_dict(cap) if cap else None,
            semantic_alignment=SemanticCueAlignmentCheck.from_dict(sem) if sem else None,
            case_id=str(data.get("case_id", "")),
            subject=str(data.get("subject", "")),
        )


def _check_entry(name: str, status: str, reason: str) -> dict[str, Any]:
    return {"check": name, "status": status, "reason": reason}


def _practice_pause_windows(semantic_cues: Sequence[Mapping[str, Any]] | None) -> tuple[tuple[int, int], ...]:
    windows: list[tuple[int, int]] = []
    for cue in semantic_cues or ():
        if str(cue.get("kind", "")).strip().lower() in _PAUSE_KINDS:
            start = _ms(cue, "start_ms")
            end = _ms(cue, "end_ms")
            if start is not None and end is not None and end > start:
                windows.append((start, end))
    return tuple(windows)


def evaluate_voiced_g1b(
    audio_path: Path | str | None,
    *,
    spoken_text: str | None = None,
    displayed_text: str | None = None,
    caption_cues: Sequence[Mapping[str, Any]] | None = None,
    semantic_cues: Sequence[Mapping[str, Any]] | None = None,
    key_terms: Sequence[str] = (),
    displayed_key_terms: Sequence[str] | None = None,
    practice_expected: bool = False,
    word_count: int | None = None,
    transcript_source: str | None = None,
    max_drift_ms: int = DEFAULT_MAX_DRIFT_MS,
    max_dead_air_ms: int = DEFAULT_MAX_DEAD_AIR_MS,
    min_practice_pause_ms: int = DEFAULT_MIN_PRACTICE_PAUSE_MS,
    silence_threshold_db: float = DEFAULT_SILENCE_THRESHOLD_DB,
    case_id: str = "",
    subject: str = "",
) -> VoicedG1bReport:
    """Evaluate actual voiced G1b for one audio track.

    spoken_text should be the transcript of the *rendered* audio (ASR or human transcript); pass
    transcript_source (e.g. 'asr:faster_whisper' or 'human') to record where it came from. Without a declared
    source the report records that the spoken text is unverified script/transcript text.
    """
    checks: list[dict[str, Any]] = []
    defects: list[Defect] = []
    detail: _AudioDetail | None = None
    audio_status: Status
    try:
        detail = _analyze(audio_path, word_count=None, silence_threshold_db=silence_threshold_db, frame_ms=DEFAULT_FRAME_MS)
    except AudioAnalysisError as exc:
        if exc.code in ("missing", "no_path"):
            audio_status = BLOCKED
            defects.append(Defect("AUDIO_MISSING", str(exc), "audio"))
        else:
            audio_status = FAIL
            defects.append(Defect("AUDIO_" + exc.code.upper(), str(exc), "audio"))
        checks.append(_check_entry("audio", audio_status, str(exc)))
    else:
        m = detail.metrics
        if m.is_silent:
            audio_status = FAIL
            msg = (f"Audio is silent (rms {m.rms_db} dB, peak {m.peak_db} dB, silence ratio {m.silence_ratio}); "
                   "silent audio can never pass voiced G1b.")
            defects.append(Defect("AUDIO_SILENT", msg, "audio",
                                  details={"rms_db": m.rms_db, "peak_db": m.peak_db, "silence_ratio": m.silence_ratio}))
            checks.append(_check_entry("audio", FAIL, msg))
        else:
            audio_status = PASS
            checks.append(_check_entry("audio", PASS, f"Non-silent audio, {m.duration_ms} ms."))

    metrics = detail.metrics if detail else None
    words = word_count if word_count is not None else (count_words(spoken_text) if spoken_text else None)
    if metrics is not None and words is not None and metrics.duration_ms > 0:
        rate = round(words / (metrics.duration_ms / 60000.0), 2)
        metrics = AudioTrackMetrics(**{**metrics.to_dict(), "speech_rate_wpm": rate})

    pronunciation: PronunciationCheck | None = None
    caption: CaptionSyncCheck | None = None
    semantic: SemanticCueAlignmentCheck | None = None
    if audio_status == PASS:
        pronunciation = check_pronunciation(
            spoken_text, displayed_text, key_terms=key_terms, displayed_key_terms=displayed_key_terms,
            speech_rate_wpm=metrics.speech_rate_wpm if (metrics and word_count is not None) else None,
            subject=subject,
        )
        checks.append(_check_entry("pronunciation", pronunciation.status, pronunciation.reason))
        defects.extend(pronunciation.defects)
        if transcript_source is None:
            checks.append(_check_entry("transcript_source", "REVIEW_REQUIRED",
                                       "Spoken text source not declared; ASR/human transcript of rendered audio unverified."))
        else:
            checks.append(_check_entry("transcript_source", "INFO", f"Spoken text source: {transcript_source}."))

        dead_air: dict[str, int] = {}
        if detail is not None:
            dead_air = {
                "leading_silence_ms": detail.leading_silence_ms,
                "trailing_silence_ms": detail.trailing_silence_ms,
                "longest_internal_silence_ms": detail.longest_internal_silence_ms(_practice_pause_windows(semantic_cues)),
            }
        duration = metrics.duration_ms if metrics else None
        pause_windows = _practice_pause_windows(semantic_cues)
        caption = check_caption_sync(caption_cues, audio_duration_ms=duration, audio_dead_air=dead_air,
                                     max_drift_ms=max_drift_ms, max_dead_air_ms=max_dead_air_ms,
                                     allowed_pause_windows=pause_windows)
        checks.append(_check_entry("caption_sync", caption.status, caption.reason))
        defects.extend(caption.defects)

        semantic = check_semantic_cue_alignment(semantic_cues, audio_duration_ms=duration,
                                                practice_expected=practice_expected,
                                                min_practice_pause_ms=min_practice_pause_ms)
        checks.append(_check_entry("semantic_alignment", semantic.status, semantic.reason))
        defects.extend(semantic.defects)
        status = _worst([audio_status, pronunciation.status, caption.status, semantic.status])
    else:
        status = audio_status

    checks.append(_check_entry("listening_review", "REVIEW_REQUIRED",
                               "Teacher listening review is still required; automated checks never replace it."))
    payload = {
        "schema": "vlp.audio.voice_sync_qa.voiced_g1b.v1",
        "status": status,
        "case_id": case_id,
        "subject": subject,
        "audio_sha256": detail.sha256 if detail else None,
        "audio_error": None if detail else sorted(d.code for d in defects if d.check == "audio"),
        "audio_metrics": ({k: v for k, v in metrics.to_dict().items() if k != "source_path"} if metrics else None),
        "spoken_text": spoken_text,
        "displayed_text": displayed_text,
        "caption_cues": [dict(c) for c in caption_cues] if caption_cues else None,
        "semantic_cues": [dict(c) for c in semantic_cues] if semantic_cues else None,
        "key_terms": list(key_terms),
        "transcript_source": transcript_source,
        "checks": checks,
        "defects": [d.to_dict() for d in defects],
    }
    return VoicedG1bReport(
        status=status,
        checks=checks,
        defects=[d.to_dict() for d in defects],
        provenance_digest=_canonical_digest(payload),
        audio_metrics=metrics,
        pronunciation=pronunciation,
        caption_sync=caption,
        semantic_alignment=semantic,
        case_id=case_id,
        subject=subject,
    )


# ---------------------------------------------------------------------------------------------
# 5. Local ASR/TTS backend probe (read-only)
# ---------------------------------------------------------------------------------------------

_BACKENDS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...], str], ...] = (
    ("edge_tts", "tts", ("edge_tts",), ("edge-tts",), "Package uses Microsoft Edge online voices (network); not offline."),
    ("piper", "tts", ("piper",), ("piper",), "Offline neural TTS."),
    ("espeak_ng", "tts", (), ("espeak-ng",), "Offline formant TTS."),
    ("espeak", "tts", (), ("espeak",), "Offline formant TTS (legacy)."),
    ("festival", "tts", (), ("festival",), "Offline TTS."),
    ("faster_whisper", "asr", ("faster_whisper",), (), "Offline ASR (CTranslate2)."),
    ("whisper", "asr", ("whisper",), ("whisper",), "Offline ASR (OpenAI Whisper, local weights)."),
    ("vosk", "asr", ("vosk",), ("vosk-transcriber",), "Offline ASR."),
    ("ffmpeg", "media", (), ("ffmpeg",), "Media conversion."),
    ("ffprobe", "media", (), ("ffprobe",), "Media inspection."),
)


@dataclass(frozen=True)
class LocalVoiceBackendStatus:
    name: str
    kind: str  # tts | asr | media
    available: bool
    executable_or_module: str
    notes: str

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "kind": self.kind, "available": self.available,
                "executable_or_module": self.executable_or_module, "notes": self.notes}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> LocalVoiceBackendStatus:
        return cls(str(data["name"]), str(data["kind"]), bool(data["available"]), str(data["executable_or_module"]),
                   str(data.get("notes", "")))


def _module_present(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError, AttributeError):
        return False


def probe_local_voice_backends() -> list[LocalVoiceBackendStatus]:
    """Read-only detection of installed local/free voice backends. Never installs or invokes anything."""
    out: list[LocalVoiceBackendStatus] = []
    for name, kind, modules, executables, notes in _BACKENDS:
        found = ""
        for module in modules:
            if _module_present(module):
                found = f"module:{module}"
                break
        if not found:
            for exe in executables:
                if shutil.which(exe):
                    found = f"executable:{exe}"
                    break
        candidates = ", ".join([*(f"module:{m}" for m in modules), *(f"executable:{e}" for e in executables)])
        out.append(LocalVoiceBackendStatus(
            name=name, kind=kind, available=bool(found), executable_or_module=found or candidates,
            notes=notes if found else f"{notes} Not detected.",
        ))
    return out


# ---------------------------------------------------------------------------------------------
# 6. Comparative pilot contract
# ---------------------------------------------------------------------------------------------

PILOT_SUBJECTS: tuple[str, ...] = ("mathematics", "iq", "marathi", "english", "science", "social_studies", "practical")
_SUBJECT_ALIASES: dict[str, str] = {
    "math": "mathematics", "maths": "mathematics", "mathematics": "mathematics", "गणित": "mathematics",
    "iq": "iq", "mental_ability": "iq", "mental ability": "iq", "intelligence": "iq", "reasoning": "iq",
    "marathi": "marathi", "mr": "marathi", "मराठी": "marathi",
    "english": "english", "en": "english",
    "science": "science", "evs": "science", "विज्ञान": "science",
    "social_studies": "social_studies", "social studies": "social_studies", "social": "social_studies",
    "sst": "social_studies", "history": "social_studies", "geography": "social_studies", "civics": "social_studies",
    "practical": "practical", "practicals": "practical",
}
_NUMERIC_SUBJECTS = frozenset({"mathematics", "iq"})


def normalize_subject(subject: object) -> str:
    key = re.sub(r"[\s\-]+", "_", str(subject or "").strip().casefold())
    if key in _SUBJECT_ALIASES:
        return _SUBJECT_ALIASES[key]
    spaced = key.replace("_", " ")
    if spaced in _SUBJECT_ALIASES:
        return _SUBJECT_ALIASES[spaced]
    raise VoiceSyncInputError(f"Unknown pilot subject: {subject!r}")


def normalize_strategy(strategy: object, subject: str) -> str:
    text = re.sub(r"[\s\-]+", "_", str(strategy or "").strip().casefold())
    if text in ("numeric", "non_numeric"):
        return text
    if text == "nonnumeric":
        return "non_numeric"
    if text:
        raise VoiceSyncInputError(f"Unknown pilot strategy: {strategy!r}")
    return "numeric" if subject in _NUMERIC_SUBJECTS else "non_numeric"


def _cue_tuple(value: object) -> tuple[Mapping[str, Any], ...] | None:
    if value is None:
        return None
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise VoiceSyncInputError("Cue lists must be sequences of mappings.")
    out: list[Mapping[str, Any]] = []
    for item in value:
        if not isinstance(item, Mapping):
            raise VoiceSyncInputError(f"Cue must be a mapping, got {type(item).__name__}.")
        out.append(dict(item))
    return tuple(out)


@dataclass(frozen=True)
class ComparativePilotCase:
    case_id: str
    subject: str
    strategy: str = ""
    audio_path: str | None = None
    spoken_text: str | None = None
    displayed_text: str | None = None
    caption_cues: tuple[Mapping[str, Any], ...] | None = None
    semantic_cues: tuple[Mapping[str, Any], ...] | None = None
    key_terms: tuple[str, ...] = ()
    practice_expected: bool = False
    required: bool = True
    medium: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id, "subject": self.subject, "strategy": self.strategy,
            "audio_path": self.audio_path, "spoken_text": self.spoken_text, "displayed_text": self.displayed_text,
            "caption_cues": [dict(c) for c in self.caption_cues] if self.caption_cues is not None else None,
            "semantic_cues": [dict(c) for c in self.semantic_cues] if self.semantic_cues is not None else None,
            "key_terms": list(self.key_terms), "practice_expected": self.practice_expected, "required": self.required,
            "medium": self.medium,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any], *, base_dir: Path | str | None = None) -> ComparativePilotCase:
        audio = data.get("audio_path")
        audio_str = None if audio in (None, "") else str(audio)
        if audio_str and base_dir is not None and not Path(audio_str).is_absolute():
            audio_str = str(Path(base_dir) / audio_str)
        return cls(
            case_id=str(data.get("case_id", "")),
            subject=str(data.get("subject", "")),
            strategy=str(data.get("strategy", "") or ""),
            audio_path=audio_str,
            spoken_text=None if data.get("spoken_text") is None else str(data.get("spoken_text")),
            displayed_text=None if data.get("displayed_text") is None else str(data.get("displayed_text")),
            caption_cues=_cue_tuple(data.get("caption_cues")),
            semantic_cues=_cue_tuple(data.get("semantic_cues")),
            key_terms=tuple(str(t) for t in data.get("key_terms") or ()),
            practice_expected=bool(data.get("practice_expected", False)),
            required=bool(data.get("required", True)),
            medium=str(data.get("medium", "") or ""),
        )


@dataclass(frozen=True)
class ComparativePilotSummary:
    status: Status
    cases: list[dict[str, Any]]
    total: int
    passed: int
    failed: int
    blocked: int
    subjects_covered: list[str]
    subjects_missing: list[str]
    provenance_digest: str
    strategies_covered: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status, "cases": [dict(c) for c in self.cases], "total": self.total, "passed": self.passed,
            "failed": self.failed, "blocked": self.blocked, "subjects_covered": list(self.subjects_covered),
            "subjects_missing": list(self.subjects_missing), "strategies_covered": list(self.strategies_covered),
            "provenance_digest": self.provenance_digest,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ComparativePilotSummary:
        return cls(
            status=_as_status(data.get("status")), cases=[dict(c) for c in data.get("cases") or ()],
            total=int(data.get("total", 0)), passed=int(data.get("passed", 0)), failed=int(data.get("failed", 0)),
            blocked=int(data.get("blocked", 0)), subjects_covered=[str(s) for s in data.get("subjects_covered") or ()],
            subjects_missing=[str(s) for s in data.get("subjects_missing") or ()],
            provenance_digest=str(data.get("provenance_digest", "")),
            strategies_covered=[str(s) for s in data.get("strategies_covered") or ()],
        )


def evaluate_comparative_pilot(
    cases: Sequence[ComparativePilotCase | Mapping[str, Any]],
    *,
    required_subjects: Sequence[str] = PILOT_SUBJECTS,
    base_dir: Path | str | None = None,
) -> ComparativePilotSummary:
    """Run voiced G1b over comparative pilot cases across subject families.

    Overall FAIL if any case fails; otherwise BLOCKED if any required case is blocked, any required subject
    family is missing, or there are no cases; PASS only if every case has real voiced audio and clean sync.
    """
    outcomes: list[dict[str, Any]] = []
    for raw in cases:
        case = raw if isinstance(raw, ComparativePilotCase) else ComparativePilotCase.from_dict(raw, base_dir=base_dir)
        subject = normalize_subject(case.subject)
        strategy = normalize_strategy(case.strategy, subject)
        report = evaluate_voiced_g1b(
            case.audio_path, spoken_text=case.spoken_text, displayed_text=case.displayed_text,
            caption_cues=case.caption_cues, semantic_cues=case.semantic_cues, key_terms=case.key_terms,
            practice_expected=case.practice_expected, case_id=case.case_id, subject=subject,
        )
        outcomes.append({
            "case_id": case.case_id, "subject": subject, "strategy": strategy, "required": case.required,
            "status": report.status, "defect_codes": [str(d.get("code")) for d in report.defects],
            "provenance_digest": report.provenance_digest,
        })
    passed = sum(1 for o in outcomes if o["status"] == PASS)
    failed = sum(1 for o in outcomes if o["status"] == FAIL)
    blocked = sum(1 for o in outcomes if o["status"] == BLOCKED)
    present = {str(o["subject"]) for o in outcomes}
    covered = [s for s in PILOT_SUBJECTS if s in present]
    required_norm = [normalize_subject(s) for s in required_subjects]
    missing = [s for s in PILOT_SUBJECTS if s in required_norm and s not in present]
    strategies = sorted({str(o["strategy"]) for o in outcomes})

    status: Status
    if failed:
        status = FAIL
    elif not outcomes or missing or blocked:
        status = BLOCKED
    else:
        status = PASS
    digest = _canonical_digest({"schema": "vlp.audio.voice_sync_qa.comparative_pilot.v1", "status": status,
                                "cases": outcomes, "missing": missing})
    return ComparativePilotSummary(status, outcomes, len(outcomes), passed, failed, blocked, covered, missing, digest,
                                   strategies)


__all__ = [
    "BLOCKED",
    "CONTRACT_KEYS",
    "FAIL",
    "PASS",
    "PILOT_SUBJECTS",
    "AudioAnalysisError",
    "AudioTrackMetrics",
    "CaptionSyncCheck",
    "ComparativePilotCase",
    "ComparativePilotSummary",
    "Defect",
    "LocalVoiceBackendStatus",
    "PronunciationCheck",
    "SemanticCueAlignmentCheck",
    "VoiceSyncInputError",
    "VoicedG1bReport",
    "analyze_wav_metrics",
    "check_caption_sync",
    "check_pronunciation",
    "check_semantic_cue_alignment",
    "count_words",
    "evaluate_comparative_pilot",
    "evaluate_voiced_g1b",
    "extract_numbers",
    "normalize_digits",
    "normalize_strategy",
    "normalize_subject",
    "probe_local_voice_backends",
]
