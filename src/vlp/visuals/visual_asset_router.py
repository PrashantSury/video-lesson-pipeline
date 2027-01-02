"""Deterministic Visual Asset Selection router for syllabus-concept lessons (Priority 3).

For every slide of a lesson built by ``exam_lesson.build_syllabus_concept_lesson``, this router
decides which visual asset source teaches that slide, in a fixed priority order:

1. **Verified textbook crop** - only when a human already verified the crop and its reuse
   rights. The decision reuses ``visual_assets.classify_fallback`` (the same rule the asset
   trace uses) plus the rights/review status from
   ``visual_assets.asset_record_from_crop_metadata``. Unverified, stale, restricted or changed
   crops always fall back to a non-crop visual. The router never marks a crop verified and
   never attaches a crop file to a slide.
2. **Code-generated diagram** - for Mathematics / IQ / Science subjects when the teacher
   template supplies an explicit diagram spec (or a pedagogy_plan beat carries diagram
   semantics). The spec is validated by ``visual_diagrams.generate_diagram``; nothing is
   invented. Language / vocabulary subjects use the contextual card layouts from
   ``render/v2_layouts.py``.
3. **Contextual layout** - the existing strategy-driven card / callout layout.

Every slide gets a structured ``visual_asset_plan`` record (selected source, reason, fallback
action, candidates considered, deferred capabilities). Local-first, deterministic, zero new
dependencies, zero AI image generation.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from vlp.figures import image_mapping
from vlp.lessons.teaching_styles import DEFERRED_CAPABILITIES
from vlp.render.icons import ICON_KEYS, reading_focus, reading_icons, resolve_slide_icons
from vlp.visual_diagrams import DIAGRAM_KINDS, generate_diagram
from vlp.visual_diagrams.base import DiagramError
from vlp.visuals.visual_assets import VisualAssetError, asset_record_from_crop_metadata, classify_fallback

Record = dict[str, Any]

PLAN_SCHEMA_VERSION = 1
SOURCE_TEXTBOOK_CROP = "textbook_crop"
SOURCE_CODE_DIAGRAM = "code_diagram"
SOURCE_CONTEXTUAL_LAYOUT = "contextual_layout"
ASSET_SOURCES: tuple[str, ...] = (SOURCE_TEXTBOOK_CROP, SOURCE_CODE_DIAGRAM, SOURCE_CONTEXTUAL_LAYOUT)

LANGUAGE_SUBJECTS = frozenset({"marathi", "english", "hindi", "language"})

# Layout families in render/v2_layouts.py that draw ``visual_intent.diagram_spec``.
DIAGRAM_CAPABLE_FAMILIES = frozenset({"split_callout", "exam_trap_callout"})

# Honest deferred sources, aligned with teaching_styles.DEFERRED_CAPABILITIES.
DEFERRED_ASSET_SOURCES: dict[str, str] = {
    "reusable_asset_library": DEFERRED_CAPABILITIES["custom_characters"],
    "optional_image_ai": DEFERRED_CAPABILITIES["ai_illustrations"],
}

REUSABLE_ASSET_LIBRARY_STATUS: dict[str, Any] = {
    "status": "built_in_vector_icons",
    "icon_count": len(ICON_KEYS),
    "vector_icon_count": sum(not key.startswith("fluent_") for key in ICON_KEYS),
    "custom_characters": DEFERRED_CAPABILITIES["custom_characters"],
}

_PEDAGOGY_KIND_TO_DIAGRAM: dict[str, str] = {
    "number_array": "number_line",
    "pattern_grid": "iq_pattern_grid",
    "process_diagram": "science_cycle",
}


def normalize_subject_key(subject: str, language: str = "") -> str:
    subj = (subject or "").strip().lower()
    if not subj and language == "mr":
        return "marathi"
    if subj in {"maths", "math"}:
        return "mathematics"
    return subj


def is_language_subject(subject: str, language: str = "") -> bool:
    return normalize_subject_key(subject, language) in LANGUAGE_SUBJECTS


# --------------------------------------------------------------------------- crops


def _crop_candidates_for_slide(slide: Record, crops: Sequence[Any]) -> list[Record]:
    sid = str(slide.get("id") or "")
    section = str(slide.get("section_id") or slide.get("stage") or "")
    out: list[Record] = []
    for crop in crops:
        if not isinstance(crop, Mapping):
            continue
        wanted_slides: set[str] = set()
        wanted_sections: set[str] = set()
        for key in ("slide_ids", "slides"):
            vals = crop.get(key)
            if isinstance(vals, (list, tuple)):
                wanted_slides.update(str(v) for v in vals)
        for key in ("slide_id", "target"):
            if crop.get(key):
                wanted_slides.add(str(crop[key]))
        vals = crop.get("section_ids")
        if isinstance(vals, (list, tuple)):
            wanted_sections.update(str(v) for v in vals)
        if crop.get("section_id"):
            wanted_sections.add(str(crop["section_id"]))
        if not wanted_slides and not wanted_sections:
            if crop.get("applies_to_all") is True:
                out.append(dict(crop))
            continue
        if sid in wanted_slides or section in wanted_sections:
            out.append(dict(crop))
    # Automatically reuse a verified, permitted lesson crop on the hook slide when unassigned.
    if not out and (section.lower() == "hook" or str(slide.get("kind") or "").lower() == "hook"):
        for crop in crops:
            if isinstance(crop, Mapping) and evaluate_crop(dict(crop), slide)["usable"]:
                out.append(dict(crop))
                break
    return out


def _crop_location(chosen: Record, crops: Sequence[Any]) -> Record:
    """Copy the image location (path / file keys) of the chosen crop into the plan, when present."""
    for crop in crops:
        if not isinstance(crop, Mapping):
            continue
        cid = str(crop.get("asset_id") or crop.get("id") or crop.get("name") or "")
        if cid != chosen.get("asset_id"):
            continue
        return {k: crop[k] for k in ("image_path", "crop_path", "asset_path", "file", "path")
                if isinstance(crop.get(k), str) and crop.get(k)}
    return {}


def evaluate_crop(crop: Record, slide: Record) -> Record:
    """Decide whether one crop may be used on ``slide``. Read-only: never verifies anything."""
    assignment_raw = crop.get("assignment")
    assignment: Record = dict(assignment_raw) if isinstance(assignment_raw, Mapping) else {}
    if not assignment.get("target"):
        assignment["target"] = str(slide.get("id") or "")
    if crop.get("changed") is True and not assignment.get("warning"):
        assignment["warning"] = image_mapping.CHANGED
    action, reason = classify_fallback(crop, assignment)
    rights = "unknown"
    review = "pending_human_review"
    try:
        record = asset_record_from_crop_metadata(crop)
        rights = record.rights_status
        review = record.review_status
    except (VisualAssetError, ValueError, TypeError):
        action, reason = "text_only", "missing_or_stale_asset"
    # Missing rights are not permission: only an explicit human "permitted" rights status qualifies.
    if action == "render_crop" and (rights != "permitted" or review != "verified"):
        action, reason = "text_only", "unverified_or_missing_rights"
    return {
        "asset_id": str(crop.get("asset_id") or crop.get("id") or crop.get("name") or ""),
        "fallback_action": action,
        "reason_code": reason,
        "rights_status": rights,
        "review_status": review,
        "usable": action == "render_crop",
    }


# --------------------------------------------------------------------------- diagrams


def _diagram_requests(template: Mapping[str, Any]) -> dict[str, Record]:
    """Collect explicit teacher-supplied diagram specs keyed by stage/section or slide id."""
    out: dict[str, Record] = {}
    top = template.get("diagrams")
    if isinstance(top, Mapping):
        for key, spec in top.items():
            if isinstance(spec, Mapping):
                out[str(key)] = dict(spec)
    for section in ("concept", "examples", "common_mistake", "practice", "revision"):
        block = template.get(section)
        if isinstance(block, Mapping) and isinstance(block.get("diagram"), Mapping):
            out.setdefault(section, dict(block["diagram"]))
    return out


def _request_for_slide(slide: Record, requests: Mapping[str, Record]) -> Record | None:
    sid = str(slide.get("id") or "")
    if sid in requests:
        return requests[sid]
    return requests.get(str(slide.get("section_id") or slide.get("stage") or ""))


def _pedagogy_signals(pedagogy_plan: Mapping[str, Any] | None) -> dict[str, Record]:
    """Map pedagogy_plan beats' visual intents to per-stage signals (planning only)."""
    signals: dict[str, Record] = {}
    if not isinstance(pedagogy_plan, Mapping):
        return signals
    beats = pedagogy_plan.get("beats")
    if not isinstance(beats, list):
        return signals
    for beat in beats:
        if not isinstance(beat, Mapping):
            continue
        stage = str(beat.get("stage") or beat.get("pedagogy_stage") or "").strip()
        vi = beat.get("visual_intent") or beat.get("visual")
        if not stage or not isinstance(vi, Mapping):
            continue
        semantic = vi.get("semantic")
        signals.setdefault(stage, {
            "kind": str(vi.get("kind") or ""),
            "crop_required": vi.get("crop_required") is True,
            "purpose": str(vi.get("purpose") or ""),
            "semantic": dict(semantic) if isinstance(semantic, Mapping) else {},
        })
    return signals


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def pillow_render_spec(
    kind: str, params: Mapping[str, Any], title: str, language: str, labels: Sequence[str]
) -> Record | None:
    """Translate a validated visual_diagrams spec into a render/v2_layouts diagram panel spec.

    The pure-Pillow panel draws number_line, place_value, fraction_bar and concept_flow; other
    validated kinds are shown as a labelled concept flow built from the diagram's own labels.
    """
    base: Record = {"diagram_kind": kind, "title": title, "language": language}
    if kind == "number_line":
        lo = _num(params.get("min_value", params.get("min")))
        hi = _num(params.get("max_value", params.get("max")))
        if lo is None or hi is None:
            return None
        highlight: list[int] = []
        pts = params.get("points") or []
        for p in pts if isinstance(pts, list) else []:
            val = _num(p.get("value") if isinstance(p, Mapping) else p)
            if val is not None:
                highlight.append(int(val))
        return {**base, "kind": "number_line", "min": int(lo), "max": int(hi), "highlight": highlight}
    if kind == "place_value":
        num = params.get("number")
        cols = params.get("columns")
        if num is None and isinstance(cols, list):
            try:
                num = int("".join(str(int(c["digit"])) for c in cols))
            except (KeyError, TypeError, ValueError):
                return None
        if isinstance(num, bool) or not isinstance(num, int):
            return None
        return {**base, "kind": "place_value", "number": num}
    if kind == "fraction_bar":
        num, den = params.get("numerator"), params.get("denominator")
        bars = params.get("bars")
        if (num is None or den is None) and isinstance(bars, list) and bars and isinstance(bars[0], Mapping):
            num, den = bars[0].get("numerator"), bars[0].get("denominator")
        if isinstance(num, bool) or isinstance(den, bool) or not isinstance(num, int) or not isinstance(den, int):
            return None
        if num < 1:
            return None
        return {**base, "kind": "fraction_bar", "numerator": num, "denominator": den}
    if kind == "geometry_figure":
        shape = str(params.get("shape") or "").strip().lower()
        if not shape:
            return None
        return {
            **base,
            "kind": "geometry_figure",
            "shape": shape,
            "label": str(params.get("label") or title),
            "meta": str(params.get("meta") or ""),
            "caption": str(params.get("caption") or ""),
        }
    if kind == "figure_group":
        figs = params.get("figures")
        if not isinstance(figs, list) or not figs:
            return None
        cleaned_figs = [dict(f) for f in figs if isinstance(f, Mapping) and str(f.get("shape") or "").strip()]
        if not cleaned_figs:
            return None
        out_spec: Record = {
            **base,
            "kind": "figure_group",
            "figures": cleaned_figs[:4],
            "caption": str(params.get("caption") or ""),
        }
        if isinstance(params.get("odd_index"), int) and not isinstance(params.get("odd_index"), bool):
            out_spec["odd_index"] = int(params["odd_index"])
        return out_spec
    if kind == "timeline":
        events = params.get("events")
        if isinstance(events, list) and events:
            t_nodes = [
                str(ev.get("title") or "").strip()
                for ev in events
                if isinstance(ev, Mapping) and str(ev.get("title") or "").strip()
            ][:6]
            if t_nodes:
                return {**base, "kind": "concept_flow", "nodes": t_nodes}
    if kind == "language_structure":
        tokens = params.get("tokens") or params.get("parts")
        if isinstance(tokens, list) and tokens:
            l_nodes = [
                f"{str(t.get('role') or '').strip()}: {str(t.get('text') or '').strip()}".strip(": ")
                for t in tokens
                if isinstance(t, Mapping) and (str(t.get("text") or "").strip() or str(t.get("role") or "").strip())
            ][:6]
            if l_nodes:
                return {**base, "kind": "concept_flow", "nodes": l_nodes}
    nodes = [str(lbl).strip() for lbl in labels if str(lbl).strip() and str(lbl).strip() != title][:4]
    if not nodes:
        return None
    return {**base, "kind": "concept_flow", "nodes": nodes}


