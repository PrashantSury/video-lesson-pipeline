"""Sprint 16 (Phase D, Package D4): end-to-end render / timeline / voice-QA orchestration.

Wires the Sprint 16 packages into one deterministic, local-only plan:

* D1 `renderer_benchmark.run_renderer_comparison` picks/verifies the renderer. The default is
  `pillow_ffmpeg`; a requested renderer that is unavailable, unapproved (D6) or unknown falls back
  cleanly to `pillow_ffmpeg` + the D2 `legacy_static` timeline, as does `force_fallback=True`.
* D2 `timeline_cues` builds each beat's timeline (taking the Sprint 15 frame
  `provenance_digest` as `asset_digest` when a visual plan is supplied) and computes the Phase E
  handoff `ChunkFingerprint`. `diff_changed_chunks` against previous fingerprints classifies every
  chunk as `miss_render`, `hit_cached`, `dirty_rerender` or `fallback_render`, proving
  changed-chunk-only re-rendering and resume.
* D3 `voice_sync_qa.evaluate_voiced_g1b` checks each chunk's voiced audio. Missing audio or missing
  caption/spoken evidence is `BLOCKED`; silent, corrupt or number-mismatched audio is `FAIL`.
  The lesson status is the worst chunk status, so silent/missing/failed audio can never pass.
* Resource use is measured with `time.perf_counter` and process peak working set.

The module plans and verifies; it does not encode video, synthesise voice, approve renderers or
qualify real content. Pure standard library plus existing repo modules.
"""

from __future__ import annotations

import time
import wave
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from vlp.audio.voice_sync_qa import VoicedG1bReport, evaluate_voiced_g1b
from vlp.lessons.pedagogy_plan import PedagogyBeat
from vlp.process_memory import peak_rss_kb
from vlp.util import sha256_file, sha256_json
from vlp.visuals.renderer_benchmark import (
    BASELINE_RENDERER,
    CANDIDATE_IDS,
    RendererComparisonReport,
    run_renderer_comparison,
)
from vlp.visuals.timeline_cues import (
    ChunkFingerprint,
    SceneTimeline,
    build_legacy_fallback_timeline,
    build_scene_timeline,
    diff_changed_chunks,
    validate_scene_timeline,
)

SPRINT16_PIPELINE_SCHEMA_VERSION = 1

CACHE_STATUSES: tuple[str, ...] = ("miss_render", "hit_cached", "dirty_rerender", "fallback_render")
QA_STATUSES: tuple[str, ...] = ("PASS", "FAIL", "BLOCKED")
FINGERPRINT_FIELDS: tuple[str, ...] = (
    "scene_digest", "asset_digest", "cue_digest", "renderer_digest", "config_digest", "combined_digest",
)
DEFAULT_SCENE_DURATION_MS = 8000
_QA_RANK = {"PASS": 0, "BLOCKED": 1, "FAIL": 2}


class RenderPipelineError(ValueError):
    """Raised when Sprint 16 D4 inputs are malformed."""


# ---------------------------------------------------------------------------
# Contracts
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ChunkRenderPlan:
    """One beat/chunk: timeline, voiced QA, renderer, cache decision and Phase E fingerprint."""

    chunk_id: str
    scene_id: str
    beat_id: str
    timeline: SceneTimeline
    voiced_qa: VoicedG1bReport
    renderer_id: str
    fallback_used: bool
    cache_status: str
    fingerprint: ChunkFingerprint
    resource_estimate_ms: float | None
    warnings: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if self.cache_status not in CACHE_STATUSES:
            raise RenderPipelineError(f"unknown cache_status {self.cache_status!r}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "scene_id": self.scene_id,
            "beat_id": self.beat_id,
            "timeline": self.timeline.to_dict(),
            "voiced_qa": self.voiced_qa.to_dict(),
            "renderer_id": self.renderer_id,
            "fallback_used": self.fallback_used,
            "cache_status": self.cache_status,
            "fingerprint": self.fingerprint.to_dict(),
            "resource_estimate_ms": self.resource_estimate_ms,
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class ResourceMeasurement:
    """Measured orchestration cost for one plan build (planning only, not video encode time)."""

    wall_time_ms: float
    peak_rss_kb: int | None
    chunk_count: int
    cached_chunk_count: int
    rerendered_chunk_count: int
    fallback_chunk_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "wall_time_ms": self.wall_time_ms,
            "peak_rss_kb": self.peak_rss_kb,
            "chunk_count": self.chunk_count,
            "cached_chunk_count": self.cached_chunk_count,
            "rerendered_chunk_count": self.rerendered_chunk_count,
            "fallback_chunk_count": self.fallback_chunk_count,
        }


