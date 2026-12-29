"""Sprint 16 (Phase D, Package D1): deterministic renderer comparison and evidence harness.

Compares the existing Pillow + FFmpeg renderer (mandatory baseline and fallback) with the
candidate stacks named in `docs/vlp-2.0/10-technology-evaluation.md` and the Phase A PoC plan
on identical representative scenes: licence, Windows/Linux CPU support, Devanagari, timings,
incremental chunk rendering and legacy fallback.

Honesty rules (D6 gate):

* Availability is probed on the current machine (`shutil.which` / `importlib.util.find_spec`).
* A candidate that needs separate D6 approval (HyperFrames, Manim) is never measured unless the
  caller explicitly records `d6_approved=True`; it is reported as
  `unavailable_unapproved_dependency` (or `unavailable_binary_missing` when it is also not
  installed). Timings are never fabricated: unavailable candidates carry `elapsed_ms=None`.
* Available candidates run a real, lightweight local dry run (layout planning, deterministic
  frame / filtergraph command plan, plus a real Devanagari shaping/drawtext smoke check). No
  video is encoded, so `elapsed_ms` is a *planning + text smoke* time, not a render time.
* `recommended_default` stays `pillow_ffmpeg` unless an approved candidate beats it with
  explicit real render evidence supplied by the caller (`probe_overrides[cid]["evidence"]`).

Pure standard library plus existing repo modules; no new dependencies and no cloud services.
The owner selects the approach from the evidence; this module never changes production defaults.
"""

from __future__ import annotations

import importlib.util
import platform
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from vlp.lessons.contextual_layouts import LAYOUT_FAMILIES, build_contextual_layout
from vlp.util import sha256_json
from vlp.visuals.visual_assets import MEDIUM_TO_SHORT, normalize_medium

RENDERER_BENCHMARK_SCHEMA_VERSION = 1

BASELINE_RENDERER = "pillow_ffmpeg"
AVAILABILITY_STATES: tuple[str, ...] = (
    "available",
    "unavailable_binary_missing",
    "unavailable_unapproved_dependency",
)
CANDIDATE_IDS: tuple[str, ...] = ("pillow_ffmpeg", "ffmpeg_filtergraph", "hyperframes", "manim")

#: Devanagari conjunct stress string used for the real text smoke check.
DEVANAGARI_STRESS_TEXT = "क्षेत्रफळ विद्यार्थी प्रामाणिकपणे स्वच्छंद त्र्यंबक"

#: Approved render evidence must show render time within this multiple of the baseline
#: (PoC exit criterion: <= 2x render time vs Version A).
MAX_RENDER_TIME_RATIO = 2.0


class RendererBenchmarkError(ValueError):
    """Raised for malformed benchmark inputs."""


# ---------------------------------------------------------------------------
# Data contracts
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RendererCandidate:
    """One renderer stack under comparison."""

    candidate_id: str
    display_name: str
    licence: str
    requires_d6_approval: bool
    supports_windows_cpu: bool
    supports_linux_cpu: bool
    supports_devanagari: bool
    supports_incremental_chunks: bool
    supports_legacy_fallback: bool
    binary_or_module_probe: str
    notes: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "display_name": self.display_name,
            "licence": self.licence,
            "requires_d6_approval": self.requires_d6_approval,
            "supports_windows_cpu": self.supports_windows_cpu,
            "supports_linux_cpu": self.supports_linux_cpu,
            "supports_devanagari": self.supports_devanagari,
            "supports_incremental_chunks": self.supports_incremental_chunks,
            "supports_legacy_fallback": self.supports_legacy_fallback,
            "binary_or_module_probe": self.binary_or_module_probe,
            "notes": self.notes,
        }