def build_code_diagram(
    request: Mapping[str, Any],
    *,
    subject: str,
    language: str,
    fallback_title: str,
) -> tuple[Record | None, Record | None, str]:
    """Validate a teacher diagram request via visual_diagrams. Returns (spec, render_spec, error)."""
    kind = str(request.get("kind") or "").strip().lower()
    if kind == "figure_group":
        params_raw = request.get("params")
        params_dict = dict(params_raw) if isinstance(params_raw, Mapping) else {}
        title_str = str(request.get("title") or fallback_title or "Figure Comparison").strip()
        render_spec = pillow_render_spec("figure_group", params_dict, title_str, language, [])
        if render_spec is None:
            return None, None, "invalid_diagram_spec:figure_group requires a non-empty 'figures' list"
        labels = [str(f.get("label") or f.get("shape") or "") for f in render_spec["figures"]]
        normalized = {
            "kind": "figure_group",
            "generator": "vlp.render.v2_layouts",
            "diagram_id": "figure_group:" + "-".join(str(f.get("shape") or "") for f in render_spec["figures"]),
            "provenance_digest": "deterministic",
            "params": params_dict,
            "title": title_str,
            "labels": labels,
        }
        return normalized, render_spec, ""
    if kind not in DIAGRAM_KINDS:
        return None, None, f"unknown_diagram_kind:{kind or 'missing'}"
    medium = language if language in {"mr", "en", "hi"} else "en"
    params = request.get("params")
    spec_in: Record = {
        "kind": kind,
        "subject": subject or "general",
        "medium": medium,
        "title": str(request.get("title") or fallback_title or kind).strip() or kind,
        "params": dict(params) if isinstance(params, Mapping) else {},
    }
    try:
        artifact = generate_diagram(spec_in)
    except (DiagramError, ValueError, TypeError) as exc:
        return None, None, f"invalid_diagram_spec:{exc}"
    labels = [str(x) for x in (artifact.labels or [])]
    render_spec = pillow_render_spec(kind, spec_in["params"], spec_in["title"], language, labels)
    normalized = {
        "kind": kind,
        "generator": "vlp.visual_diagrams",
        "diagram_id": artifact.diagram_id,
        "provenance_digest": artifact.provenance_digest,
        "params": spec_in["params"],
        "title": spec_in["title"],
        "labels": labels,
    }
    if render_spec is None:
        return normalized, None, "diagram_not_renderable_by_pillow_panel"
    return normalized, render_spec, ""


