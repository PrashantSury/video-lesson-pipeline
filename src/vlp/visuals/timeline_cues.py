"""Sprint 16 (Phase D, Package D2): editable scene timelines, cues and chunk fingerprints.

Builds deterministic, editable cue timelines for one pedagogy beat aligned to the *actual*
narration duration (``audio_duration_ms``):

* progressive explanation: ``title_intro -> [diagram_reveal] -> concept_step... -> [highlight]
  -> [recap_point]``;
* practice: ``[title_intro] -> practice_prompt -> practice_pause -> answer_reveal -> rationale``;
* compatible legacy fallback: a single ``legacy_static`` cue covering the whole scene.

Rules:

* No arbitrary padding: cues tile ``[0, audio_duration_ms]`` exactly, so there is no trailing
  dead air. If semantic cue hints (``beat["cues"]`` with ``seconds``) end more than
  ``MAX_ALLOWED_TRAILING_PADDING_MS`` (750 ms) before the audio ends, the timeline is flagged
  instead of silently stretching.
* Captions are linked to cues (``sync_captions_to_cues``) with drift warnings beyond
  ``max_drift_ms``; caption text (including Devanagari) is preserved exactly.
* Every scene carries the Phase E handoff fingerprints (``ChunkFingerprint``): scene, asset,
  cue, renderer, config and combined canonical SHA-256 digests. ``diff_changed_chunks`` tells
  D4 / Phase E which chunks are dirty so only those are re-rendered.

Pure standard library plus existing repo modules. Nothing here renders, approves or qualifies.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Literal, get_args

from vlp.lessons.pedagogy_plan import PedagogyBeat
from vlp.util import sha256_json
from vlp.visuals.renderer_benchmark import compute_renderer_fingerprint
from vlp.visuals.visual_assets import MEDIUM_TO_SHORT, normalize_medium, normalize_subject

TIMELINE_SCHEMA_VERSION = 1

CueKind = Literal[
    "title_intro",
    "concept_step",
    "diagram_reveal",
    "highlight",
    "practice_prompt",
    "practice_pause",
    "answer_reveal",
    "rationale",
    "recap_point",
    "legacy_static",
]
CUE_KINDS: tuple[str, ...] = get_args(CueKind)

#: Trailing dead air beyond this is flagged as arbitrary padding.
MAX_ALLOWED_TRAILING_PADDING_MS = 750

#: Minimum readable dwell per cue kind (ms).
MIN_DWELL_MS: dict[str, int] = {
    "title_intro": 800,
    "concept_step": 1000,
    "diagram_reveal": 1000,
    "highlight": 600,
    "practice_prompt": 1500,
    "practice_pause": 2000,
    "answer_reveal": 1200,
    "rationale": 1500,
    "recap_point": 1000,
    "legacy_static": 1000,
}
MIN_PRACTICE_PAUSE_MS = MIN_DWELL_MS["practice_pause"]

DEFAULT_RENDERER_ID = "pillow_ffmpeg"

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[।.!?])\s+|\n+")
_DEVANAGARI_DIGIT_RE = re.compile(r"[०-९]+")
_ASCII_DIGIT_RE = re.compile(r"[0-9]+")


def _short_medium(medium: str) -> str:
    full = normalize_medium(medium)
    return MEDIUM_TO_SHORT.get(full, full)


class TimelineCueError(ValueError):
    """Raised for malformed timeline inputs."""


# ---------------------------------------------------------------------------
# Data contracts
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CueEvent:
    """One editable timed cue inside a scene."""

    cue_id: str
    kind: str
    start_ms: int
    end_ms: int
    label: str
    target_region: str
    progressive_index: int = 0
    editable: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def duration_ms(self) -> int:
        return self.end_ms - self.start_ms

    def to_dict(self) -> dict[str, Any]:
        return {
            "cue_id": self.cue_id,
            "kind": self.kind,
            "start_ms": self.start_ms,
            "end_ms": self.end_ms,
            "label": self.label,
            "target_region": self.target_region,
            "progressive_index": self.progressive_index,
            "editable": self.editable,
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> CueEvent:
        meta = data.get("metadata")
        return cls(
            cue_id=str(data.get("cue_id") or ""),
            kind=str(data.get("kind") or ""),
            start_ms=int(data.get("start_ms", 0)),
            end_ms=int(data.get("end_ms", 0)),
            label=str(data.get("label") or ""),
            target_region=str(data.get("target_region") or ""),
            progressive_index=int(data.get("progressive_index", 0) or 0),
            editable=bool(data.get("editable", True)),
            metadata=dict(meta) if isinstance(meta, Mapping) else {},
        )


@dataclass(frozen=True)
class CaptionSegment:
    """One caption segment, optionally linked to the cue it accompanies."""

    segment_id: str
    start_ms: int
    end_ms: int
    text: str
    medium: str
    cue_id: str | None = None
    spoken_numbers: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "segment_id": self.segment_id,
            "start_ms": self.start_ms,
            "end_ms": self.end_ms,
            "text": self.text,
            "medium": self.medium,
            "cue_id": self.cue_id,
            "spoken_numbers": list(self.spoken_numbers),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> CaptionSegment:
        nums = data.get("spoken_numbers") or ()
        cue = data.get("cue_id")
        return cls(
            segment_id=str(data.get("segment_id") or data.get("id") or ""),
            start_ms=int(data.get("start_ms", 0)),
            end_ms=int(data.get("end_ms", 0)),
            text=str(data.get("text") or ""),
            medium=_short_medium(str(data.get("medium") or "")),
            cue_id=str(cue) if cue else None,
            spoken_numbers=tuple(str(n) for n in nums),
        )


@dataclass(frozen=True)
class PracticeRevealSchedule:
    """Timed practice -> pause -> reveal -> rationale schedule."""

    prompt_start_ms: int
    pause_start_ms: int
    pause_end_ms: int
    reveal_start_ms: int
    rationale_start_ms: int
    rationale_end_ms: int

    def validate(self) -> list[str]:
        issues: list[str] = []
        s = self
        if not (s.prompt_start_ms < s.pause_start_ms < s.pause_end_ms <= s.reveal_start_ms):
            issues.append(
                "practice schedule order invalid: expected prompt_start < pause_start < pause_end <= reveal_start"
            )
        if not (s.reveal_start_ms < s.rationale_start_ms < s.rationale_end_ms):
            issues.append("practice schedule order invalid: expected reveal_start < rationale_start < rationale_end")
        if s.pause_start_ms - s.prompt_start_ms < MIN_DWELL_MS["practice_prompt"]:
            issues.append("practice prompt dwell too short to read")
        if s.pause_end_ms - s.pause_start_ms < MIN_PRACTICE_PAUSE_MS:
            issues.append("practice pause too short for learners to attempt the answer")
        if s.rationale_start_ms - s.reveal_start_ms < MIN_DWELL_MS["answer_reveal"]:
            issues.append("answer reveal dwell too short to read")
        if s.rationale_end_ms - s.rationale_start_ms < MIN_DWELL_MS["rationale"]:
            issues.append("rationale dwell too short to read")
        return issues

    def to_dict(self) -> dict[str, Any]:
        return {
            "prompt_start_ms": self.prompt_start_ms,
            "pause_start_ms": self.pause_start_ms,
            "pause_end_ms": self.pause_end_ms,
            "reveal_start_ms": self.reveal_start_ms,
            "rationale_start_ms": self.rationale_start_ms,
            "rationale_end_ms": self.rationale_end_ms,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> PracticeRevealSchedule:
        return cls(**{k: int(data[k]) for k in (
            "prompt_start_ms", "pause_start_ms", "pause_end_ms",
            "reveal_start_ms", "rationale_start_ms", "rationale_end_ms",
        )})


@dataclass(frozen=True)
class ChunkFingerprint:
    """Phase E handoff fingerprints for one render chunk (all canonical SHA-256 hex)."""

    chunk_id: str
    scene_digest: str
    asset_digest: str
    cue_digest: str
    renderer_digest: str
    config_digest: str
    combined_digest: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "scene_digest": self.scene_digest,
            "asset_digest": self.asset_digest,
            "cue_digest": self.cue_digest,
            "renderer_digest": self.renderer_digest,
            "config_digest": self.config_digest,
            "combined_digest": self.combined_digest,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ChunkFingerprint:
        return cls(**{k: str(data.get(k) or "") for k in (
            "chunk_id", "scene_digest", "asset_digest", "cue_digest",
            "renderer_digest", "config_digest", "combined_digest",
        )})


@dataclass(frozen=True)
class SceneTimeline:
    """Editable timeline of one scene/beat."""

    scene_id: str
    beat_id: str
    subject: str
    medium: str
    total_duration_ms: int
    cues: tuple[CueEvent, ...]
    captions: tuple[CaptionSegment, ...]
    practice_schedule: PracticeRevealSchedule | None
    renderer_id: str
    fallback_used: bool
    fingerprint: ChunkFingerprint
    warnings: tuple[str, ...] = field(default_factory=tuple)
    schema_version: int = TIMELINE_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "scene_id": self.scene_id,
            "beat_id": self.beat_id,
            "subject": self.subject,
            "medium": self.medium,
            "total_duration_ms": self.total_duration_ms,
            "cues": [c.to_dict() for c in self.cues],
            "captions": [c.to_dict() for c in self.captions],
            "practice_schedule": self.practice_schedule.to_dict() if self.practice_schedule else None,
            "renderer_id": self.renderer_id,
            "fallback_used": self.fallback_used,
            "fingerprint": self.fingerprint.to_dict(),
            "warnings": list(self.warnings),
        }


# ---------------------------------------------------------------------------
# Beat normalisation
# ---------------------------------------------------------------------------


def _beat_fields(beat: PedagogyBeat | Mapping[str, Any]) -> dict[str, Any]:
    if isinstance(beat, PedagogyBeat):
        data: dict[str, Any] = dict(beat.to_dict())
    elif isinstance(beat, Mapping):
        data = dict(beat)
    else:
        raise TimelineCueError("beat must be a PedagogyBeat or mapping")

    vi = data.get("visual_intent")
    semantic: Any = {}
    if isinstance(vi, Mapping):
        vi_kind = str(vi.get("kind") or "")
        semantic = vi.get("semantic") if isinstance(vi.get("semantic"), Mapping) else {}
    else:
        vi_kind = str(getattr(vi, "kind", vi) or "")
        semantic = getattr(vi, "semantic", {}) or {}
    has_diagram = bool(data.get("has_diagram") or data.get("diagram") or data.get("diagram_spec"))
    if not has_diagram and isinstance(semantic, Mapping):
        has_diagram = bool(semantic.get("diagram") or semantic.get("diagram_spec"))
    if not has_diagram and vi_kind.casefold() in {"diagram", "figure", "crop", "geometry", "chart"}:
        has_diagram = True

    stage = str(data.get("stage") or "concept").strip().casefold()
    role = str(data.get("role") or "").strip().casefold()
    scene_type = str(data.get("scene_type") or data.get("kind") or "").strip().casefold()
    is_practice = (
        stage == "practice"
        or role in {"practice", "question", "assessment"}
        or scene_type in {"practice", "mcq", "question"}
        or bool(data.get("has_practice_reveal"))
        or bool(data.get("q") or data.get("question"))
    )

    steps: list[str] = []
    raw_steps = data.get("steps")
    if isinstance(raw_steps, Sequence) and not isinstance(raw_steps, str):
        for item in raw_steps:
            if isinstance(item, Mapping):
                steps.append(str(item.get("t") or item.get("text") or ""))
            else:
                steps.append(str(item))
    text = str(data.get("teaching_text") or data.get("narration_text") or "")
    if not steps and text:
        steps = [p.strip() for p in _SENTENCE_SPLIT_RE.split(text) if p.strip()]

    sem_cues: list[dict[str, Any]] = []
    for c in data.get("cues") or []:
        if isinstance(c, Mapping):
            sem_cues.append(dict(c))
        elif hasattr(c, "to_dict"):
            sem_cues.append(dict(c.to_dict()))

    beat_id = str(data.get("beat_id") or data.get("id") or "beat-01")
    answer = data.get("answer_text") or data.get("answer") or ""
    return {
        "beat_id": beat_id,
        "scene_id": str(data.get("scene_id") or beat_id),
        "chunk_id": str(data.get("chunk_id") or data.get("scene_id") or beat_id),
        "stage": stage,
        "title": str(data.get("title") or ""),
        "text": text,
        "steps": steps,
        "has_diagram": has_diagram,
        "is_practice": is_practice,
        "is_recap": stage == "recap" or role == "recap",
        "question": str(data.get("q") or data.get("question") or ""),
        "answer": str(answer),
        "rationale": str(data.get("rationale") or data.get("reason") or ""),
        "semantic_cues": sem_cues,
        "subject": normalize_subject(str(data.get("subject") or "")),
        "medium": _short_medium(str(data.get("medium") or "")),
        "payload": data,
    }


def _check_duration(audio_duration_ms: int) -> int:
    if isinstance(audio_duration_ms, bool) or not isinstance(audio_duration_ms, int):
        raise TimelineCueError("audio_duration_ms must be an int")
    if audio_duration_ms <= 0:
        raise TimelineCueError("audio_duration_ms must be positive")
    return audio_duration_ms


def _allocate(total: int, weights: Sequence[float], minimums: Sequence[int]) -> list[int]:
    """Split ``total`` proportionally to weights, honouring minimums when they fit; sums exactly."""

    n = len(weights)
    if n == 0:
        return []
    mins = list(minimums)
    if sum(mins) > total:
        # Too short to be readable: split proportionally and let validation flag short dwells.
        mins = [0] * n
    remaining = total - sum(mins)
    wsum = sum(weights) or float(n)
    raw = [remaining * w / wsum for w in weights]
    extra = [int(x) for x in raw]
    leftover = remaining - sum(extra)
    order = sorted(range(n), key=lambda i: (-(raw[i] - extra[i]), i))
    for i in order[:leftover]:
        extra[i] += 1
    return [b + e for b, e in zip(mins, extra, strict=True)]


def _semantic_hint_end_ms(sem_cues: Sequence[Mapping[str, Any]]) -> int | None:
    secs = [int(c.get("seconds", 0) or 0) for c in sem_cues]
    if not secs or not any(secs):
        return None
    return sum(secs) * 1000


# ---------------------------------------------------------------------------
# Cue construction
# ---------------------------------------------------------------------------


def _mk(scene_id: str, idx: int, kind: str, start: int, end: int, label: str, region: str,
        progressive_index: int = 0, editable: bool = True, **meta: Any) -> CueEvent:
    return CueEvent(
        cue_id=f"{scene_id}-cue{idx:02d}-{kind}",
        kind=kind,
        start_ms=start,
        end_ms=end,
        label=label,
        target_region=region,
        progressive_index=progressive_index,
        editable=editable,
        metadata=dict(meta),
    )


def _progressive_cues(f: Mapping[str, Any], total: int) -> list[CueEvent]:
    scene_id = str(f["scene_id"])
    specs: list[tuple[str, str, str, float]] = []  # kind, label, region, weight
    if f["title"]:
        specs.append(("title_intro", str(f["title"]), "title", 1.0))
    if f["has_diagram"]:
        specs.append(("diagram_reveal", str(f["title"] or "diagram"), "visual", 1.5))
    steps = list(f["steps"]) or ([str(f["text"])] if f["text"] else [str(f["title"] or "explanation")])
    for i, step in enumerate(steps):
        specs.append(("concept_step", step, "body", 2.0))
        if i == len(steps) - 1 and len(steps) > 1:
            specs.append(("highlight", step, "body", 0.8))
    if f["is_recap"]:
        specs.append(("recap_point", steps[-1] if steps else str(f["title"]), "body", 1.2))
    durations = _allocate(total, [s[3] for s in specs], [MIN_DWELL_MS[s[0]] for s in specs])
    cues: list[CueEvent] = []
    t = 0
    prog = 0
    for idx, ((kind, label, region, _), dur) in enumerate(zip(specs, durations, strict=True), start=1):
        if kind in {"concept_step", "diagram_reveal", "recap_point"}:
            prog += 1
        cues.append(_mk(scene_id, idx, kind, t, t + dur, label, region, 0 if kind == "title_intro" else prog))
        t += dur
    return cues


def _practice_cues(
    f: Mapping[str, Any], total: int, practice_pause_ms: int
) -> tuple[list[CueEvent], PracticeRevealSchedule, list[str]]:
    scene_id = str(f["scene_id"])
    warnings: list[str] = []
    has_title = bool(f["title"])
    title_ms = 0
    if has_title:
        title_ms = min(max(MIN_DWELL_MS["title_intro"], total // 10), max(0, total // 4))
    rest = total - title_ms
    pause = practice_pause_ms
    fixed_min = MIN_DWELL_MS["practice_prompt"] + MIN_DWELL_MS["answer_reveal"] + MIN_DWELL_MS["rationale"]
    if pause + fixed_min > rest:
        shrunk = max(0, rest - fixed_min)
        warnings.append(
            f"practice pause reduced from {practice_pause_ms} ms to {shrunk} ms to fit audio duration {total} ms"
        )
        pause = shrunk
    flexible = rest - pause
    prompt, reveal, _rationale = _allocate(
        flexible,
        [2.0, 1.2, 1.8],
        [MIN_DWELL_MS["practice_prompt"], MIN_DWELL_MS["answer_reveal"], MIN_DWELL_MS["rationale"]],
    )
    cues: list[CueEvent] = []
    idx = 1
    t = 0
    if has_title:
        cues.append(_mk(scene_id, idx, "title_intro", 0, title_ms, str(f["title"]), "title"))
        idx += 1
        t = title_ms
    prompt_start = t
    prompt_label = str(f["question"] or f["text"] or f["title"])
    cues.append(_mk(scene_id, idx, "practice_prompt", t, t + prompt, prompt_label, "question", 1))
    t += prompt
    idx += 1
    pause_start = t
    cues.append(_mk(scene_id, idx, "practice_pause", t, t + pause, "", "timer", 2, requested_pause_ms=practice_pause_ms))
    t += pause
    idx += 1
    reveal_start = t
    cues.append(_mk(scene_id, idx, "answer_reveal", t, t + reveal, str(f["answer"]), "answer", 3))
    t += reveal
    idx += 1
    rationale_start = t
    cues.append(_mk(scene_id, idx, "rationale", t, total, str(f["rationale"]), "rationale", 4))
    schedule = PracticeRevealSchedule(
        prompt_start_ms=prompt_start,
        pause_start_ms=pause_start,
        pause_end_ms=reveal_start,
        reveal_start_ms=reveal_start,
        rationale_start_ms=rationale_start,
        rationale_end_ms=total,
    )
    return cues, schedule, warnings


# ---------------------------------------------------------------------------
# Captions
# ---------------------------------------------------------------------------


def _as_caption(value: CaptionSegment | Mapping[str, Any], idx: int, medium: str) -> CaptionSegment:
    if isinstance(value, CaptionSegment):
        cap = value
    elif isinstance(value, Mapping):
        cap = CaptionSegment.from_dict(value)
    else:
        raise TimelineCueError("caption must be a CaptionSegment or mapping")
    if not cap.segment_id:
        cap = replace(cap, segment_id=f"cap{idx:02d}")
    if not cap.medium and medium:
        cap = replace(cap, medium=medium)
    if not cap.spoken_numbers:
        nums = tuple(_DEVANAGARI_DIGIT_RE.findall(cap.text) + _ASCII_DIGIT_RE.findall(cap.text))
        if nums:
            cap = replace(cap, spoken_numbers=nums)
    return cap


def _overlap(a_start: int, a_end: int, b_start: int, b_end: int) -> int:
    return max(0, min(a_end, b_end) - max(a_start, b_start))


def _gap(a_start: int, a_end: int, b_start: int, b_end: int) -> int:
    if a_end <= b_start:
        return b_start - a_end
    if b_end <= a_start:
        return a_start - b_end
    return 0


def sync_captions_to_cues(
    cues: Sequence[CueEvent],
    captions: Sequence[CaptionSegment | Mapping[str, Any]],
    *,
    max_drift_ms: int = 250,
) -> tuple[tuple[CaptionSegment, ...], list[str]]:
    """Link each caption to the cue it overlaps most (or the nearest cue) and report drift.

    Drift is 0 when the caption overlaps its linked cue, except that a caption starting more
    than ``max_drift_ms`` before that cue (while still overlapping it) counts that lead as
    drift. Without overlap, drift is the gap between caption and nearest cue. Caption text is
    returned unchanged.
    """

    if max_drift_ms < 0:
        raise TimelineCueError("max_drift_ms must be non-negative")
    cue_list = list(cues)
    out: list[CaptionSegment] = []
    warnings: list[str] = []
    for idx, raw in enumerate(captions, start=1):
        cap = _as_caption(raw, idx, "")
        if cap.end_ms < cap.start_ms:
            warnings.append(f"caption {cap.segment_id}: end before start")
        if not cue_list:
            warnings.append(f"caption {cap.segment_id}: no cues to link")
            out.append(cap)
            continue
        best = max(
            cue_list,
            key=lambda c: (
                _overlap(cap.start_ms, cap.end_ms, c.start_ms, c.end_ms),
                -_gap(cap.start_ms, cap.end_ms, c.start_ms, c.end_ms),
                -abs(c.start_ms - cap.start_ms),
            ),
        )
        if _overlap(cap.start_ms, cap.end_ms, best.start_ms, best.end_ms) > 0:
            drift = max(0, best.start_ms - cap.start_ms)
        else:
            drift = _gap(cap.start_ms, cap.end_ms, best.start_ms, best.end_ms)
        if drift > max_drift_ms:
            warnings.append(
                f"caption {cap.segment_id}: drift {drift} ms from cue {best.cue_id} exceeds {max_drift_ms} ms"
            )
        out.append(replace(cap, cue_id=best.cue_id))
    return tuple(out), warnings


# ---------------------------------------------------------------------------
# Fingerprints
# ---------------------------------------------------------------------------


def _digest_or_hash(value: str) -> str:
    if value and _SHA256_RE.match(value):
        return value
    return sha256_json({"asset_digest": value or ""})


def _cue_payload(cue: CueEvent | Mapping[str, Any]) -> dict[str, Any]:
    if isinstance(cue, CueEvent):
        return cue.to_dict()
    if isinstance(cue, Mapping):
        return CueEvent.from_dict(cue).to_dict()
    raise TimelineCueError("cue must be a CueEvent or mapping")


def _scene_payload(scene_payload: Any) -> Any:
    if isinstance(scene_payload, PedagogyBeat):
        return scene_payload.to_dict()
    if hasattr(scene_payload, "to_dict") and not isinstance(scene_payload, Mapping):
        return scene_payload.to_dict()
    return scene_payload


def compute_chunk_fingerprint(
    scene_payload: Any,
    asset_digest: str,
    cues: Sequence[CueEvent | Mapping[str, Any]],
    renderer_id: str,
    renderer_config: Mapping[str, Any] | None,
    *,
    chunk_id: str | None = None,
) -> ChunkFingerprint:
    """Canonical Phase E fingerprints for one chunk.

    ``asset_digest`` is used verbatim when it is already a lowercase SHA-256 hex digest,
    otherwise it is hashed canonically (empty string included) so every digest is SHA-256.
    """

    payload = _scene_payload(scene_payload)
    if not renderer_id:
        raise TimelineCueError("renderer_id is required")
    if chunk_id is None:
        if isinstance(payload, Mapping):
            chunk_id = str(payload.get("chunk_id") or payload.get("scene_id") or payload.get("beat_id") or "chunk")
        else:
            chunk_id = "chunk"
    scene_digest = sha256_json(payload)
    asset = _digest_or_hash(asset_digest or "")
    cue_digest = sha256_json([_cue_payload(c) for c in cues])
    config = dict(renderer_config or {})
    renderer_digest = compute_renderer_fingerprint(renderer_id, config)
    config_digest = sha256_json(config)
    combined = sha256_json(
        {
            "chunk_id": chunk_id,
            "scene_digest": scene_digest,
            "asset_digest": asset,
            "cue_digest": cue_digest,
            "renderer_digest": renderer_digest,
            "config_digest": config_digest,
        }
    )
    return ChunkFingerprint(
        chunk_id=chunk_id,
        scene_digest=scene_digest,
        asset_digest=asset,
        cue_digest=cue_digest,
        renderer_digest=renderer_digest,
        config_digest=config_digest,
        combined_digest=combined,
    )


FingerprintLike = ChunkFingerprint | SceneTimeline | Mapping[str, Any]
FingerprintCollection = Mapping[str, Any] | Sequence[FingerprintLike]


def _as_fingerprint(value: FingerprintLike) -> ChunkFingerprint:
    if isinstance(value, ChunkFingerprint):
        return value
    if isinstance(value, SceneTimeline):
        return value.fingerprint
    if isinstance(value, Mapping):
        inner = value.get("fingerprint")
        if isinstance(inner, Mapping):
            return ChunkFingerprint.from_dict(inner)
        return ChunkFingerprint.from_dict(value)
    raise TimelineCueError("fingerprint must be a ChunkFingerprint, SceneTimeline or mapping")


def _fingerprint_map(values: FingerprintCollection) -> dict[str, ChunkFingerprint]:
    out: dict[str, ChunkFingerprint] = {}
    items: list[ChunkFingerprint] = []
    if isinstance(values, Mapping):
        if "combined_digest" in values and "chunk_id" in values:
            items.append(ChunkFingerprint.from_dict(values))
        else:
            for key, val in values.items():
                if isinstance(val, str):
                    items.append(ChunkFingerprint(str(key), "", "", "", "", "", val))
                    continue
                fp = _as_fingerprint(val)
                items.append(fp if fp.chunk_id else replace(fp, chunk_id=str(key)))
    else:
        items = [_as_fingerprint(v) for v in values]
    for fp in items:
        if not fp.chunk_id:
            raise TimelineCueError("fingerprint without chunk_id")
        if fp.chunk_id in out:
            raise TimelineCueError(f"duplicate chunk_id {fp.chunk_id!r}")
        out[fp.chunk_id] = fp
    return out


def diff_changed_chunks(
    previous_fingerprints: FingerprintCollection,
    current_fingerprints: FingerprintCollection,
) -> dict[str, list[str]]:
    """Classify chunks so only dirty ones are re-rendered.

    Returns ``{"added": [...], "changed": [...], "unchanged": [...], "removed": [...]}`` with
    sorted chunk ids. A chunk is ``changed`` when its ``combined_digest`` differs.
    """

    prev = _fingerprint_map(previous_fingerprints)
    curr = _fingerprint_map(current_fingerprints)
    added = sorted(k for k in curr if k not in prev)
    removed = sorted(k for k in prev if k not in curr)
    changed = sorted(k for k in curr if k in prev and curr[k].combined_digest != prev[k].combined_digest)
    unchanged = sorted(k for k in curr if k in prev and curr[k].combined_digest == prev[k].combined_digest)
    return {"added": added, "changed": changed, "unchanged": unchanged, "removed": removed}


# ---------------------------------------------------------------------------
# Timeline builders
# ---------------------------------------------------------------------------


def build_scene_timeline(
    beat: PedagogyBeat | Mapping[str, Any],
    *,
    audio_duration_ms: int,
    caption_segments: Sequence[CaptionSegment | Mapping[str, Any]] | None = None,
    asset_digest: str = "",
    renderer_id: str = DEFAULT_RENDERER_ID,
    renderer_config: Mapping[str, Any] | None = None,
    practice_pause_ms: int = 3000,
) -> SceneTimeline:
    """Build an editable progressive or practice timeline aligned to the audio duration."""

    total = _check_duration(audio_duration_ms)
    if practice_pause_ms < 0:
        raise TimelineCueError("practice_pause_ms must be non-negative")
    if not renderer_id:
        raise TimelineCueError("renderer_id is required")
    f = _beat_fields(beat)
    warnings: list[str] = []
    schedule: PracticeRevealSchedule | None = None
    cues: list[CueEvent]
    if f["is_practice"]:
        cues, schedule, practice_warnings = _practice_cues(f, total, practice_pause_ms)
        warnings.extend(practice_warnings)
    else:
        cues = _progressive_cues(f, total)

    hint_end = _semantic_hint_end_ms(f["semantic_cues"])
    if hint_end is not None and total - hint_end > MAX_ALLOWED_TRAILING_PADDING_MS:
        warnings.append(
            f"audio duration {total} ms exceeds planned semantic cue span {hint_end} ms by "
            f"{total - hint_end} ms (> {MAX_ALLOWED_TRAILING_PADDING_MS} ms): possible arbitrary trailing padding"
        )

    captions: tuple[CaptionSegment, ...] = ()
    if caption_segments:
        medium = str(f["medium"])
        normalised = [_as_caption(c, i, medium) for i, c in enumerate(caption_segments, start=1)]
        captions, cap_warnings = sync_captions_to_cues(cues, list(normalised))
        warnings.extend(cap_warnings)

    fingerprint = compute_chunk_fingerprint(
        f["payload"], asset_digest, cues, renderer_id, renderer_config, chunk_id=str(f["chunk_id"])
    )
    timeline = SceneTimeline(
        scene_id=str(f["scene_id"]),
        beat_id=str(f["beat_id"]),
        subject=str(f["subject"]),
        medium=str(f["medium"]),
        total_duration_ms=total,
        cues=tuple(cues),
        captions=captions,
        practice_schedule=schedule,
        renderer_id=renderer_id,
        fallback_used=False,
        fingerprint=fingerprint,
        warnings=tuple(warnings),
    )
    issues = [i for i in validate_scene_timeline(timeline) if i not in warnings]
    return replace(timeline, warnings=tuple(warnings + issues))


def build_legacy_fallback_timeline(
    beat: PedagogyBeat | Mapping[str, Any],
    *,
    audio_duration_ms: int,
    asset_digest: str = "",
    renderer_config: Mapping[str, Any] | None = None,
) -> SceneTimeline:
    """Compatible fallback: one static legacy cue spanning the whole audio duration."""

    total = _check_duration(audio_duration_ms)
    f = _beat_fields(beat)
    cue = _mk(
        str(f["scene_id"]), 1, "legacy_static", 0, total, str(f["title"] or f["text"]), "full_frame", 0,
        editable=False, fallback_reason="rich animation disabled or unavailable",
    )
    fingerprint = compute_chunk_fingerprint(
        f["payload"], asset_digest, [cue], DEFAULT_RENDERER_ID, renderer_config, chunk_id=str(f["chunk_id"])
    )
    return SceneTimeline(
        scene_id=str(f["scene_id"]),
        beat_id=str(f["beat_id"]),
        subject=str(f["subject"]),
        medium=str(f["medium"]),
        total_duration_ms=total,
        cues=(cue,),
        captions=(),
        practice_schedule=None,
        renderer_id=DEFAULT_RENDERER_ID,
        fallback_used=True,
        fingerprint=fingerprint,
        warnings=("legacy static fallback timeline; rich cues disabled",),
    )


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def validate_scene_timeline(timeline: SceneTimeline) -> list[str]:
    """Return timeline problems (empty list means valid)."""

    issues: list[str] = []
    total = timeline.total_duration_ms
    if total <= 0:
        issues.append("total_duration_ms must be positive")
    if not timeline.cues:
        issues.append("timeline has no cues")
    seen: set[str] = set()
    prev_end: int | None = None
    for cue in timeline.cues:
        if cue.kind not in CUE_KINDS:
            issues.append(f"cue {cue.cue_id}: unknown kind {cue.kind!r}")
        if cue.cue_id in seen:
            issues.append(f"duplicate cue_id {cue.cue_id}")
        seen.add(cue.cue_id)
        if cue.start_ms < 0:
            issues.append(f"cue {cue.cue_id}: negative start")
        if cue.end_ms <= cue.start_ms:
            issues.append(f"cue {cue.cue_id}: end_ms must be after start_ms")
        if cue.end_ms > total or cue.start_ms > total:
            issues.append(f"cue {cue.cue_id}: out of bounds (> total_duration_ms {total})")
        if prev_end is not None:
            if cue.start_ms < prev_end:
                issues.append(f"cue {cue.cue_id}: overlaps or is out of order")
            elif cue.start_ms > prev_end:
                issues.append(f"cue {cue.cue_id}: gap of {cue.start_ms - prev_end} ms before cue")
        prev_end = cue.end_ms if prev_end is None else max(prev_end, cue.end_ms)
        min_dwell = MIN_DWELL_MS.get(cue.kind, 0)
        if 0 < cue.duration_ms < min_dwell:
            issues.append(f"cue {cue.cue_id}: dwell {cue.duration_ms} ms below readable minimum {min_dwell} ms")
    if timeline.cues:
        first = timeline.cues[0]
        if first.start_ms != 0:
            issues.append(f"timeline starts at {first.start_ms} ms instead of 0")
        last_end = max(c.end_ms for c in timeline.cues)
        if total - last_end > MAX_ALLOWED_TRAILING_PADDING_MS:
            issues.append(
                f"arbitrary trailing padding: {total - last_end} ms after last cue (> {MAX_ALLOWED_TRAILING_PADDING_MS} ms)"
            )

    kinds = [c.kind for c in timeline.cues]
    if timeline.fallback_used and kinds != ["legacy_static"]:
        issues.append("fallback timeline must contain exactly one legacy_static cue")
    if not timeline.fallback_used and "legacy_static" in kinds:
        issues.append("legacy_static cue present but fallback_used is False")

    practice_kinds = {"practice_prompt", "practice_pause", "answer_reveal", "rationale"}
    if timeline.practice_schedule is not None:
        issues.extend(timeline.practice_schedule.validate())
        seq = [k for k in kinds if k in practice_kinds]
        if seq != ["practice_prompt", "practice_pause", "answer_reveal", "rationale"]:
            issues.append("practice cues must appear in order prompt -> pause -> reveal -> rationale")
        by_kind = {c.kind: c for c in timeline.cues}
        s = timeline.practice_schedule
        expected = {
            "practice_prompt": s.prompt_start_ms,
            "practice_pause": s.pause_start_ms,
            "answer_reveal": s.reveal_start_ms,
            "rationale": s.rationale_start_ms,
        }
        for kind, start in expected.items():
            if kind in by_kind and by_kind[kind].start_ms != start:
                issues.append(f"{kind} cue start does not match practice schedule")
        if "rationale" in by_kind and by_kind["rationale"].end_ms != s.rationale_end_ms:
            issues.append("rationale cue end does not match practice schedule")
    elif practice_kinds & set(kinds):
        issues.append("practice cues present without a practice schedule")

    cue_ids = {c.cue_id for c in timeline.cues}
    for cap in timeline.captions:
        if cap.end_ms < cap.start_ms:
            issues.append(f"caption {cap.segment_id}: end before start")
        if cap.start_ms < 0 or cap.end_ms > total + MAX_ALLOWED_TRAILING_PADDING_MS:
            issues.append(f"caption {cap.segment_id}: out of bounds")
        if cap.cue_id is not None and cap.cue_id not in cue_ids:
            issues.append(f"caption {cap.segment_id}: linked to unknown cue {cap.cue_id}")

    fp = timeline.fingerprint
    for name in ("scene_digest", "asset_digest", "cue_digest", "renderer_digest", "config_digest", "combined_digest"):
        if not _SHA256_RE.match(getattr(fp, name)):
            issues.append(f"fingerprint {name} is not a valid SHA-256 hex digest")
    if not fp.chunk_id:
        issues.append("fingerprint chunk_id is empty")
    if _SHA256_RE.match(fp.cue_digest) and sha256_json([c.to_dict() for c in timeline.cues]) != fp.cue_digest:
        issues.append("fingerprint cue_digest does not match current cues (stale after edit)")
    return issues


__all__ = [
    "CUE_KINDS",
    "DEFAULT_RENDERER_ID",
    "MAX_ALLOWED_TRAILING_PADDING_MS",
    "MIN_DWELL_MS",
    "MIN_PRACTICE_PAUSE_MS",
    "TIMELINE_SCHEMA_VERSION",
    "CaptionSegment",
    "ChunkFingerprint",
    "CueEvent",
    "CueKind",
    "PracticeRevealSchedule",
    "SceneTimeline",
    "TimelineCueError",
    "build_legacy_fallback_timeline",
    "build_scene_timeline",
    "compute_chunk_fingerprint",
    "diff_changed_chunks",
    "sync_captions_to_cues",
    "validate_scene_timeline",
]
