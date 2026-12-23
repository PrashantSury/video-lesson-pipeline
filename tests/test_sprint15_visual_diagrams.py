"""Exhaustive tests for VLP 2.0 Sprint 15 Package C2 (Original Diagrams & Subject Visual Models)."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import pytest

from vlp.visual_diagrams import (
    ARTIFACT_CONTRACT_KEYS,
    DIAGRAM_GENERATORS,
    DIAGRAM_KINDS,
    DiagramArtifact,
    DiagramSpec,
    DiagramValidationError,
    UnknownDiagramKindError,
    extract_visible_text,
    generate_diagram,
    get_diagram_generator,
    list_diagram_kinds,
    normalize_medium,
    validate_svg_markup,
)

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "sprint15" / "diagram_specs.json"
EXPECTED_12_KINDS = (
    "number_line",
    "place_value",
    "fraction_bar",
    "geometry_figure",
    "iq_pattern_grid",
    "iq_mirror_water",
    "iq_series",
    "iq_venn",
    "science_cycle",
    "timeline",
    "map_schematic",
    "language_structure",
)


def _load_fixture_specs() -> list[dict[str, Any]]:
    data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    return list(data["specs"])


def test_registry_exposes_all_12_kinds() -> None:
    kinds = list_diagram_kinds()
    assert kinds == EXPECTED_12_KINDS
    assert DIAGRAM_KINDS == EXPECTED_12_KINDS
    assert len(DIAGRAM_GENERATORS) == 12
    for kind in EXPECTED_12_KINDS:
        assert callable(get_diagram_generator(kind))


@pytest.mark.parametrize("fixture", _load_fixture_specs(), ids=lambda f: str(f["diagram_id"]))
def test_all_12_fixture_diagrams_valid_truthful_and_safe(fixture: dict[str, Any]) -> None:
    spec_dict = {k: v for k, v in fixture.items() if k != "expected_labels"}
    artifact = generate_diagram(spec_dict)

    # 1. Exact agreed C2 output contract keys
    out = artifact.to_dict()
    assert tuple(out.keys()) == ARTIFACT_CONTRACT_KEYS
    assert out["diagram_id"] == fixture["diagram_id"]
    assert out["kind"] == fixture["kind"]
    assert out["width"] == artifact.width > 0
    assert out["height"] == artifact.height > 0
    assert len(out["provenance_digest"]) == 64
    assert out["warnings"] == []

    # 2. Valid XML and viewBox
    root = ET.fromstring(artifact.svg_markup)
    assert root.tag.endswith("svg")
    vb = root.attrib.get("viewBox", "")
    assert vb == f"0 0 {artifact.width} {artifact.height}"
    validate_svg_markup(artifact.svg_markup, expected_width=artifact.width, expected_height=artifact.height)

    # 3. Zero external URLs anywhere in SVG (excluding standard SVG XML namespace)
    svg_no_ns = artifact.svg_markup.replace('xmlns="http://www.w3.org/2000/svg"', "")
    for forbidden in ("http://", "https://", "//", "xlink:href", "data:", "javascript:", "<image", "<script"):
        assert forbidden not in svg_no_ns.lower(), f"Found forbidden token {forbidden!r} in {fixture['diagram_id']}"

    # 4. Truthful visible labels: every artifact.labels item appears in rendered SVG <text>
    visible_texts = set(extract_visible_text(artifact.svg_markup))
    assert artifact.labels, "labels must not be empty"
    for lbl in artifact.labels:
        assert lbl in visible_texts, f"Label {lbl!r} not actually rendered in SVG text nodes"

    # 5. All semantic expected labels (including Devanagari & English) are truthfully present
    for expected in fixture["expected_labels"]:
        assert expected in artifact.labels, f"Expected semantic label {expected!r} missing from artifact.labels"
        assert expected in visible_texts, f"Expected semantic label {expected!r} missing from rendered SVG"

    # 6. Round-trip DiagramArtifact to_dict / from_dict
    restored = DiagramArtifact.from_dict(out)
    assert restored == artifact


def test_determinism_identical_spec_produces_byte_identical_svg_and_digest() -> None:
    fixtures = _load_fixture_specs()
    for fixture in fixtures:
        spec_dict = {k: v for k, v in fixture.items() if k != "expected_labels"}
        a1 = generate_diagram(spec_dict)
        a2 = generate_diagram(DiagramSpec.from_dict(spec_dict))
        assert a1.svg_markup == a2.svg_markup
        assert a1.provenance_digest == a2.provenance_digest
        assert a1.labels == a2.labels

    # Different input changes provenance digest
    mod = {k: v for k, v in fixtures[0].items() if k != "expected_labels"}
    mod["title"] = "संख्यारेषेवर बेरीज (३ + ४ = ७)"
    a_orig = generate_diagram({k: v for k, v in fixtures[0].items() if k != "expected_labels"})
    a_mod = generate_diagram(mod)
    assert a_orig.provenance_digest != a_mod.provenance_digest


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("mr", "marathi"),
        ("MR", "marathi"),
        ("marathi", "marathi"),
        ("  Marathi ", "marathi"),
        ("en", "english"),
        ("english", "english"),
        ("hi", "hindi"),
        ("Hindi", "hindi"),
    ],
)
def test_medium_normalizer_accepts_short_and_full_names(raw: str, expected: str) -> None:
    assert normalize_medium(raw) == expected


@pytest.mark.parametrize("bad_medium", ["", "fr", "gujarati", "mar", "123"])
def test_medium_normalizer_rejects_unknown_values(bad_medium: str) -> None:
    with pytest.raises(DiagramValidationError):
        normalize_medium(bad_medium)


def test_xml_escaping_safety_with_special_characters() -> None:
    artifact = generate_diagram(
        {
            "kind": "language_structure",
            "subject": "English & Grammar",
            "medium": "en",
            "title": "Compare <Subject> & \"Object\" ('SVO')",
            "params": {
                "sentence": "Cats & Dogs <run> \"fast\"",
                "tokens": [
                    {"text": "Cats & Dogs", "role": "Subject <N>"},
                    {"text": "run", "role": "Verb 'V'"},
                ],
                "rule_note": "Use < & > safely in XML!",
            },
        }
    )
    ET.fromstring(artifact.svg_markup)
    visible = set(extract_visible_text(artifact.svg_markup))
    assert "Compare <Subject> & \"Object\" ('SVO')" in visible
    assert "Cats & Dogs" in visible
    assert "Subject <N>" in visible


def test_additional_variants_geometry_water_venn3_dark_theme_and_payload_alias() -> None:
    # Geometry: rectangle, square, circle, angle + dark theme + payload alias
    for shape, extra in [
        ("rectangle", {"width_label": "12 cm", "height_label": "5 cm"}),
        ("square", {"side_label": "7 cm"}),
        ("circle", {"radius_label": "r = 7 cm", "diameter_label": "d = 14 cm"}),
        ("angle", {"angle_degrees": 120, "angle_label": "120°"}),
    ]:
        art = generate_diagram(
            {
                "kind": "geometry_figure",
                "subject": "Geometry",
                "medium": "en",
                "title": f"Figure: {shape}",
                "theme": "dark",
                "payload": {"shape": shape, **extra},
            }
        )
        validate_svg_markup(art.svg_markup, expected_width=art.width, expected_height=art.height)
        assert art.diagram_id.startswith("diag-geometry_figure-")

    # Water reflection (quiz mode show_reflection=False)
    water = generate_diagram(
        {
            "kind": "iq_mirror_water",
            "subject": "IQ",
            "medium": "hindi",
            "title": "जल प्रतिबिंब प्रश्न",
            "params": {
                "mode": "water",
                "elements": [{"shape": "l_shape", "x": 0.4, "y": 0.5}],
                "show_reflection": False,
            },
        }
    )
    assert "जल स्तर" in water.labels
    assert "?" in water.labels

    # 3-circle Venn diagram
    venn3 = generate_diagram(
        {
            "kind": "iq_venn",
            "subject": "IQ",
            "medium": "en",
            "title": "Three Subjects Venn",
            "params": {
                "sets": [
                    {"name": "Math", "items": ["5"]},
                    {"name": "Science", "items": ["7"]},
                    {"name": "English", "items": ["4"]},
                ],
                "intersections": {"0_1": "2", "0_2": "1", "1_2": "3", "0_1_2": "6"},
            },
        }
    )
    for tok in ("Math", "Science", "English", "6"):
        assert tok in venn3.labels


def test_negative_and_invalid_inputs_rejected() -> None:
    # Unknown kind
    with pytest.raises(UnknownDiagramKindError):
        generate_diagram({"kind": "nonexistent_chart", "subject": "Math", "medium": "en", "title": "Bad", "params": {}})

    # Invalid medium
    with pytest.raises(DiagramValidationError):
        generate_diagram(
            {"kind": "place_value", "subject": "Math", "medium": "spanish", "title": "Bad", "params": {"number": 12}}
        )

    # Missing required params
    with pytest.raises(DiagramValidationError):
        generate_diagram({"kind": "number_line", "subject": "Math", "medium": "en", "title": "Missing range", "params": {}})

    # Invalid number_line range (max <= min)
    with pytest.raises(DiagramValidationError):
        generate_diagram(
            {
                "kind": "number_line", "subject": "Math", "medium": "en",
                "title": "Bad range", "params": {"min_value": 10, "max_value": 5},
            }
        )

    # Out-of-range point on number_line
    with pytest.raises(DiagramValidationError):
        generate_diagram(
            {
                "kind": "number_line",
                "subject": "Math",
                "medium": "en",
                "title": "Out of range",
                "params": {"min_value": 0, "max_value": 10, "points": [{"value": 15, "label": "Too big"}]},
            }
        )

    # Invalid fraction (numerator > denominator)
    with pytest.raises(DiagramValidationError):
        generate_diagram(
            {
                "kind": "fraction_bar",
                "subject": "Math",
                "medium": "en",
                "title": "Bad fraction",
                "params": {"numerator": 5, "denominator": 4},
            }
        )

    # Invalid geometry angle (> 180)
    with pytest.raises(DiagramValidationError):
        generate_diagram(
            {
                "kind": "geometry_figure",
                "subject": "Math",
                "medium": "en",
                "title": "Bad angle",
                "params": {"shape": "angle", "angle_degrees": 250},
            }
        )

    # Invalid dimensions
    with pytest.raises(DiagramValidationError):
        generate_diagram(
            {
                "kind": "place_value", "subject": "Math", "medium": "en",
                "title": "Tiny", "width": 50, "height": 50, "params": {"number": 12},
            }
        )

    # External URL injection attempt in title or params
    with pytest.raises(DiagramValidationError):
        generate_diagram(
            {
                "kind": "place_value",
                "subject": "Math",
                "medium": "en",
                "title": "Visit https://evil.example.com",
                "params": {"number": 12},
            }
        )

    # validate_svg_markup rejects external URLs, <image>, <script>, and bad viewBox
    with pytest.raises(DiagramValidationError):
        validate_svg_markup('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><image href="https://x.test/a.png"/></svg>')
    with pytest.raises(DiagramValidationError):
        validate_svg_markup('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 -10 100"></svg>')
    with pytest.raises(DiagramValidationError):
        validate_svg_markup('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><a href="//evil.test">x</a></svg>')