@dataclass(frozen=True)
class LessonRenderPlan:
    """Lesson-level Sprint 16 plan handed off to Phase E."""

    lesson_id: str
    subject: str
    medium: str
    renderer_report: RendererComparisonReport
    chunks: tuple[ChunkRenderPlan, ...]
    chunk_diff: dict[str, list[str]]
    overall_audio_qa_status: str
    phase_e_fingerprints: dict[str, dict[str, Any]]
    resource_measurement: ResourceMeasurement
    provenance_digest: str
    warnings: tuple[str, ...] = field(default_factory=tuple)
    schema_version: int = SPRINT16_PIPELINE_SCHEMA_VERSION

    def cache_counts(self) -> dict[str, int]:
        counts = dict.fromkeys(CACHE_STATUSES, 0)
        for chunk in self.chunks:
            counts[chunk.cache_status] += 1
        return counts

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "lesson_id": self.lesson_id,
            "subject": self.subject,
            "medium": self.medium,
            "renderer_report": self.renderer_report.to_dict(),
            "chunks": [c.to_dict() for c in self.chunks],
            "chunk_diff": {k: list(v) for k, v in self.chunk_diff.items()},
            "cache_counts": self.cache_counts(),
            "overall_audio_qa_status": self.overall_audio_qa_status,
            "phase_e_fingerprints": {k: dict(v) for k, v in self.phase_e_fingerprints.items()},
            "resource_measurement": self.resource_measurement.to_dict(),
            "provenance_digest": self.provenance_digest,
            "warnings": list(self.warnings),
        }


# ---------------------------------------------------------------------------
# Input normalisation
# ---------------------------------------------------------------------------


def _beat_dict(beat: PedagogyBeat | Mapping[str, Any]) -> dict[str, Any]:
    if isinstance(beat, PedagogyBeat):
        return dict(beat.to_dict())
    if isinstance(beat, Mapping):
        return dict(beat)
    if hasattr(beat, "to_dict"):
        return dict(beat.to_dict())
    raise RenderPipelineError("each beat must be a PedagogyBeat or mapping")


def _lesson_parts(lesson_or_beats: Any) -> tuple[str, str, str, list[dict[str, Any]]]:
    lesson_id, subject, medium = "", "", ""
    raw: Any
    if isinstance(lesson_or_beats, Mapping):
        lesson_id = str(lesson_or_beats.get("lesson_id") or lesson_or_beats.get("id") or "")
        subject = str(lesson_or_beats.get("subject") or "")
        medium = str(lesson_or_beats.get("medium") or "")
        raw = lesson_or_beats.get("beats")
        if raw is None:
            raw = lesson_or_beats.get("scenes")
        if raw is None:
            raise RenderPipelineError("lesson mapping must contain 'beats'")
    elif hasattr(lesson_or_beats, "beats"):
        lesson_id = str(getattr(lesson_or_beats, "lesson_id", "") or getattr(lesson_or_beats, "plan_id", "") or "")
        subject = str(getattr(lesson_or_beats, "subject", "") or "")
        medium = str(getattr(lesson_or_beats, "medium", "") or "")
        raw = lesson_or_beats.beats
    elif isinstance(lesson_or_beats, Sequence) and not isinstance(lesson_or_beats, str | bytes):
        raw = lesson_or_beats
    else:
        raise RenderPipelineError("lesson_or_beats must be a lesson mapping/object or a sequence of beats")
    if isinstance(raw, str | bytes) or not isinstance(raw, Sequence):
        raise RenderPipelineError("beats must be a sequence")
    beats = [_beat_dict(b) for b in raw]
    if not beats:
        raise RenderPipelineError("lesson has no beats")
    if not subject:
        subject = str(beats[0].get("subject") or "")
    if not medium:
        medium = str(beats[0].get("medium") or "")
    if not lesson_id:
        lesson_id = "lesson-" + sha256_json(beats)[:12]
    return lesson_id, subject, medium, beats