# --------------------------------------------------------------------------- router


def _contextual_reason(slide: Record, subject_key: str, language: str) -> str:
    intent = slide.get("visual_intent")
    family = str(intent.get("layout_family") or "") if isinstance(intent, Mapping) else ""
    if is_language_subject(subject_key, language):
        return f"Language/vocabulary slide uses contextual card layout '{family or 'default'}'."
    if str(slide.get("kind")) in {"mcq", "practice"}:
        return "Question slide uses the synced option walkthrough layout."
    return f"No verified crop or valid diagram spec; using contextual layout '{family or 'default'}'."


def plan_slide_visual_asset(
    slide: Record,
    *,
    subject: str,
    language: str,
    concept_family: str = "",
    crops: Sequence[Any] = (),
    diagram_requests: Mapping[str, Record] | None = None,
    pedagogy_signals: Mapping[str, Record] | None = None,
    delivery_policy: Mapping[str, Any] | None = None,
) -> Record:
    subject_key = normalize_subject_key(subject, language)
    intent_raw = slide.get("visual_intent")
    intent: Record = intent_raw if isinstance(intent_raw, dict) else {}
    family = str(intent.get("layout_family") or "")
    signals = pedagogy_signals or {}
    signal = signals.get(str(slide.get("stage") or "")) or signals.get(str(slide.get("pedagogy_stage") or ""))
    candidates: list[Record] = []
    fallback_notes: list[str] = []
    policy_raw = delivery_policy if delivery_policy is not None else slide.get("delivery_policy")
    policy = policy_raw if isinstance(policy_raw, Mapping) else {}

    # 1. Verified textbook crop
    crop_evals = [evaluate_crop(c, slide) for c in _crop_candidates_for_slide(slide, crops)]
    for ev in crop_evals:
        candidates.append({"source": SOURCE_TEXTBOOK_CROP, **ev})
    usable = [ev for ev in crop_evals if ev["usable"]]
    rejected = [ev for ev in crop_evals if not ev["usable"]]
    fallback_notes.extend(f"crop {ev['asset_id'] or '?'}: {ev['reason_code']}" for ev in rejected)

    icon_keys = resolve_slide_icons(slide)
    plan: Record = {
        "schema_version": PLAN_SCHEMA_VERSION,
        "slide_id": str(slide.get("id") or ""),
        "stage": str(slide.get("stage") or ""),
        "subject": subject_key,
        "concept_family": concept_family,
        "priority_order": list(ASSET_SOURCES),
        "icon_keys": icon_keys,
        "reusable_asset_library": dict(REUSABLE_ASSET_LIBRARY_STATUS),
        "deferred": dict(DEFERRED_ASSET_SOURCES),
        "auto_verified": False,
    }
    for key in ("visual_role", "reveal_mode"):
        if policy.get(key) is not None:
            plan[key] = policy[key]
    question_kinds = {"mcq", "practice", "quiz"}
    if (
        policy.get("visual_role") == "minimal_prompt"
        and (
            str(slide.get("kind") or "").lower() in question_kinds
            or str(slide.get("stage") or "").lower() in question_kinds
        )
    ):
        plan["defer_visual_to_reveal"] = True
    if signal:
        plan["pedagogy_visual_intent"] = dict(signal)

    if usable:
        chosen = usable[0]
        plan.update({
            "selected_source": SOURCE_TEXTBOOK_CROP,
            "reason": f"Human-verified textbook crop '{chosen['asset_id']}' assigned to this slide.",
            "fallback_action": "render_crop",
            "crop": {**chosen, **_crop_location(chosen, crops)},
            "layout_family": family,
            "candidates": candidates,
            "fallback_notes": fallback_notes,
        })
        return plan

    wants_crop = bool(signal and signal.get("crop_required"))
    if wants_crop and not crop_evals:
        fallback_notes.append("pedagogy plan asks for a source crop, but no verified crop is assigned")
    crop_fallback = rejected[0]["fallback_action"] if rejected else ("text_only" if wants_crop else "none")

    # 2. Code-generated diagram (explicit teacher spec or pedagogy semantics; never invented).
    # Language subjects accept pedagogically relevant structural/process/comparison diagrams
    # (ignoring numeric/math-only kinds like fraction_bar or number_line in favour of cards).
    _LANGUAGE_ALLOWED_DIAGRAMS = frozenset({
        "language_structure",
        "science_cycle",
        "comparison",
        "concept_flow",
        "cause_effect",
        "timeline",
    })
    request = _request_for_slide(slide, diagram_requests or {})
    if request is None and signal:
        mapped = _PEDAGOGY_KIND_TO_DIAGRAM.get(str(signal.get("kind") or ""))
        semantic = signal.get("semantic") or {}
        if (
            mapped
            and isinstance(semantic, Mapping)
            and semantic
            and (not is_language_subject(subject_key, language) or mapped in _LANGUAGE_ALLOWED_DIAGRAMS)
        ):
            request = {"kind": mapped, "params": dict(semantic), "title": signal.get("purpose") or ""}
    if request is not None and str(slide.get("kind")) == "text":
        req_kind = str(request.get("kind") or "").strip().lower()
        if subject_key in {"math", "maths", "mathematics"} and req_kind == "language_structure":
            fallback_notes.append("Language analysis is unrelated to mathematics")
        elif is_language_subject(subject_key, language) and req_kind not in _LANGUAGE_ALLOWED_DIAGRAMS:
            candidates.append({"source": SOURCE_CODE_DIAGRAM, "usable": False,
                               "reason_code": "language_subject_uses_contextual_layout"})
            fallback_notes.append("language subject: non-language diagram request ignored in favour of contextual cards")
        else:
            spec, render_spec, err = build_code_diagram(
                request, subject=subject_key, language=language,
                fallback_title=str(slide.get("heading") or ""),
            )
            if spec is not None and render_spec is not None:
                candidates.append({"source": SOURCE_CODE_DIAGRAM, "usable": True, "kind": spec["kind"]})
                plan.update({
                    "selected_source": SOURCE_CODE_DIAGRAM,
                    "reason": f"Validated code-generated '{spec['kind']}' diagram from explicit lesson data.",
                    "fallback_action": crop_fallback if crop_fallback != "none" else "render_diagram",
                    "diagram": spec,
                    "render_spec": render_spec,
                    "layout_family": family if family in DIAGRAM_CAPABLE_FAMILIES else "split_callout",
                    "candidates": candidates,
                    "fallback_notes": fallback_notes,
                })
                return plan
            code = err or "diagram_unavailable"
            candidates.append({"source": SOURCE_CODE_DIAGRAM, "usable": False, "reason_code": code})
            fallback_notes.append(f"diagram: {code}")

    # 3. Contextual layout
    candidates.append({"source": SOURCE_CONTEXTUAL_LAYOUT, "usable": True, "layout_family": family})
    plan.update({
        "selected_source": SOURCE_CONTEXTUAL_LAYOUT,
        "reason": _contextual_reason(slide, subject_key, language),
        "fallback_action": crop_fallback,
        "layout_family": family,
        "candidates": candidates,
        "fallback_notes": fallback_notes,
    })
    return plan