DEFAULT_CANDIDATES: tuple[RendererCandidate, ...] = (
    RendererCandidate(
        candidate_id="pillow_ffmpeg",
        display_name="Existing Pillow + HarfBuzz renderer with FFmpeg encode",
        licence="VLP project (MIT); Pillow HPND-style; FFmpeg LGPL/GPL depending on build",
        requires_d6_approval=False,
        supports_windows_cpu=True,
        supports_linux_cpu=True,
        supports_devanagari=True,
        supports_incremental_chunks=True,
        supports_legacy_fallback=True,
        binary_or_module_probe="module:PIL+binary:ffmpeg",
        notes="Mandatory baseline and fallback; proven Devanagari shaping; chunk cache in chunks.py.",
    ),
    RendererCandidate(
        candidate_id="ffmpeg_filtergraph",
        display_name="FFmpeg filtergraph motion (xfade / overlay / drawbox) on pre-rendered layers",
        licence="FFmpeg LGPL/GPL depending on build (system FFmpeg)",
        requires_d6_approval=False,
        supports_windows_cpu=True,
        supports_linux_cpu=True,
        supports_devanagari=False,
        supports_incremental_chunks=True,
        supports_legacy_fallback=True,
        binary_or_module_probe="binary:ffmpeg",
        notes=(
            "Zero new Python deps. drawtext has no complex-script shaping, so Devanagari layers "
            "must stay pre-rendered by Pillow."
        ),
    ),
    RendererCandidate(
        candidate_id="hyperframes",
        display_name="HyperFrames HTML/CSS/browser timeline adapter",
        licence="Apache-2.0 (upstream LICENSE; pinned release unverified)",
        requires_d6_approval=True,
        supports_windows_cpu=True,
        supports_linux_cpu=True,
        supports_devanagari=False,
        supports_incremental_chunks=False,
        supports_legacy_fallback=True,
        binary_or_module_probe="binary:hyperframes",
        notes="PoC candidate only; needs Node/browser runtime; Devanagari shaping and chunk integration unverified.",
    ),
    RendererCandidate(
        candidate_id="manim",
        display_name="Manim Community Edition math motion clips",
        licence="MIT",
        requires_d6_approval=True,
        supports_windows_cpu=True,
        supports_linux_cpu=True,
        supports_devanagari=False,
        supports_incremental_chunks=False,
        supports_legacy_fallback=True,
        binary_or_module_probe="module:manim",
        notes="Optional PoC for selected maths motion; needs Cairo/Pango; heavier deps; Devanagari via Pango untested.",
    ),
)


@dataclass(frozen=True)
class SceneBenchmarkCase:
    """One representative scene rendered identically by every candidate."""

    scene_id: str
    subject: str
    medium: str
    title: str
    has_devanagari: bool
    has_svg_diagram: bool
    has_practice_reveal: bool
    duration_ms: int
    layout_family: str

    def __post_init__(self) -> None:
        if not self.scene_id:
            raise RendererBenchmarkError("scene_id is required")
        if self.medium not in ("mr", "en", "hi"):
            raise RendererBenchmarkError(f"unsupported medium {self.medium!r} for {self.scene_id}")
        if self.duration_ms <= 0:
            raise RendererBenchmarkError(f"duration_ms must be positive for {self.scene_id}")
        if self.layout_family not in LAYOUT_FAMILIES:
            raise RendererBenchmarkError(f"unknown layout_family {self.layout_family!r} for {self.scene_id}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "scene_id": self.scene_id,
            "subject": self.subject,
            "medium": self.medium,
            "title": self.title,
            "has_devanagari": self.has_devanagari,
            "has_svg_diagram": self.has_svg_diagram,
            "has_practice_reveal": self.has_practice_reveal,
            "duration_ms": self.duration_ms,
            "layout_family": self.layout_family,
        }