def _visual_frames(visual_plan: Any) -> tuple[dict[str, dict[str, Any]], str]:
    if visual_plan is None:
        return {}, ""
    data = visual_plan.to_dict() if hasattr(visual_plan, "to_dict") else visual_plan
    if not isinstance(data, Mapping):
        raise RenderPipelineError("visual_plan must be a LessonVisualPlan or mapping")
    frames: dict[str, dict[str, Any]] = {}
    for frame in data.get("frames") or ():
        fd = frame.to_dict() if hasattr(frame, "to_dict") else dict(frame)
        bid = str(fd.get("beat_id") or "")
        if bid:
            frames[bid] = fd
    return frames, str(data.get("provenance_digest") or "")


def _track_for(audio_tracks: Mapping[str, Any] | None, keys: Sequence[str]) -> Any:
    if not audio_tracks:
        return None
    for key in keys:
        if key and key in audio_tracks:
            return audio_tracks[key]
    return None


def _track_dict(track: Any) -> dict[str, Any]:
    if track is None:
        return {}
    if isinstance(track, str | Path):
        return {"audio_path": str(track)}
    if isinstance(track, Mapping):
        return dict(track)
    if hasattr(track, "to_dict"):
        return dict(track.to_dict())
    raise RenderPipelineError("audio track must be a path, mapping or None")


def _wav_duration_ms(path: str | None) -> int | None:
    if not path:
        return None
    try:
        with wave.open(str(path), "rb") as handle:
            rate = handle.getframerate()
            frames = handle.getnframes()
    except Exception:
        return None
    if rate <= 0 or frames <= 0:
        return None
    return max(1, round(frames * 1000 / rate))


def _duration_ms(track: Mapping[str, Any], beat: Mapping[str, Any], audio_path: str | None) -> tuple[int, str]:
    explicit = track.get("audio_duration_ms")
    if isinstance(explicit, int) and not isinstance(explicit, bool) and explicit > 0:
        return explicit, "track"
    measured = _wav_duration_ms(audio_path)
    if measured:
        return measured, "wav"
    for key, factor in (("duration_ms", 1), ("audio_duration_ms", 1), ("duration_seconds", 1000)):
        value = beat.get(key)
        if isinstance(value, int | float) and not isinstance(value, bool) and value > 0:
            return max(1, round(value * factor)), "beat"
    return DEFAULT_SCENE_DURATION_MS, "default"


def _chunk_id(beat: Mapping[str, Any], index: int) -> str:
    return str(beat.get("chunk_id") or beat.get("scene_id") or beat.get("beat_id") or beat.get("id") or f"beat-{index:02d}")


# ---------------------------------------------------------------------------
# Renderer selection (D1)
# ---------------------------------------------------------------------------


def _select_renderer(
    report: RendererComparisonReport, requested: str | None, force_fallback: bool
) -> tuple[str, bool, list[str]]:
    warnings: list[str] = []
    availability: dict[str, str] = {}
    for m in report.measurements:
        availability.setdefault(m.candidate_id, m.availability)
    want = requested or BASELINE_RENDERER
    if force_fallback:
        warnings.append("force_fallback=True: using pillow_ffmpeg with the legacy_static timeline")
        return BASELINE_RENDERER, True, warnings
    if want == BASELINE_RENDERER:
        if availability.get(BASELINE_RENDERER, "available") != "available":
            warnings.append("baseline pillow_ffmpeg probe failed on this machine; plan kept on pillow_ffmpeg baseline")
        return BASELINE_RENDERER, False, warnings
    state = availability.get(want)
    if state == "available":
        return want, False, warnings
    reason = state or "unknown renderer"
    warnings.append(f"requested renderer {want!r} is not usable ({reason}); fell back to pillow_ffmpeg legacy timeline")
    return BASELINE_RENDERER, True, warnings