_PAIR_SPLIT_RE_SEPS: tuple[str, ...] = ("×", "→", "->", "—", "–", ":")
_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_LIST_PREFIX_RE = re.compile(r"^\s*\(?[0-9०-९]+\s*[.):]\s+")
_GROUPED_INT_RE = re.compile(r"(?<![0-9.])\d{1,3}(?:,\d{2,3})+(?![0-9.])|(?<![0-9.])\d+(?![0-9.])")
_PLACE_VALUE_TITLES: dict[str, str] = {
    "mr": "स्थानिक किंमत: {num}",
    "hi": "स्थानीय मान: {num}",
    "en": "Place Value: {num}",
}


def _first_place_value_number(template: Mapping[str, Any]) -> int | None:
    """Extract the first suitable multi-digit integer (10..999999) from template.examples.items.

    Normalizes Devanagari digits and comma grouping, ignores list/option numbering prefixes,
    and never invents numbers.
    """
    ex = template.get("examples")
    items = ex.get("items") if isinstance(ex, Mapping) else None
    if not isinstance(items, list):
        return None
    for raw in items:
        if not isinstance(raw, str):
            continue
        txt = raw.strip()
        if not txt or txt.upper() == "MISSING":
            continue
        txt = _LIST_PREFIX_RE.sub("", txt)
        normalized = txt.translate(_DEVANAGARI_DIGITS)
        for match in _GROUPED_INT_RE.finditer(normalized):
            digits_only = match.group(0).replace(",", "")
            try:
                value = int(digits_only)
            except ValueError:
                continue
            if 10 <= value <= 999999:
                return value
    return None


