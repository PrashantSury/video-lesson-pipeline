"""Sprint 15 (Phase C, Package C3) tests: Theme-independent contextual layouts & visual intent trace."""

from __future__ import annotations

import pytest

from vlp.lessons.contextual_layouts import (
    CANVAS_HEIGHT,
    CANVAS_WIDTH,
    LAYOUT_FAMILIES,
    ContextualFrameLayout,
    ContextualLayoutError,
    ZoneBox,
    build_contextual_layout,
    select_layout_family,
    validate_diagram_artifact,
    validate_layout_geometry,
)
from vlp.lessons.pedagogy_plan import PedagogyBeat, VisualIntent
from vlp.visuals.visual_assets import AssetRecord, CropBounds


def _verified_asset(asset_id: str = "fig-verified-01") -> AssetRecord:
    return AssetRecord(
        asset_id=asset_id,
        source_id="balbharati-c4",
        page=14,
        bounds=CropBounds(0.1, 0.1, 0.6, 0.5),
        rights_status="permitted",
        review_status="verified",
        concept_tags=["fraction"],
        subject="mathematics",
        medium="mr",
    )


def _diagram_artifact(diagram_id: str = "diag-numline-01") -> dict[str, object]:
    return {
        "diagram_id": diagram_id,
        "kind": "number_line",
        "svg_markup": (
            '<svg xmlns="http://www.w3.org/2000/svg" width="600" height="240">'
            '<line x1="20" y1="120" x2="580" y2="120"/></svg>'
        ),
        "width": 600,
        "height": 240,
        "labels": ["0", "1/2", "1"],
        "provenance_digest": "sha256-diagram-abc123",
    }


class TestAllLayoutFamiliesGeometry:
    @pytest.mark.parametrize("family", LAYOUT_FAMILIES)
    def test_every_layout_family_has_zero_overlap_inside_1280x720(self, family: str) -> None:
        beat = {
            "beat_id": f"beat-{family}",
            "stage": "concept",
            "title": "Place Value",
            "visual_intent": "structured_text",
            "narration_text": "Each digit has a place value.",
            "on_screen_text": "Thousands | Hundreds | Tens | Ones",
            "subject": "mathematics",
            "medium": "en",
        }
        needs_visual = family not in ("text_only_focus", "recap_cards")
        layout = build_contextual_layout(
            beat,
            diagram=_diagram_artifact() if needs_visual else None,
            layout_override=family,
        )
        assert layout.layout_family == family
        assert layout.canvas_width == CANVAS_WIDTH
        assert layout.canvas_height == CANVAS_HEIGHT
        assert layout.is_within_canvas() is True
        assert layout.has_overlaps() is False
        assert validate_layout_geometry(layout) == []
        assert layout.is_readable() is True

        payload = layout.to_dict()
        for key in ("header_box", "primary_text_box", "footer_box"):
            box_dict = payload[key]
            assert 0 <= box_dict["x_pct"] <= 100
            assert 0 <= box_dict["y_pct"] <= 100
            assert 0 < box_dict["width_pct"] <= 100
            assert 0 < box_dict["height_pct"] <= 100

        round_tripped = ContextualFrameLayout.from_dict(payload)
        assert round_tripped.to_dict() == payload

    def test_zone_box_overlap_detection(self) -> None:
        a = ZoneBox("a", 100, 100, 200, 200)
        b = ZoneBox("b", 250, 150, 200, 200)
        c = ZoneBox("c", 300, 100, 200, 200)  # touching edge at x=300, not overlapping
        assert a.overlaps(b) is True
        assert a.overlaps(c) is False