def _renderer_estimate(report: RendererComparisonReport, renderer_id: str) -> float | None:
    values = [
        m.elapsed_ms for m in report.measurements
        if m.candidate_id == renderer_id and m.availability == "available" and m.elapsed_ms is not None
    ]
    if not values:
        return None
    return round(sum(values) / len(values), 3)


# ---------------------------------------------------------------------------
# Core builder
# ---------------------------------------------------------------------------


def _previous_map(previous: Any) -> Any:
    if previous is None:
        return None
    if isinstance(previous, LessonRenderPlan):
        return previous.phase_e_fingerprints
    return previous


def build_lesson_render_plan(
    lesson_or_beats: Any,
    *,
    audio_tracks: Mapping[str, Any] | None = None,
    visual_plan: Any = None,
    previous_fingerprints: Any = None,
    renderer_id: str | None = None,
    renderer_config: Mapping[str, Any] | None = None,
    force_fallback: bool = False,
    probe_overrides: Mapping[str, Mapping[str, Any]] | None = None,
) -> LessonRenderPlan:
    """Build the deterministic Sprint 16 D4 lesson render plan (D1 + D2 + D3).

    `audio_tracks` maps chunk/beat/scene id to a WAV path or a mapping with `audio_path`,
    `spoken_text`, `displayed_text`, `caption_cues`, `semantic_cues`, `key_terms`,
    `practice_expected`, `transcript_source` and optional `audio_duration_ms`.
    """

    start = time.perf_counter()
    lesson_id, subject, medium, beats = _lesson_parts(lesson_or_beats)
    frames, visual_digest = _visual_frames(visual_plan)
    renderer_report = run_renderer_comparison(probe_overrides=probe_overrides)
    chosen_renderer, fallback_used, warnings = _select_renderer(renderer_report, renderer_id, force_fallback)
    if renderer_id and renderer_id not in CANDIDATE_IDS and not fallback_used:
        warnings.append(f"renderer {renderer_id!r} is not a known candidate")
    estimate = _renderer_estimate(renderer_report, chosen_renderer)
    config = dict(renderer_config or {})

    timelines: list[SceneTimeline] = []
    qa_reports: list[VoicedG1bReport] = []
    chunk_warnings: list[list[str]] = []
    ids: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for index, beat in enumerate(beats, start=1):
        b = dict(beat)
        b.setdefault("subject", subject)
        b.setdefault("medium", medium)
        beat_id = str(b.get("beat_id") or b.get("id") or f"beat-{index:02d}")
        chunk_id = _chunk_id(b, index)
        if chunk_id in seen:
            raise RenderPipelineError(f"duplicate chunk_id {chunk_id!r}")
        seen.add(chunk_id)
        b["chunk_id"] = chunk_id
        warn: list[str] = []

        frame = frames.get(beat_id)
        asset_digest = str(frame.get("provenance_digest") or "") if frame else ""
        if visual_plan is not None and frame is None:
            warn.append(f"no Sprint 15 visual frame for beat {beat_id!r}; asset_digest left empty")
        if frame is not None and frame.get("visual_slot_state") == "blocked_unverified_crop":
            warn.append(
                f"Sprint 15 visual slot blocked_unverified_crop ({frame.get('blocked_reason') or 'unverified crop'}); "
                "human crop verification still required"
            )

        track = _track_dict(_track_for(audio_tracks, (chunk_id, beat_id, str(b.get("scene_id") or ""))))
        audio_path = track.get("audio_path") or track.get("path")
        audio_path = str(audio_path) if audio_path else None
        duration, source = _duration_ms(track, b, audio_path)
        if source == "default":
            warn.append(f"no audio duration available; planned with default {DEFAULT_SCENE_DURATION_MS} ms")

        scene_config = dict(config)
        if audio_path:
            audio_file = Path(audio_path)
            scene_config["audio_sha256"] = sha256_file(audio_file) if audio_file.is_file() else "missing"
        captions = track.get("caption_cues")
        if fallback_used:
            timeline = build_legacy_fallback_timeline(
                b, audio_duration_ms=duration, asset_digest=asset_digest, renderer_config=scene_config
            )
        else:
            timeline = build_scene_timeline(
                b,
                audio_duration_ms=duration,
                caption_segments=captions if captions else None,
                asset_digest=asset_digest,
                renderer_id=chosen_renderer,
                renderer_config=scene_config,
            )
        warn.extend(w for w in timeline.warnings if w not in warn)

        text = str(b.get("teaching_text") or b.get("q") or b.get("question") or b.get("title") or "")
        spoken = track.get("spoken_text")
        displayed = track.get("displayed_text", text or None)
        is_practice = (
            str(b.get("stage") or "").strip().casefold() == "practice"
            or str(b.get("role") or "").strip().casefold() in {"practice", "question", "assessment"}
            or bool(b.get("q") or b.get("question") or b.get("has_practice_reveal"))
        )
        qa = evaluate_voiced_g1b(
            audio_path,
            spoken_text=spoken,
            displayed_text=displayed,
            caption_cues=captions if captions else None,
            semantic_cues=track.get("semantic_cues"),
            key_terms=tuple(track.get("key_terms") or ()),
            practice_expected=bool(track.get("practice_expected", is_practice and bool(track.get("semantic_cues")))),
            transcript_source=track.get("transcript_source"),
            case_id=chunk_id,
            subject=timeline.subject,
        )
        timelines.append(timeline)
        qa_reports.append(qa)
        chunk_warnings.append(warn)
        ids.append((chunk_id, timeline.scene_id, beat_id))

    current = {ids[i][0]: timelines[i].fingerprint for i in range(len(timelines))}
    prev = _previous_map(previous_fingerprints)
    if prev is None:
        diff = {"added": sorted(current), "changed": [], "unchanged": [], "removed": []}
    else:
        diff = diff_changed_chunks(prev, current)

    chunks: list[ChunkRenderPlan] = []
    for i, (chunk_id, scene_id, beat_id) in enumerate(ids):
        if fallback_used:
            status = "fallback_render"
        elif prev is None or chunk_id in diff["added"]:
            status = "miss_render"
        elif chunk_id in diff["unchanged"]:
            status = "hit_cached"
        else:
            status = "dirty_rerender"
        chunks.append(
            ChunkRenderPlan(
                chunk_id=chunk_id,
                scene_id=scene_id,
                beat_id=beat_id,
                timeline=timelines[i],
                voiced_qa=qa_reports[i],
                renderer_id=chosen_renderer,
                fallback_used=fallback_used,
                cache_status=status,
                fingerprint=timelines[i].fingerprint,
                resource_estimate_ms=estimate,
                warnings=tuple(chunk_warnings[i]),
            )
        )

    statuses = [c.voiced_qa.status for c in chunks]
    for c in chunks:
        metrics = c.voiced_qa.audio_metrics
        if metrics is not None and metrics.is_silent and c.voiced_qa.status == "PASS":
            statuses[chunks.index(c)] = "FAIL"
    overall = max(statuses, key=lambda s: _QA_RANK.get(s, 2)) if statuses else "BLOCKED"
    if overall not in QA_STATUSES:
        overall = "FAIL"
    if overall != "PASS":
        warnings.append(f"voiced audio QA is {overall}; a teacher listening review and real voiced audio are required")
    if diff["removed"]:
        warnings.append(f"{len(diff['removed'])} previously rendered chunk(s) removed: {', '.join(diff['removed'])}")
    warnings.append("plan-level evidence only: no video encoded, teacher review of real outputs still required")

    phase_e = {c.chunk_id: c.fingerprint.to_dict() for c in chunks}
    wall_ms = round((time.perf_counter() - start) * 1000, 3)
    rss = _peak_rss_kb()
    cached = sum(1 for c in chunks if c.cache_status == "hit_cached")
    fallback_count = sum(1 for c in chunks if c.cache_status == "fallback_render")
    rerendered = sum(1 for c in chunks if c.cache_status in ("miss_render", "dirty_rerender", "fallback_render"))
    measurement = ResourceMeasurement(
        wall_time_ms=wall_ms,
        peak_rss_kb=rss,
        chunk_count=len(chunks),
        cached_chunk_count=cached,
        rerendered_chunk_count=rerendered,
        fallback_chunk_count=fallback_count,
    )
    provenance = sha256_json(
        {
            "schema_version": SPRINT16_PIPELINE_SCHEMA_VERSION,
            "lesson_id": lesson_id,
            "subject": subject,
            "medium": medium,
            "renderer_id": chosen_renderer,
            "fallback_used": fallback_used,
            "renderer_config_digest": renderer_report.config_digest,
            "visual_plan_provenance_digest": visual_digest,
            "chunks": [
                {
                    "chunk_id": c.chunk_id,
                    "combined_digest": c.fingerprint.combined_digest,
                    "cache_status": c.cache_status,
                    "voiced_qa_status": c.voiced_qa.status,
                    "voiced_qa_provenance": c.voiced_qa.provenance_digest,
                }
                for c in chunks
            ],
            "chunk_diff": diff,
            "overall_audio_qa_status": overall,
        }
    )
    return LessonRenderPlan(
        lesson_id=lesson_id,
        subject=subject,
        medium=medium,
        renderer_report=renderer_report,
        chunks=tuple(chunks),
        chunk_diff=diff,
        overall_audio_qa_status=overall,
        phase_e_fingerprints=phase_e,
        resource_measurement=measurement,
        provenance_digest=provenance,
        warnings=tuple(warnings),
    )