def _first_example_pair(template: Mapping[str, Any]) -> tuple[str, str] | None:
    """Extract the first concrete word pair from template.examples.items (never invents words)."""
    ex = template.get("examples")
    items = ex.get("items") if isinstance(ex, Mapping) else None
    if not isinstance(items, list):
        return None
    for raw in items:
        if not isinstance(raw, str):
            continue
        txt = raw.strip()
        if not txt or txt.upper() == "MISSING":
            continue
        for sep in _PAIR_SPLIT_RE_SEPS:
            if sep in txt:
                left, right = txt.split(sep, 1)
                left_s, right_s = left.strip(), right.strip()
                if left_s and right_s and len(left_s) <= 32 and len(right_s) <= 32:
                    return left_s, right_s
    return None


def _number_grouping_steps(num: int, language: str) -> list[str]:
    """Break a 2..6 digit integer into real Indian/standard reading groups for concept_flow."""
    lang_key = (language or "en").strip().lower()[:2]
    lakhs, rem = divmod(num, 100_000)
    thousands, rem = divmod(rem, 1000)
    hundreds, tens_ones = divmod(rem, 100)
    labels = {
        "mr": ("लक्ष", "हजार", "शतक", "एकक"),
        "hi": ("लाख", "हज़ार", "सैकड़ा", "इकाई"),
        "en": ("L", "Th", "H", "O"),
    }
    l_lbl, th_lbl, h_lbl, o_lbl = labels.get(lang_key, labels["en"])
    steps: list[str] = [str(num)]
    if lakhs:
        steps.append(f"{lakhs} {l_lbl}")
    if thousands:
        steps.append(f"{thousands} {th_lbl}")
    if hundreds:
        steps.append(f"{hundreds} {h_lbl}")
    if tens_ones or len(steps) == 1:
        steps.append(f"{tens_ones} {o_lbl}")
    return steps[:4]


def _extract_mistake_contrast(template: Mapping[str, Any], language: str) -> tuple[list[str], list[str]] | None:
    """Build (wrong_items, right_items) only from real authored common_mistake points."""
    cm = template.get("common_mistake")
    points = cm.get("points") if isinstance(cm, Mapping) else None
    if not isinstance(points, list):
        return None
    wrong: list[str] = []
    right: list[str] = []
    for raw in points:
        if not isinstance(raw, str):
            continue
        txt = raw.strip()
        if not txt or txt.upper() == "MISSING":
            continue
        # Match Marathi "नव्हे तर" / English "instead of" contrasts explicitly
        if "नव्हे तर" in txt:
            left_s, right_s = txt.split("नव्हे तर", 1)
            wrong.append(left_s.strip()[:36])
            right.append(right_s.strip().rstrip(".")[:36])
        elif "ऐवजी" in txt:
            left_s, right_s = txt.split("ऐवजी", 1)
            wrong.append(left_s.strip()[:36])
            right.append(right_s.strip().rstrip(".")[:36])
        elif "instead of" in txt.lower():
            idx = txt.lower().index("instead of")
            right.append(txt[:idx].strip()[:36])
            wrong.append(txt[idx + 10:].strip().rstrip(".")[:36])
    if wrong and right:
        return wrong[:3], right[:3]
    return None


def auto_concept_diagrams(
    *,
    concept_family: str,
    template: Mapping[str, Any],
    language: str,
) -> dict[str, Record]:
    """Deterministically derive validated concept-stage diagram specs from concept family & real examples.

    Never overrides teacher-supplied diagrams and never invents example content.
    """
    fam = (concept_family or "").strip().lower()
    if fam in {
        "comprehension_passage",
        "comprehension_poetry",
        "comprehension_dialogue",
        "comprehension_advertisement",
    }:
        if language == "mr":
            events = [
                {"date": "१", "title": "वाचन"},
                {"date": "२", "title": "प्रश्न ओळखा"},
                {"date": "३", "title": "पुरावा शोधा"},
                {"date": "४", "title": "पर्याय तपासा"},
            ]
            title = "उत्तर शोधण्याच्या ४ पायऱ्या"
        else:
            events = [
                {"date": "1", "title": "Read"},
                {"date": "2", "title": "Spot cue"},
                {"date": "3", "title": "Find clue"},
                {"date": "4", "title": "Compare"},
            ]
            title = "4 Steps to Find Evidence"
        return {"concept": {"kind": "timeline", "title": title, "params": {"events": events}}}

    if fam in {"antonyms", "synonyms", "vocabulary_pairs"}:
        pair = _first_example_pair(template)
        if pair is not None:
            left_w, right_w = pair
            is_ant = fam == "antonyms"
            if language == "mr":
                role_l = "मूळ शब्द"
                role_r = "विरुद्धार्थी" if is_ant else "समानार्थी"
                title = "जोडीची रचना"
            else:
                role_l = "Word"
                role_r = "Opposite" if is_ant else "Similar"
                title = "Word Pair Structure"
            return {
                "concept": {
                    "kind": "language_structure",
                    "title": title,
                    "params": {
                        "sentence": f"{left_w} × {right_w}" if is_ant else f"{left_w} = {right_w}",
                        "tokens": [
                            {"text": left_w, "role": role_l},
                            {"text": right_w, "role": role_r},
                        ],
                    },
                }
            }
    if fam == "classification_odd_one_out":
        from vlp.subject_strategies.iq import extract_geometry_shapes

        text_blobs: list[str] = []
        for sec_name in ("concept", "examples", "common_mistake", "practice"):
            sec_obj = template.get(sec_name)
            if isinstance(sec_obj, Mapping):
                for key in ("heading", "points", "items", "explanation"):
                    val = sec_obj.get(key)
                    if isinstance(val, list):
                        text_blobs.extend(str(v) for v in val)
                    elif isinstance(val, str):
                        text_blobs.append(val)
        for m in template.get("mcqs") or []:
            if isinstance(m, Mapping):
                text_blobs.append(str(m.get("q") or ""))
                opts = m.get("options")
                if isinstance(opts, list):
                    text_blobs.extend(str(o) for o in opts)
        shapes_found = extract_geometry_shapes(" ".join(text_blobs))
        if len(shapes_found) >= 2:
            lang_key = (language or "en").strip().lower()[:2]
            mr = lang_key == "mr"
            figs: list[Record] = []
            for s in shapes_found[:4]:
                lbl = s["label_mr"] if mr else s["label_en"]
                if s["sides"] == 0:
                    meta_txt = "० बाजू · वक्र" if mr else "0 sides · curved"
                else:
                    meta_txt = f"{s['sides']} बाजू · {s['corners']} कोपरे" if mr else f"{s['sides']} sides · {s['corners']} corners"
                figs.append({"shape": s["shape"], "label": lbl, "meta": meta_txt})
            title_fg = "आकृत्यांची तुलना • बाजू व कोपरे" if mr else "Compare Figures · Sides & Corners"
            return {
                "concept": {
                    "kind": "figure_group",
                    "title": title_fg,
                    "params": {"figures": figs},
                }
            }
    if fam == "number_system":
        out: dict[str, Record] = {}
        pv_num = _first_place_value_number(template)
        lang_key = (language or "en").strip().lower()[:2]
        if pv_num is not None:
            title_tmpl = _PLACE_VALUE_TITLES.get(lang_key, _PLACE_VALUE_TITLES["en"])
            out["concept"] = {
                "kind": "place_value",
                "title": title_tmpl.format(num=pv_num),
                "params": {"number": pv_num},
            }
            group_title = {
                "mr": "गट करून वाचन",
                "hi": "समूह बनाकर पठन",
                "en": "Reading Groups",
            }.get(lang_key, "Reading Groups")
            step_labels = _number_grouping_steps(pv_num, language)
            step_nums = ["१", "२", "३", "४"] if lang_key in ("mr", "hi") else ["1", "2", "3", "4"]
            out["examples"] = {
                "kind": "timeline",
                "title": group_title,
                "params": {
                    "events": [
                        {"date": step_nums[i], "title": lbl}
                        for i, lbl in enumerate(step_labels)
                    ],
                },
            }
        contrast = _extract_mistake_contrast(template, language)
        if contrast is not None:
            left_items, right_items = contrast
            cmp_title = {
                "mr": "चूक विरुद्ध योग्य",
                "hi": "गलत बनाम सही",
                "en": "Wrong vs Right",
            }.get(lang_key, "Wrong vs Right")
            out["common_mistake"] = {
                "kind": "timeline",
                "title": cmp_title,
                "params": {"events": [
                    {"date": "चूक" if lang_key == "mr" else "Wrong", "title": left_items[0]},
                    {"date": "योग्य" if lang_key == "mr" else "Right", "title": right_items[0]},
                ]},
            }
        return out
    return {}


