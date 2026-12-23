"""VLP 2.0 Sprint 15 Package C2 — Original Diagrams, Geometry & Subject Visual Models.

Public entry points:
- generate_diagram(spec) -> DiagramArtifact
- list_diagram_kinds() -> tuple of all 12 registered diagram kinds
- get_diagram_generator(kind) -> generator callable
- DIAGRAM_GENERATORS -> read-only registry mapping kind -> generator
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from types import MappingProxyType
from typing import Any

from vlp.visual_diagrams.base import (
    ARTIFACT_CONTRACT_KEYS,
    DEFAULT_HEIGHT,
    DEFAULT_WIDTH,
    MEDIA,
    DiagramArtifact,
    DiagramError,
    DiagramSpec,
    DiagramValidationError,
    GeneratedDiagram,
    Palette,
    UnknownDiagramKindError,
    compute_provenance_digest,
    deterministic_diagram_id,
    escape_xml,
    extract_visible_text,
    get_palette,
    normalize_medium,
    validate_svg_markup,
)
from vlp.visual_diagrams.geometry import (
    generate_fraction_bar,
    generate_geometry_figure,
    generate_number_line,
    generate_place_value,
)
from vlp.visual_diagrams.iq_visuals import (
    generate_iq_mirror_water,
    generate_iq_pattern_grid,
    generate_iq_series,
    generate_iq_venn,
)
from vlp.visual_diagrams.subject_visuals import (
    generate_language_structure,
    generate_map_schematic,
    generate_science_cycle,
    generate_timeline,
)

DiagramGenerator = Callable[[DiagramSpec], GeneratedDiagram]

_REGISTRY: dict[str, DiagramGenerator] = {
    "number_line": generate_number_line,
    "place_value": generate_place_value,
    "fraction_bar": generate_fraction_bar,
    "geometry_figure": generate_geometry_figure,
    "iq_pattern_grid": generate_iq_pattern_grid,
    "iq_mirror_water": generate_iq_mirror_water,
    "iq_series": generate_iq_series,
    "iq_venn": generate_iq_venn,
    "science_cycle": generate_science_cycle,
    "timeline": generate_timeline,
    "map_schematic": generate_map_schematic,
    "language_structure": generate_language_structure,
}

DIAGRAM_GENERATORS: Mapping[str, DiagramGenerator] = MappingProxyType(_REGISTRY)
DIAGRAM_KINDS: tuple[str, ...] = tuple(_REGISTRY.keys())


def list_diagram_kinds() -> tuple[str, ...]:
    """Return all registered C2 diagram kinds in deterministic order."""
    return DIAGRAM_KINDS


def get_diagram_generator(kind: str) -> DiagramGenerator:
    """Look up a registered diagram generator by kind name."""
    if not isinstance(kind, str) or not kind.strip():
        raise UnknownDiagramKindError(f"Diagram kind must be a non-empty string, got {kind!r}")
    key = kind.strip().lower()
    if key not in _REGISTRY:
        raise UnknownDiagramKindError(f"Unknown diagram kind {kind!r}; supported kinds: {', '.join(DIAGRAM_KINDS)}")
    return _REGISTRY[key]


def generate_diagram(spec: DiagramSpec | Mapping[str, Any]) -> DiagramArtifact:
    """Generate, validate, and fingerprint a deterministic SVG diagram from a semantic spec."""
    normalized = spec if isinstance(spec, DiagramSpec) else DiagramSpec.from_dict(spec)
    generator = get_diagram_generator(normalized.kind)

    generated = generator(normalized)
    validate_svg_markup(
        generated.svg_markup,
        expected_width=normalized.width,
        expected_height=normalized.height,
    )

    visible_texts = set(extract_visible_text(generated.svg_markup))
    truthful_labels = [lbl for lbl in generated.labels if lbl in visible_texts]
    warnings = list(generated.warnings)
    if len(truthful_labels) != len(generated.labels):
        missing = [lbl for lbl in generated.labels if lbl not in visible_texts]
        warnings.append(f"Dropped unrendered labels: {missing}")

    diagram_id = deterministic_diagram_id(normalized)
    spec_dict = normalized.to_dict()
    spec_dict["diagram_id"] = diagram_id
    digest = compute_provenance_digest(spec_dict, generated.svg_markup)

    return DiagramArtifact(
        diagram_id=diagram_id,
        kind=normalized.kind,
        subject=normalized.subject,
        medium=normalized.medium,
        title=normalized.title,
        svg_markup=generated.svg_markup,
        width=normalized.width,
        height=normalized.height,
        labels=truthful_labels,
        provenance_digest=digest,
        warnings=warnings,
    )


__all__ = [
    "ARTIFACT_CONTRACT_KEYS",
    "DEFAULT_HEIGHT",
    "DEFAULT_WIDTH",
    "DIAGRAM_GENERATORS",
    "DIAGRAM_KINDS",
    "MEDIA",
    "DiagramArtifact",
    "DiagramError",
    "DiagramGenerator",
    "DiagramSpec",
    "DiagramValidationError",
    "GeneratedDiagram",
    "Palette",
    "UnknownDiagramKindError",
    "compute_provenance_digest",
    "deterministic_diagram_id",
    "escape_xml",
    "extract_visible_text",
    "generate_diagram",
    "get_diagram_generator",
    "get_palette",
    "list_diagram_kinds",
    "normalize_medium",
    "validate_svg_markup",
]