class TestVisualSlotPlacementAndS1002Safety:
    def test_verified_crop_placement_and_trace(self) -> None:
        asset = _verified_asset()
        beat = PedagogyBeat(
            beat_id="b-crop-01",
            stage="concept",
            role="explain_figure",
            title="कवितेतील चित्र",
            teaching_text="कवितेतील पावसाचे चित्र पहा.",
            literal_text="थेंब थेंब पाऊस पडतो.",
            visual_intent=VisualIntent(kind="source_excerpt", purpose="Show textbook illustration", crop_required=True),
        )
        layout = build_contextual_layout(beat, asset=asset, subject="marathi", medium="mr")
        assert layout.layout_family == "crop_callout"
        assert layout.visual_slot_state == "verified_crop"
        assert layout.rendered_asset_id == asset.asset_id
        assert layout.visual_box is not None
        assert layout.visual_intent_trace.provenance_digest == asset.provenance_digest
        assert layout.visual_intent_trace.asset_id == asset.asset_id
        assert layout.visual_intent_trace.selected_layout_family == "crop_callout"
        assert layout.warnings == ()

    def test_original_diagram_placement_and_trace(self) -> None:
        diag = _diagram_artifact("diag-pattern-02")
        beat = {
            "beat_id": "b-iq-01",
            "stage": "concept",
            "title": "Number Pattern",
            "visual_intent": "pattern_grid",
            "narration_text": "Observe the rotating arrow.",
            "on_screen_text": "Step 1: Compare rows\nStep 2: Find rotation",
            "subject": "iq",
            "medium": "en",
        }
        layout = build_contextual_layout(beat, diagram=diag)
        assert layout.layout_family == "diagram_focus"
        assert layout.visual_slot_state == "original_diagram"
        assert layout.visual_box is not None
        assert layout.rendered_diagram is not None
        assert layout.rendered_diagram["diagram_id"] == "diag-pattern-02"
        assert layout.visual_intent_trace.diagram_id == "diag-pattern-02"
        assert layout.visual_intent_trace.provenance_digest == "sha256-diagram-abc123"

    def test_text_only_has_no_forced_image_quota(self) -> None:
        beat = {
            "beat_id": "b-recap-01",
            "stage": "recap",
            "title": "Quick Recap",
            "visual_intent": "recap_points",
            "on_screen_text": "1. Check place value\n2. Align columns",
            "subject": "mathematics",
            "medium": "en",
        }
        layout = build_contextual_layout(beat)
        assert layout.layout_family == "recap_cards"
        assert layout.visual_slot_state == "text_only"
        assert layout.visual_box is None
        assert layout.rendered_asset_id is None
        assert layout.rendered_diagram is None
        assert layout.visual_intent_trace.provenance_digest

    @pytest.mark.parametrize(
        ("rights", "review"),
        [
            ("permitted", "pending_human_review"),
            ("permitted", "rejected"),
            ("permitted", "uncertain"),
            ("permitted", "missing"),
            ("restricted", "verified"),
            ("unknown", "verified"),
        ],
    )
    def test_unverified_or_blocked_crop_refused_and_surfaced(self, rights: str, review: str) -> None:
        bad_asset = AssetRecord(
            asset_id="fig-blocked",
            source_id="book-1",
            page=3,
            bounds=CropBounds(0.1, 0.1, 0.5, 0.5),
            rights_status=rights,
            review_status=review,
            concept_tags=["fraction"],
            subject="mathematics",
            medium="en",
        )
        beat = {
            "beat_id": "b-sec-01",
            "stage": "concept",
            "title": "Fractions",
            "visual_intent": "source_excerpt",
            "on_screen_text": "Half means 1 part out of 2.",
        }
        layout = build_contextual_layout(beat, asset=bad_asset)
        assert layout.visual_slot_state == "blocked_unverified_crop"
        assert layout.rendered_asset_id is None
        assert layout.visual_box is None
        assert len(layout.warnings) == 1
        assert layout.visual_intent_trace.asset_id == "fig-blocked"

        # If a validated original diagram is also supplied, it safely falls back to the diagram.
        layout_fallback = build_contextual_layout(beat, asset=bad_asset, diagram=_diagram_artifact())
        assert layout_fallback.visual_slot_state == "original_diagram"
        assert layout_fallback.rendered_asset_id is None
        assert layout_fallback.rendered_diagram is not None
        assert len(layout_fallback.warnings) == 1

    def test_malformed_diagram_rejected(self) -> None:
        with pytest.raises(ContextualLayoutError):
            validate_diagram_artifact(
                {
                    "diagram_id": "d1",
                    "kind": "k",
                    "svg_markup": "<div>not svg</div>",
                    "width": 100,
                    "height": 100,
                    "provenance_digest": "abc",
                }
            )
        with pytest.raises(ContextualLayoutError):
            validate_diagram_artifact(
                {
                    "diagram_id": "d1",
                    "kind": "k",
                    "svg_markup": "<svg/>",
                    "width": 0,
                    "height": 100,
                    "provenance_digest": "abc",
                }
            )
        with pytest.raises(ContextualLayoutError):
            validate_diagram_artifact(
                {
                    "diagram_id": "d1",
                    "kind": "k",
                    "svg_markup": "<svg/>",
                    "width": 100,
                    "height": 100,
                    "provenance_digest": "",
                }
            )