def build_default_benchmark_cases() -> tuple[SceneBenchmarkCase, ...]:
    """Identical representative scenes: numeric, non-numeric, Marathi, English, IQ, science."""

    return (
        SceneBenchmarkCase(
            scene_id="num-place-value-mr",
            subject="mathematics",
            medium="mr",
            title="स्थानिक किंमत: ३४५ = ३०० + ४० + ५",
            has_devanagari=True,
            has_svg_diagram=True,
            has_practice_reveal=False,
            duration_ms=12000,
            layout_family="worked_example_steps",
        ),
        SceneBenchmarkCase(
            scene_id="nonnum-marathi-poem",
            subject="marathi_poetry",
            medium="mr",
            title="कवितेतील शब्दार्थ आणि भाव",
            has_devanagari=True,
            has_svg_diagram=False,
            has_practice_reveal=False,
            duration_ms=10000,
            layout_family="text_only_focus",
        ),
        SceneBenchmarkCase(
            scene_id="nonnum-english-vocab",
            subject="english",
            medium="en",
            title="Big and large mean the same",
            has_devanagari=False,
            has_svg_diagram=False,
            has_practice_reveal=False,
            duration_ms=8000,
            layout_family="comparison_table",
        ),
        SceneBenchmarkCase(
            scene_id="iq-pattern-mr",
            subject="iq",
            medium="mr",
            title="पुढील संख्या कोणती? २, ४, ६, ?",
            has_devanagari=True,
            has_svg_diagram=True,
            has_practice_reveal=True,
            duration_ms=14000,
            layout_family="practice_mcq",
        ),
        SceneBenchmarkCase(
            scene_id="science-cycle-hi",
            subject="science",
            medium="hi",
            title="जल चक्र के चरण",
            has_devanagari=True,
            has_svg_diagram=True,
            has_practice_reveal=False,
            duration_ms=12000,
            layout_family="diagram_focus",
        ),
        SceneBenchmarkCase(
            scene_id="numeric-english-steps",
            subject="mathematics",
            medium="en",
            title="Add 47 and 28 with carrying",
            has_devanagari=False,
            has_svg_diagram=True,
            has_practice_reveal=False,
            duration_ms=11000,
            layout_family="worked_example_steps",
        ),
    )


@dataclass(frozen=True)
class CandidateMeasurement:
    """One candidate measured (or honestly not measured) on one scene."""

    candidate_id: str
    scene_id: str
    availability: str
    elapsed_ms: float | None
    devanagari_ok: bool | None
    incremental_chunk_ok: bool
    fallback_available: bool
    renderer_fingerprint: str
    notes: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if self.availability not in AVAILABILITY_STATES:
            raise RendererBenchmarkError(f"unknown availability {self.availability!r}")
        if self.availability != "available" and self.elapsed_ms is not None:
            raise RendererBenchmarkError("unavailable candidates must not carry a timing")

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "scene_id": self.scene_id,
            "availability": self.availability,
            "elapsed_ms": self.elapsed_ms,
            "devanagari_ok": self.devanagari_ok,
            "incremental_chunk_ok": self.incremental_chunk_ok,
            "fallback_available": self.fallback_available,
            "renderer_fingerprint": self.renderer_fingerprint,
            "notes": list(self.notes),
        }


@dataclass(frozen=True)
class RendererComparisonReport:
    """Evidence report for the owner's D1 decision; changes no production default."""

    candidates: tuple[RendererCandidate, ...]
    cases: tuple[SceneBenchmarkCase, ...]
    measurements: tuple[CandidateMeasurement, ...]
    recommended_default: str
    d6_pending_candidates: tuple[str, ...]
    config_digest: str
    warnings: tuple[str, ...] = field(default_factory=tuple)
    schema_version: int = RENDERER_BENCHMARK_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "candidates": [c.to_dict() for c in self.candidates],
            "cases": [c.to_dict() for c in self.cases],
            "measurements": [m.to_dict() for m in self.measurements],
            "recommended_default": self.recommended_default,
            "d6_pending_candidates": list(self.d6_pending_candidates),
            "config_digest": self.config_digest,
            "warnings": list(self.warnings),
        }


# ---------------------------------------------------------------------------
# Fingerprints
# ---------------------------------------------------------------------------