def _peak_rss_kb() -> int | None:
    try:
        return peak_rss_kb()
    except OSError:
        return None


# ---------------------------------------------------------------------------
# Validation, resume and fallback verification
# ---------------------------------------------------------------------------


def validate_lesson_render_plan(plan: LessonRenderPlan) -> list[str]:
    """Return plan problems (empty list means structurally valid; not an approval)."""

    issues: list[str] = []
    if not plan.chunks:
        issues.append("plan has no chunks")
    seen: set[str] = set()
    for c in plan.chunks:
        if c.chunk_id in seen:
            issues.append(f"duplicate chunk_id {c.chunk_id}")
        seen.add(c.chunk_id)
        for issue in validate_scene_timeline(c.timeline):
            issues.append(f"{c.chunk_id}: {issue}")
        if c.fingerprint != c.timeline.fingerprint:
            issues.append(f"{c.chunk_id}: chunk fingerprint differs from timeline fingerprint")
        if c.cache_status not in CACHE_STATUSES:
            issues.append(f"{c.chunk_id}: unknown cache_status {c.cache_status}")
        if c.fallback_used and not c.timeline.fallback_used:
            issues.append(f"{c.chunk_id}: fallback_used but timeline is not a legacy fallback")
        if c.fallback_used != (c.cache_status == "fallback_render"):
            issues.append(f"{c.chunk_id}: fallback_used and cache_status disagree")
        if c.voiced_qa.status not in QA_STATUSES:
            issues.append(f"{c.chunk_id}: unknown voiced QA status {c.voiced_qa.status}")
        if plan.phase_e_fingerprints.get(c.chunk_id) != c.fingerprint.to_dict():
            issues.append(f"{c.chunk_id}: phase_e_fingerprints entry missing or stale")
    worst = max((c.voiced_qa.status for c in plan.chunks), key=lambda s: _QA_RANK.get(s, 2), default="BLOCKED")
    if any(c.voiced_qa.audio_metrics is not None and c.voiced_qa.audio_metrics.is_silent for c in plan.chunks) \
            and plan.overall_audio_qa_status == "PASS":
        issues.append("silent chunk audio but overall status PASS")
    if plan.overall_audio_qa_status != worst:
        issues.append(f"overall_audio_qa_status {plan.overall_audio_qa_status} != worst chunk status {worst}")
    rm = plan.resource_measurement
    if rm.chunk_count != len(plan.chunks):
        issues.append("resource chunk_count mismatch")
    if rm.cached_chunk_count != sum(1 for c in plan.chunks if c.cache_status == "hit_cached"):
        issues.append("resource cached_chunk_count mismatch")
    if rm.fallback_chunk_count != sum(1 for c in plan.chunks if c.cache_status == "fallback_render"):
        issues.append("resource fallback_chunk_count mismatch")
    if rm.wall_time_ms < 0:
        issues.append("negative wall_time_ms")
    return issues