class TestThemeIndependenceAndTypographyBudgets:
    def test_theme_independence_identical_output(self) -> None:
        beat = {
            "beat_id": "b-theme-01",
            "stage": "guided_application",
            "title": "Step-by-Step Addition",
            "visual_intent": "worked_steps",
            "on_screen_text": "Step 1: Add ones\nStep 2: Carry tens",
            "subject": "mathematics",
            "medium": "en",
        }
        diag = _diagram_artifact()
        baseline = build_contextual_layout(beat, diagram=diag, theme=None).to_dict()
        for theme_name in ("chai_hybrid", "whiteboard", "chalkboard", "midnight_studio"):
            candidate = build_contextual_layout(beat, diagram=diag, theme=theme_name).to_dict()
            assert candidate == baseline
            assert candidate["theme_independent"] is True
            assert candidate["visual_intent_trace"]["theme_independent"] is True

    def test_devanagari_typography_margin_applied(self) -> None:
        mr_layout = build_contextual_layout(
            {
                "beat_id": "b-mr",
                "stage": "concept",
                "title": "अपूर्णांक ओळख",
                "visual_intent": "text_only",
                "on_screen_text": "अर्धा म्हणजे दोन भागांपैकी एक भाग.",
                "medium": "mr",
            }
        )
        en_layout = build_contextual_layout(
            {
                "beat_id": "b-en",
                "stage": "concept",
                "title": "Intro to Fractions",
                "visual_intent": "text_only",
                "on_screen_text": "Half means one part out of two.",
                "medium": "en",
            }
        )
        assert mr_layout.typography.line_height_multiplier > en_layout.typography.line_height_multiplier
        assert mr_layout.typography.devanagari_margin_px > 0
        assert en_layout.typography.devanagari_margin_px == 0

    def test_typography_violations_detected(self) -> None:
        too_many_lines = "\n".join(f"Line {i}" for i in range(1, 12))
        long_line = "x" * 120
        layout = build_contextual_layout(
            {
                "beat_id": "b-typo",
                "stage": "concept",
                "title": long_line,
                "visual_intent": "text_only",
                "on_screen_text": too_many_lines + "\n" + long_line,
                "medium": "en",
            },
            font_sizes={"header": 20, "primary_text": 14, "footer": 10},
            footer_text="Footer",
        )
        assert layout.is_readable() is False
        codes = {(v.zone, v.code) for v in layout.typography_violations}
        assert ("header", "line_too_long") in codes
        assert ("primary_text", "too_many_lines") in codes
        assert ("primary_text", "line_too_long") in codes
        assert ("header", "font_below_minimum") in codes
        assert ("primary_text", "font_below_minimum") in codes
        assert ("footer", "font_below_minimum") in codes

    def test_select_layout_family_routing(self) -> None:
        assert select_layout_family("practice", "question_options") == "practice_mcq"
        assert select_layout_family("recap", "recap_points") == "recap_cards"
        assert select_layout_family("misconception", "classification_cards") == "comparison_table"
        assert select_layout_family("guided_application", "worked_steps") == "worked_example_steps"
        assert select_layout_family("concept", "source_excerpt", has_verified_crop=True) == "crop_callout"
        assert select_layout_family("concept", "labelled_diagram", has_diagram=True) == "diagram_focus"
        assert select_layout_family("concept", "structured_text", has_diagram=True) == "concept_split"
        assert select_layout_family("concept", "text_only") == "text_only_focus"