def compute_renderer_fingerprint(candidate_id: str, config: Mapping[str, Any] | None) -> str:
    """Canonical SHA-256 over renderer id and its configuration (Phase E handoff digest)."""

    if not candidate_id:
        raise RendererBenchmarkError("candidate_id is required")
    return sha256_json({"renderer_id": str(candidate_id), "config": dict(config or {})})


# ---------------------------------------------------------------------------
# Honest probing
# ---------------------------------------------------------------------------


def _probe_token(token: str) -> bool:
    kind, _, name = token.partition(":")
    if kind == "binary":
        return shutil.which(name) is not None
    if kind == "module":
        try:
            return importlib.util.find_spec(name) is not None
        except (ImportError, ValueError):
            return False
    raise RendererBenchmarkError(f"unknown probe token {token!r}")


def probe_candidate_installed(candidate: RendererCandidate) -> bool:
    """Real machine probe: every `+`-joined probe token must be present."""

    return all(_probe_token(tok) for tok in candidate.binary_or_module_probe.split("+") if tok)


def _find_devanagari_font() -> Path | None:
    roots = [Path(__file__).resolve().parent.parent / "assets" / "fonts",
             Path("/usr/share/fonts"), Path("/usr/local/share/fonts"), Path("C:/Windows/Fonts")]
    for root in roots:
        if not root.is_dir():
            continue
        for pattern in ("*Devanagari*.ttf", "*Devanagari*.otf", "Nirmala*.ttf", "mangal*.ttf"):
            for hit in sorted(root.rglob(pattern)):
                return hit
    return None


def _pillow_devanagari_smoke() -> tuple[bool | None, str]:
    """Exercise the same shaping backend used in production."""
    from PIL import Image

    from vlp.render.text import Font, RenderReport, ShapingUnavailable, select_backend

    font_file = _find_devanagari_font()
    if font_file is None:
        return None, "no Devanagari font found; shaping not checked"
    try:
        backend = select_backend()
    except ShapingUnavailable as exc:
        return None, str(exc)
    report = RenderReport()
    font = Font([str(font_file)], 48, backend, report)
    img = Image.new("RGB", (max(900, int(font.length(DEVANAGARI_STRESS_TEXT)) + 40), 120))
    font.draw(img, (10, 80), DEVANAGARI_STRESS_TEXT, (255, 255, 255))
    ok = img.getbbox() is not None and not report.missing_glyphs
    return ok, f"Pillow {backend} shaping smoke on {font_file.name}: usable={ok}"