_SERIES_LIST_RE = re.compile(r"([0-9०-९]+(?:\s*,\s*[0-9०-९]+){2,})(?:\s*,\s*\?)?")
_FACTOR_PAIR_RE = re.compile(r"([0-9०-९]+)\s*[×x*]\s*([0-9०-९]+)")
_SIMPLE_EQ_RE = re.compile(r"([0-9०-९]+(?:\s*[+\-−×x*÷/]\s*[0-9०-९]+)+)\s*=\s*([0-9०-९]+)")


def auto_notebook_panels(
    *,
    concept_family: str,
    template: Mapping[str, Any],
    language: str,
) -> dict[str, Record]:
    """Derive deterministic notebook render_specs (diff_table, corner_grid, answer_hero) from authored examples.

    Never invents numbers or answers; returns an empty dict when no suitable pattern is present.
    """
    fam = (concept_family or "").strip().lower()
    lang_key = (language or "en").strip().lower()[:2]
    ex = template.get("examples")
    items = ex.get("items") if isinstance(ex, Mapping) else None
    if not isinstance(items, list):
        return {}
    clean_items = [s.strip() for s in items if isinstance(s, str) and s.strip() and s.strip().upper() != "MISSING"]
    if not clean_items:
        return {}

    panels: dict[str, Record] = {}

    # 1. diff_table for IQ / number series
    if fam in {"series_completion", "series", "iq_series", "number_series", "number_patterns", "reasoning"}:
        for txt in clean_items:
            m = _SERIES_LIST_RE.search(txt)
            if not m:
                continue
            raw_terms = [t.strip() for t in m.group(1).split(",")]
            vals: list[int] = []
            for tok in raw_terms:
                try:
                    vals.append(int(tok.translate(_DEVANAGARI_DIGITS)))
                except ValueError:
                    vals = []
                    break
            if len(vals) < 3:
                continue
            terms = [str(v) for v in vals] + (["?"] if "?" in txt else [])
            diffs = [f"{vals[i + 1] - vals[i]:+d}" for i in range(len(vals) - 1)]
            title = {"mr": "फरकाचा तक्ता", "hi": "अंतर तालिका", "en": "Difference Table"}.get(lang_key, "Difference Table")
            panels["concept"] = {
                "kind": "diff_table",
                "title": title,
                "terms": terms[:8],
                "diffs": diffs[:7],
                "language": language,
            }
            break

    # 2. corner_grid for multiplication / factor pairs sharing a common product
    if fam in {"multiplication", "factors", "number_pairs", "arithmetic", "series", "iq_series"}:
        by_product: dict[int, list[str]] = {}
        for txt in clean_items:
            for pm in _FACTOR_PAIR_RE.finditer(txt):
                a = int(pm.group(1).translate(_DEVANAGARI_DIGITS))
                b = int(pm.group(2).translate(_DEVANAGARI_DIGITS))
                if a <= 0 or b <= 0:
                    continue
                prod = a * b
                label = f"{a} × {b}"
                lst = by_product.setdefault(prod, [])
                if label not in lst:
                    lst.append(label)
        for prod, pairs in by_product.items():
            if len(pairs) >= 3:
                grid_title = {
                    "mr": f"गुणाकार {prod} येणाऱ्या जोड्या",
                    "hi": f"गुणनफल {prod} की जोड़ियाँ",
                    "en": f"Pairs with Product {prod}",
                }.get(lang_key, f"Pairs with Product {prod}")
                panels.setdefault(
                    "concept",
                    {
                        "kind": "corner_grid",
                        "title": grid_title,
                        "items": pairs[:4],
                        "center": f"{prod} =",
                        "language": language,
                    },
                )
                break

    # 3. answer_hero for explicit arithmetic equations in examples
    if fam in {"arithmetic", "word_problems", "series", "iq_series", "number_series"}:
        for txt in clean_items:
            em = _SIMPLE_EQ_RE.search(txt)
            if not em:
                continue
            expr = em.group(1).translate(_DEVANAGARI_DIGITS).strip()
            ans = em.group(2).translate(_DEVANAGARI_DIGITS).strip()
            hero_title = {"mr": "अचूक उत्तर", "hi": "सही उत्तर", "en": "Final Answer"}.get(lang_key, "Final Answer")
            panels["examples"] = {
                "kind": "answer_hero",
                "title": hero_title,
                "expression": f"{expr} =",
                "answer": ans,
                "language": language,
            }
            break

    return panels