def resume_after_chunk_edit(
    previous_plan: LessonRenderPlan,
    edited_lesson_or_beats: Any,
    **kwargs: Any,
) -> LessonRenderPlan:
    """Rebuild after an edit, reusing previous fingerprints so only changed chunks are dirty."""

    if "previous_fingerprints" in kwargs:
        raise RenderPipelineError("resume_after_chunk_edit derives previous_fingerprints from previous_plan")
    return build_lesson_render_plan(
        edited_lesson_or_beats, previous_fingerprints=previous_plan.phase_e_fingerprints, **kwargs
    )


def verify_fallback_equivalence(lesson_or_beats: Any, **kwargs: Any) -> dict[str, Any]:
    """Compare the normal plan with the legacy-fallback plan for coverage and audio QA integrity."""

    kwargs.pop("force_fallback", None)
    normal = build_lesson_render_plan(lesson_or_beats, **kwargs)
    fallback = build_lesson_render_plan(lesson_or_beats, force_fallback=True, **kwargs)
    normal_ids = [(c.chunk_id, c.scene_id, c.beat_id) for c in normal.chunks]
    fallback_ids = [(c.chunk_id, c.scene_id, c.beat_id) for c in fallback.chunks]
    normal_qa = {c.chunk_id: c.voiced_qa.status for c in normal.chunks}
    fallback_qa = {c.chunk_id: c.voiced_qa.status for c in fallback.chunks}
    durations_equal = all(
        a.timeline.total_duration_ms == b.timeline.total_duration_ms
        for a, b in zip(normal.chunks, fallback.chunks, strict=False)
    )
    assets_equal = all(
        a.fingerprint.asset_digest == b.fingerprint.asset_digest
        for a, b in zip(normal.chunks, fallback.chunks, strict=False)
    )
    result = {
        "coverage_equal": normal_ids == fallback_ids,
        "chunk_count": len(normal.chunks),
        "durations_equal": durations_equal,
        "asset_digests_equal": assets_equal,
        "normal_audio_qa_status": normal.overall_audio_qa_status,
        "fallback_audio_qa_status": fallback.overall_audio_qa_status,
        "audio_qa_preserved": normal.overall_audio_qa_status == fallback.overall_audio_qa_status
        and normal_qa == fallback_qa,
        "fallback_all_legacy": all(
            c.fallback_used and [cue.kind for cue in c.timeline.cues] == ["legacy_static"]
            and c.renderer_id == BASELINE_RENDERER
            for c in fallback.chunks
        ),
        "normal_renderer_ids": sorted({c.renderer_id for c in normal.chunks}),
    }
    result["equivalent"] = bool(
        result["coverage_equal"] and durations_equal and assets_equal
        and result["audio_qa_preserved"] and result["fallback_all_legacy"]
    )
    return result


__all__ = [
    "CACHE_STATUSES",
    "DEFAULT_SCENE_DURATION_MS",
    "FINGERPRINT_FIELDS",
    "QA_STATUSES",
    "SPRINT16_PIPELINE_SCHEMA_VERSION",
    "ChunkRenderPlan",
    "LessonRenderPlan",
    "RenderPipelineError",
    "ResourceMeasurement",
    "build_lesson_render_plan",
    "resume_after_chunk_edit",
    "validate_lesson_render_plan",
    "verify_fallback_equivalence",
]