def _ffmpeg_devanagari_smoke() -> tuple[bool | None, str]:
    """Run a real tiny ffmpeg drawtext render; drawtext does not shape complex scripts."""

    ffmpeg = shutil.which("ffmpeg")
    font_file = _find_devanagari_font()
    if ffmpeg is None or font_file is None:
        return None, "ffmpeg or Devanagari font missing; drawtext not checked"
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "smoke.png"
        text_file = Path(tmp) / "text.txt"
        text_file.write_text(DEVANAGARI_STRESS_TEXT, encoding="utf-8")
        shutil.copyfile(font_file, Path(tmp) / "font.ttf")
        vf = (
            "drawtext=fontfile=font.ttf:textfile=text.txt:fontsize=48:"
            "fontcolor=white:x=10:y=20"
        )
        cmd = [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "color=c=black:s=900x120:d=0.04",
            "-vf", vf,
            "-frames:v", "1", str(out),
        ]
        try:
            proc = subprocess.run(cmd, cwd=tmp, capture_output=True, timeout=30, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return None, f"ffmpeg drawtext smoke failed to run: {exc}"
        if proc.returncode != 0 or not out.exists():
            return False, "ffmpeg drawtext could not render the Devanagari stress string"
    return False, (
        "ffmpeg drawtext has no complex-script shaping (no conjunct/matra reordering); "
        "Devanagari must be pre-rendered by Pillow layers"
    )


def _dry_run_plan(candidate_id: str, case: SceneBenchmarkCase) -> dict[str, Any]:
    """Deterministic layout + frame/filtergraph command plan (no video encode)."""

    layout = build_contextual_layout(
        {
            "beat_id": case.scene_id,
            "title": case.title,
            "teaching_text": case.title,
            "visual_intent": "diagram" if case.has_svg_diagram else "structured_text",
        },
        subject=case.subject,
        medium=case.medium,
    )
    fps = 24
    frames = max(1, round(case.duration_ms * fps / 1000))
    plan: dict[str, Any] = {
        "layout_family": layout.layout_family,
        "frames": frames,
        "fps": fps,
    }
    if candidate_id == "ffmpeg_filtergraph":
        steps = 3 if case.has_practice_reveal else 2
        parts = [f"[0:v]split={steps}" + "".join(f"[s{i}]" for i in range(steps))]
        parts += [
            f"[s{i}]drawbox=x=48:y={80 + 120 * i}:w=600:h=100:color=yellow@0.4:t=4:enable='gte(t,{i * 2})'[h{i}]"
            for i in range(steps)
        ]
        plan["filtergraph"] = ";".join(parts)
    else:
        plan["frame_states"] = ["title", "reveal", "final"] if case.has_practice_reveal else ["title", "final"]
    return plan


DryRunFn = Callable[[RendererCandidate, SceneBenchmarkCase], Mapping[str, Any]]


def _measure_dry_run(
    candidate: RendererCandidate, case: SceneBenchmarkCase, dry_run_fn: DryRunFn | None
) -> tuple[float, str]:
    start = time.perf_counter()
    if dry_run_fn is not None:
        result = dict(dry_run_fn(candidate, case))
        label = "injected dry run"
    else:
        result = _dry_run_plan(candidate.candidate_id, case)
        label = "layout + deterministic plan dry run (no encode)"
    elapsed = (time.perf_counter() - start) * 1000.0
    return round(elapsed, 3), f"{label}; plan_digest={sha256_json(result)[:12]}"


# ---------------------------------------------------------------------------
# Comparison
# ---------------------------------------------------------------------------


def _as_case(value: SceneBenchmarkCase | Mapping[str, Any]) -> SceneBenchmarkCase:
    if isinstance(value, SceneBenchmarkCase):
        return value
    if isinstance(value, Mapping):
        full = normalize_medium(str(value.get("medium") or ""))
        medium = MEDIUM_TO_SHORT.get(full, full)
        return SceneBenchmarkCase(
            scene_id=str(value.get("scene_id") or ""),
            subject=str(value.get("subject") or ""),
            medium=medium,
            title=str(value.get("title") or ""),
            has_devanagari=bool(value.get("has_devanagari", medium in ("mr", "hi"))),
            has_svg_diagram=bool(value.get("has_svg_diagram", False)),
            has_practice_reveal=bool(value.get("has_practice_reveal", False)),
            duration_ms=int(value.get("duration_ms") or 0),
            layout_family=str(value.get("layout_family") or "concept_split"),
        )
    raise RendererBenchmarkError("case must be a SceneBenchmarkCase or mapping")


def _evidence_beats_baseline(
    candidate: RendererCandidate,
    evidence: Mapping[str, Any],
    baseline_evidence: Mapping[str, Any] | None,
) -> tuple[bool, str]:
    """Approved candidate wins only with real render evidence on the same scenes."""

    del candidate
    if evidence.get("kind") != "real_render":
        return False, "evidence is not a real render measurement"
    if not baseline_evidence or baseline_evidence.get("kind") != "real_render":
        return False, "no real baseline render evidence to compare against"
    try:
        cand_ms = float(evidence["render_ms"])
        base_ms = float(baseline_evidence["render_ms"])
    except (KeyError, TypeError, ValueError):
        return False, "render_ms missing from evidence"
    if not evidence.get("scenes_identical") or not evidence.get("quality_not_worse"):
        return False, "evidence lacks identical-scene or quality confirmation"
    if evidence.get("devanagari_ok") is not True or base_ms <= 0:
        return False, "Devanagari correctness not confirmed"
    if cand_ms > base_ms * MAX_RENDER_TIME_RATIO:
        return False, f"render time {cand_ms} ms exceeds {MAX_RENDER_TIME_RATIO}x baseline {base_ms} ms"
    if cand_ms >= base_ms and not evidence.get("quality_better"):
        return False, "not faster and not better quality than baseline"
    return True, f"real render evidence {cand_ms} ms vs baseline {base_ms} ms"


def run_renderer_comparison(
    cases: Sequence[SceneBenchmarkCase | Mapping[str, Any]] | None = None,
    candidates: Sequence[RendererCandidate] | None = None,
    probe_overrides: Mapping[str, Mapping[str, Any]] | None = None,
) -> RendererComparisonReport:
    """Compare candidates on identical scenes with honest machine probing.

    `probe_overrides[candidate_id]` may contain:

    * `installed`: bool - override the machine probe (tests / cross-platform planning).
    * `d6_approved`: bool - record an explicit owner D6 approval for that candidate.
    * `dry_run_fn`: callable `(candidate, case) -> mapping` - injected dry run.
    * `check_devanagari`: bool - run the real Devanagari smoke check (default True).
    * `evidence`: mapping with `kind="real_render"` etc. - real render evidence.
    * `config`: mapping - renderer configuration folded into the fingerprint.
    """

    overrides = {k: dict(v) for k, v in (probe_overrides or {}).items()}
    cand_list = tuple(candidates) if candidates is not None else DEFAULT_CANDIDATES
    if not cand_list:
        raise RendererBenchmarkError("at least one candidate is required")
    ids = [c.candidate_id for c in cand_list]
    if len(set(ids)) != len(ids):
        raise RendererBenchmarkError("duplicate candidate_id")
    case_list = tuple(_as_case(c) for c in cases) if cases is not None else build_default_benchmark_cases()
    if not case_list:
        raise RendererBenchmarkError("at least one benchmark case is required")
    scene_ids = [c.scene_id for c in case_list]
    if len(set(scene_ids)) != len(scene_ids):
        raise RendererBenchmarkError("duplicate scene_id")

    warnings: list[str] = []
    measurements: list[CandidateMeasurement] = []
    d6_pending: list[str] = []
    availability_by_candidate: dict[str, str] = {}
    host = platform.system() or "unknown"

    for cand in cand_list:
        ov = overrides.get(cand.candidate_id, {})
        installed = bool(ov["installed"]) if "installed" in ov else probe_candidate_installed(cand)
        approved = (not cand.requires_d6_approval) or bool(ov.get("d6_approved", False))
        if cand.requires_d6_approval and not approved:
            d6_pending.append(cand.candidate_id)
        fingerprint = compute_renderer_fingerprint(cand.candidate_id, dict(ov.get("config") or {}))

        base_notes: list[str] = []
        if not installed:
            availability = "unavailable_binary_missing"
            base_notes.append(f"probe {cand.binary_or_module_probe!r} not found")
            if cand.requires_d6_approval and not approved:
                base_notes.append("also pending separate D6 approval")
        elif not approved:
            availability = "unavailable_unapproved_dependency"
            base_notes.append("installed but pending separate D6 approval; not measured")
        else:
            availability = "available"
            if cand.requires_d6_approval:
                base_notes.append("measured under explicit D6 approval recorded by caller")
        availability_by_candidate[cand.candidate_id] = availability

        deva: bool | None = None
        if availability == "available" and bool(ov.get("check_devanagari", True)):
            if cand.candidate_id == BASELINE_RENDERER:
                deva, note = _pillow_devanagari_smoke()
                base_notes.append(note)
            elif cand.candidate_id == "ffmpeg_filtergraph":
                deva, note = _ffmpeg_devanagari_smoke()
                base_notes.append(note)
            else:
                base_notes.append("Devanagari not smoke-tested for this candidate")

        dry_run_fn = ov.get("dry_run_fn")
        for case in case_list:
            notes = list(base_notes)
            elapsed: float | None = None
            if availability == "available":
                elapsed, note = _measure_dry_run(cand, case, dry_run_fn)
                notes.append(note)
            if not case.has_devanagari:
                notes.append("scene has no Devanagari")
            measurements.append(
                CandidateMeasurement(
                    candidate_id=cand.candidate_id,
                    scene_id=case.scene_id,
                    availability=availability,
                    elapsed_ms=elapsed,
                    devanagari_ok=deva if case.has_devanagari else None,
                    incremental_chunk_ok=availability == "available" and cand.supports_incremental_chunks,
                    fallback_available=cand.supports_legacy_fallback,
                    renderer_fingerprint=fingerprint,
                    notes=tuple(notes),
                )
            )

    if availability_by_candidate.get(BASELINE_RENDERER) == "unavailable_binary_missing":
        measurements = [replace(m, fallback_available=False) for m in measurements]
        warnings.append("baseline pillow_ffmpeg probe failed; legacy fallback unavailable on this machine")

    recommended = BASELINE_RENDERER
    baseline_evidence = overrides.get(BASELINE_RENDERER, {}).get("evidence")
    for cand in cand_list:
        if cand.candidate_id == BASELINE_RENDERER:
            continue
        evidence = overrides.get(cand.candidate_id, {}).get("evidence")
        if availability_by_candidate[cand.candidate_id] != "available":
            if evidence:
                warnings.append(f"{cand.candidate_id}: evidence ignored because candidate is not available")
            continue
        if not evidence:
            continue
        beats, why = _evidence_beats_baseline(cand, evidence, baseline_evidence)
        if beats and recommended == BASELINE_RENDERER:
            recommended = cand.candidate_id
            warnings.append(f"{cand.candidate_id} recommended on owner-supplied real evidence: {why}")
        elif not beats:
            warnings.append(f"{cand.candidate_id}: evidence does not beat baseline ({why})")

    for cid in d6_pending:
        warnings.append(f"{cid}: pending separate D6 approval; excluded from recommendation")
    if recommended == BASELINE_RENDERER:
        warnings.append("default remains pillow_ffmpeg (baseline and fallback) pending owner decision")
    warnings.append(f"timings are lightweight dry runs on {host}, not full video encode times; owner selects approach")

    config_digest = sha256_json(
        {
            "schema_version": RENDERER_BENCHMARK_SCHEMA_VERSION,
            "candidates": [c.to_dict() for c in cand_list],
            "cases": [c.to_dict() for c in case_list],
            "overrides": {
                cid: {
                    k: v
                    for k, v in sorted(ov.items())
                    if k in ("installed", "d6_approved", "check_devanagari", "config")
                }
                for cid, ov in sorted(overrides.items())
            },
        }
    )
    return RendererComparisonReport(
        candidates=cand_list,
        cases=case_list,
        measurements=tuple(measurements),
        recommended_default=recommended,
        d6_pending_candidates=tuple(d6_pending),
        config_digest=config_digest,
        warnings=tuple(warnings),
    )


__all__ = [
    "AVAILABILITY_STATES",
    "BASELINE_RENDERER",
    "CANDIDATE_IDS",
    "DEFAULT_CANDIDATES",
    "DEVANAGARI_STRESS_TEXT",
    "MAX_RENDER_TIME_RATIO",
    "RENDERER_BENCHMARK_SCHEMA_VERSION",
    "CandidateMeasurement",
    "RendererBenchmarkError",
    "RendererCandidate",
    "RendererComparisonReport",
    "SceneBenchmarkCase",
    "build_default_benchmark_cases",
    "compute_renderer_fingerprint",
    "probe_candidate_installed",
    "run_renderer_comparison",
]