AUTO_READING_REASON = "Auto-routed sequence concept_flow diagram from source_material lines."
AUTO_AD_CARD_REASON = "Auto-routed structured advertisement_card from advertisement source lines."

_AD_FIELD_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("date", ("दिनांक", "तारीख", "कधी", "date", "when", "दि.", "तिथि")),
    ("time", ("वेळ", "समय", "time", "सकाळी", "दुपारी", "संध्याकाळी", "रात्री", "am", "pm")),
    ("place", ("ठिकाण", "स्थळ", "पत्ता", "स्थान", "venue", "place", "address", "location")),
    ("offer", ("सवलत", "ऑफर", "सूट", "दर", "किंमत", "फी", "मोफत", "offer", "discount", "free", "price", "fee", "%", "₹")),
    ("condition", ("अट", "नियम", "सूचना", "केवळ", "फक्त", "नोंदणी", "मर्यादित", "note", "terms", "condition", "only", "register")),
    ("contact", ("संपर्क", "फोन", "दूरध्वनी", "वेबसाईट", "ईमेल", "contact", "phone", "call", "email", "website")),
)


def _classify_ad_line(line: str) -> str:
    low = line.casefold()
    for role, cues in _AD_FIELD_RULES:
        if any(cue in low for cue in cues):
            return role
    return "info"


def auto_advertisement_card_diagram(slide: Mapping[str, Any], *, language: str) -> Record | None:
    """Build a structured ``advertisement_card`` spec preserving complete ad details."""
    if str(slide.get("source_kind") or "").strip().lower() != "advertisement":
        return None
    raw_lines: list[str] = []
    source_passage = slide.get("source_passage")
    if isinstance(source_passage, str) and source_passage.strip():
        raw_lines.extend(part.strip() for part in source_passage.splitlines() if part.strip())
    if not raw_lines:
        raw_body = slide.get("body")
        if isinstance(raw_body, list):
            raw_lines.extend(str(ln or "").strip() for ln in raw_body if str(ln or "").strip())
    cleaned = [re.sub(r"\s+", " ", line).strip() for line in raw_lines if line.strip()]
    if not cleaned:
        return None
    headline = cleaned[0]
    fields: list[Record] = []
    for line in cleaned[1:]:
        role = _classify_ad_line(line)
        label = ""
        value = line
        if ":" in line:
            head, tail = line.split(":", 1)
            if head.strip() and tail.strip() and len(head.strip()) <= 24:
                label = head.strip()
                value = tail.strip()
        fields.append({"role": role, "label": label, "value": value})
    lang_key = (language or "en").lower()[:2]
    title = {"mr": "जाहिरात फलक", "hi": "विज्ञापन फलक", "en": "Advertisement"}.get(lang_key, "Advertisement")
    return {
        "kind": "advertisement_card",
        "title": title,
        "language": language,
        "headline": headline,
        "fields": fields[:8],
    }


def auto_source_flow_diagram(slide: Mapping[str, Any], *, language: str) -> Record | None:
    """Build a deterministic sequence ``concept_flow`` diagram from a source_material slide's lines."""
    if str(slide.get("stage") or "") != "source_material":
        return None
    if str(slide.get("source_kind") or "").strip().lower() == "advertisement":
        return None
    raw_body = slide.get("body")
    raw_lines: list[Any] = raw_body if isinstance(raw_body, list) else []
    cleaned = [(i, re.sub(r"\s+", " ", str(ln or "")).strip()) for i, ln in enumerate(raw_lines, 1)]
    cleaned = [(i, line) for i, line in cleaned if len(line) >= 6]
    if len(cleaned) < 2:
        return None
    focus = reading_focus([str(line) for line in raw_lines])
    # Ordinary short paragraphs should use the available width, without a second copy of the text.
    ordered = sum(bool(re.match(
        r"^(?:first|then|next|finally|afterwards|प्रथम|आधी|नंतर|त्यानंतर|शेवटी|पहले|फिर|अंत में)(?:\s|[,.:])",
        line, re.IGNORECASE,
    )) for _, line in cleaned)
    is_full_passage = len(cleaned) >= 3
    if len(focus) < 2 and ordered < 2 and not is_full_passage:
        return None

    def _short(text: str, limit: int = 34) -> str:
        # Take the first clause/sentence fragment up to limit characters cleanly at a word boundary.
        head = re.split(r"[।.!?]", text, maxsplit=1)[0].strip() or text
        if len(head) <= limit:
            return head
        words = head[:limit].rsplit(" ", 1)[0].strip()
        return (words or head[:limit].strip()) + "…"

    # Sample up to 4 evenly spaced lines so sequence order is preserved for short or long passages.
    if len(cleaned) <= 4:
        picked = cleaned
    else:
        idxs = [round(i * (len(cleaned) - 1) / 3) for i in range(4)]
        picked = [cleaned[i] for i in dict.fromkeys(idxs)]
    # Assign at most one distinct icon per step: keep reading_focus() state changes first,
    # then fill remaining steps dynamically with an unused concrete icon from that line's text.
    used_icons: set[str] = {focus[i - 1] for i, _ in picked if i - 1 in focus}
    has_bird = any(k == "bird" or k.startswith("bird_") for k in used_icons)
    pairs: list[tuple[int, str, list[str]]] = []
    for i, line in picked:
        label = _short(line)
        if not label:
            continue
        if i - 1 in focus:
            chosen = [focus[i - 1]]
        else:
            chosen = []
            for key in reading_icons(line):
                if key in used_icons:
                    continue
                if has_bird and (key == "bird" or key.startswith("bird_")):
                    continue
                chosen = [key]
                used_icons.add(key)
                if key == "bird" or key.startswith("bird_"):
                    has_bird = True
                break
        pairs.append((i, label, chosen))
    nodes = [label for _, label, _ in pairs]
    if len(nodes) < 2:
        return None
    lang_key = (language or "en").lower()[:2]
    title = {"mr": "मुख्य क्रम", "hi": "मुख्य क्रम", "en": "Key Sequence"}.get(lang_key, "Key Sequence")
    return {
        "kind": "concept_flow",
        "title": title,
        "language": language,
        "nodes": nodes,
        "node_icons": [keys for _, _, keys in pairs],
        "node_cues": [f"b{i}" for i, _, _ in pairs],
    }


def apply_visual_asset_selection(
    slides: list[Record],
    *,
    template: Mapping[str, Any],
    subject: str,
    language: str,
    concept_family: str = "",
    pedagogy_plan: Mapping[str, Any] | None = None,
    delivery_policy: Mapping[str, Any] | None = None,
) -> Record:
    """Attach ``visual_asset_plan`` to each slide and return the lesson-level summary."""
    crops_raw = template.get("textbook_crops")
    crops: list[Any] = list(crops_raw) if isinstance(crops_raw, list) else []
    requests = _diagram_requests(template)
    for stage_key, auto_spec in auto_concept_diagrams(
        concept_family=concept_family,
        template=template,
        language=language,
    ).items():
        requests.setdefault(stage_key, auto_spec)
    plan_src = pedagogy_plan if pedagogy_plan is not None else template.get("pedagogy_plan")
    signals = _pedagogy_signals(plan_src if isinstance(plan_src, Mapping) else None)

    nb_panels = auto_notebook_panels(
        concept_family=concept_family,
        template=template,
        language=language,
    )
    counts = dict.fromkeys(ASSET_SOURCES, 0)
    per_slide: list[Record] = []
    for slide in slides:
        previous = slide.get("visual_asset_plan")
        if isinstance(previous, dict) and previous.get("reason") in {AUTO_READING_REASON, AUTO_AD_CARD_REASON}:
            intent = slide.get("visual_intent")
            if isinstance(intent, dict) and intent.get("diagram_spec") == previous.get("render_spec"):
                intent.pop("diagram_spec", None)
        plan = plan_slide_visual_asset(
            slide,
            subject=subject,
            language=language,
            concept_family=concept_family,
            crops=crops,
            diagram_requests=requests,
            pedagogy_signals=signals,
            delivery_policy=delivery_policy,
        )
        stage_key = str(slide.get("section_id") or slide.get("stage") or "")
        if plan["selected_source"] == SOURCE_CONTEXTUAL_LAYOUT and stage_key in nb_panels and str(slide.get("kind")) == "text":
            nb_spec = nb_panels[stage_key]
            plan.update({
                "selected_source": SOURCE_CODE_DIAGRAM,
                "reason": f"Auto-routed notebook panel '{nb_spec['kind']}' from explicit example data.",
                "fallback_action": "render_diagram",
                "diagram": {"kind": nb_spec["kind"], "title": nb_spec.get("title") or ""},
                "render_spec": dict(nb_spec),
                "layout_family": "split_callout",
            })
        if plan["selected_source"] == SOURCE_CONTEXTUAL_LAYOUT and str(slide.get("stage") or "") == "source_material":
            ad_spec = auto_advertisement_card_diagram(slide, language=language)
            if ad_spec is not None:
                plan.update({
                    "selected_source": SOURCE_CODE_DIAGRAM,
                    "reason": AUTO_AD_CARD_REASON,
                    "fallback_action": "render_diagram",
                    "diagram": {"kind": "advertisement_card", "title": ad_spec["title"]},
                    "render_spec": ad_spec,
                    "layout_family": "split_callout",
                })
            else:
                flow_spec = auto_source_flow_diagram(slide, language=language)
                if flow_spec is not None:
                    merged_icons = list(plan.get("icon_keys") or [])
                    for row in flow_spec.get("node_icons") or []:
                        for key in row:
                            if key and key not in merged_icons:
                                merged_icons.append(key)
                    plan.update({
                        "selected_source": SOURCE_CODE_DIAGRAM,
                        "reason": AUTO_READING_REASON,
                        "fallback_action": "render_diagram",
                        "diagram": {"kind": "concept_flow", "title": flow_spec["title"]},
                        "render_spec": flow_spec,
                        "layout_family": "split_callout",
                        "icon_keys": merged_icons,
                    })
        slide["visual_asset_plan"] = plan
        counts[plan["selected_source"]] += 1
        if plan["selected_source"] == SOURCE_CODE_DIAGRAM:
            intent = slide.get("visual_intent")
            if not isinstance(intent, dict):
                intent = {}
                slide["visual_intent"] = intent
            intent["layout_family"] = plan["layout_family"]
            intent["diagram_spec"] = dict(plan["render_spec"])
        per_slide.append({
            "slide_id": plan["slide_id"],
            "selected_source": plan["selected_source"],
            "reason": plan["reason"],
            "fallback_action": plan["fallback_action"],
            "icon_keys": list(plan.get("icon_keys") or []),
        })

    lesson_icons: list[str] = []
    for entry in per_slide:
        for key in entry.get("icon_keys") or []:
            if key not in lesson_icons:
                lesson_icons.append(key)

    return {
        "schema_version": PLAN_SCHEMA_VERSION,
        "priority_order": list(ASSET_SOURCES),
        "subject": normalize_subject_key(subject, language),
        "concept_family": concept_family,
        "counts": counts,
        "slides": per_slide,
        "icon_keys": lesson_icons,
        "reusable_asset_library": dict(REUSABLE_ASSET_LIBRARY_STATUS),
        "textbook_crop_candidates": len(crops),
        "pedagogy_plan_signals": len(signals),
        "deferred": dict(DEFERRED_ASSET_SOURCES),
        "policy": "Verified textbook crops only; the router never verifies crops or generates AI images.",
    }
