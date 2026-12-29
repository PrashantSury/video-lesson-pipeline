"""Sprint 15 (Phase C, Package C1) tests: VisualAssetRegistry, CropBounds, and S10-02 gating."""

from __future__ import annotations

import copy
import math
from pathlib import Path

import pytest

from vlp.visuals.visual_assets import (
    ASSET_REGISTRY_SCHEMA_VERSION,
    AssetMatchResult,
    AssetRecord,
    CropBounds,
    VisualAssetError,
    VisualAssetRegistry,
    asset_record_from_crop_metadata,
    normalize_medium,
)


def _make_asset(
    asset_id: str = "fig-plant-01",
    *,
    source_id: str = "balbharati-evs-c4",
    page: int = 12,
    rights_status: str = "permitted",
    review_status: str = "verified",
    concept_tags: list[str] | None = None,
    subject: str = "science",
    medium: str = "mr",
    caption: str = "",
    section_id: str = "",
) -> AssetRecord:
    return AssetRecord(
        asset_id=asset_id,
        source_id=source_id,
        page=page,
        bounds=CropBounds(0.1, 0.2, 0.5, 0.4, unit="normalized"),
        rights_status=rights_status,
        review_status=review_status,
        concept_tags=concept_tags if concept_tags is not None else ["plant_parts", "roots", "leaf"],
        subject=subject,
        medium=medium,
        caption=caption,
        section_id=section_id,
    )


class TestCropBoundsValidation:
    def test_valid_normalized_and_px_bounds(self) -> None:
        norm = CropBounds(0.0, 0.25, 0.5, 0.75, unit="normalized")
        assert norm.x2 == pytest.approx(0.5)
        assert norm.y2 == pytest.approx(1.0)
        assert CropBounds.from_dict(norm.to_dict()) == norm

        px = CropBounds(10, 20, 400, 300, unit="px")
        assert px.x2 == 410
        assert px.y2 == 320
        assert CropBounds.from_xyxy([10, 20, 410, 320], unit="px") == px

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"x": -0.1, "y": 0.0, "width": 0.5, "height": 0.5},
            {"x": 0.0, "y": -1.0, "width": 0.5, "height": 0.5},
            {"x": 0.0, "y": 0.0, "width": 0.0, "height": 0.5},
            {"x": 0.0, "y": 0.0, "width": 0.5, "height": -0.2},
            {"x": 0.6, "y": 0.0, "width": 0.5, "height": 0.5},
            {"x": 0.0, "y": 0.7, "width": 0.5, "height": 0.4},
            {"x": 1.0, "y": 0.0, "width": 0.1, "height": 0.1},
            {"x": math.nan, "y": 0.0, "width": 0.5, "height": 0.5},
            {"x": 0.0, "y": math.inf, "width": 0.5, "height": 0.5},
            {"x": 0.0, "y": 0.0, "width": 0.5, "height": 0.5, "unit": "cm"},
        ],
    )
    def test_invalid_bounds_rejected(self, kwargs: dict[str, object]) -> None:
        with pytest.raises(VisualAssetError):
            CropBounds(**kwargs)  # type: ignore[arg-type]

    def test_bool_and_malformed_xyxy_rejected(self) -> None:
        with pytest.raises(VisualAssetError):
            CropBounds(True, 0.0, 0.5, 0.5)  # type: ignore[arg-type]
        with pytest.raises(VisualAssetError):
            CropBounds.from_xyxy([0.1, 0.2, 0.3])
        with pytest.raises(VisualAssetError):
            CropBounds.from_dict({"x": 0.1, "y": 0.2, "width": 0.3})


class TestMediumNormalizationAndRecordValidation:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("mr", "marathi"),
            ("MR", "marathi"),
            ("Marathi", "marathi"),
            ("en", "english"),
            ("English", "english"),
            ("hi", "hindi"),
            ("HINDI", "hindi"),
            ("", ""),
            (None, ""),
        ],
    )
    def test_normalize_medium(self, raw: str | None, expected: str) -> None:
        assert normalize_medium(raw) == expected

    def test_medium_normalization_in_record_and_matching(self) -> None:
        reg = VisualAssetRegistry([_make_asset("fig-mr-01", medium="mr", concept_tags=["अपूर्णांक", "fraction"])])
        rec = reg.get("fig-mr-01")
        assert rec is not None
        assert rec.medium == "marathi"
        assert len(reg.list_assets(medium="marathi")) == 1
        assert len(reg.list_assets(medium="mr")) == 1
        assert len(reg.list_assets(medium="en")) == 0

        res_full = reg.match_asset_for_concept(["fraction"], subject="science", medium="marathi")
        res_short = reg.match_asset_for_concept(["fraction"], subject="science", medium="mr")
        assert res_full.status == "matched"
        assert res_short.status == "matched"
        assert res_full.asset is not None and res_full.asset.asset_id == "fig-mr-01"

    def test_invalid_record_fields_rejected(self) -> None:
        with pytest.raises(VisualAssetError):
            _make_asset(asset_id="  ")
        with pytest.raises(VisualAssetError):
            _make_asset(source_id="")
        with pytest.raises(VisualAssetError):
            _make_asset(page=0)
        with pytest.raises(VisualAssetError):
            _make_asset(page=True)  # type: ignore[arg-type]
        with pytest.raises(VisualAssetError):
            _make_asset(rights_status="free")
        with pytest.raises(VisualAssetError):
            _make_asset(review_status="approved_by_ai")


class TestS1002MatchingAndGating:
    def test_verified_permitted_crop_matches(self) -> None:
        reg = VisualAssetRegistry([_make_asset("fig-ok", concept_tags=["fraction_bar", "numerator"])])
        res = reg.match_asset_for_concept(["fraction_bar", "numerator"], subject="science", medium="marathi")
        assert res.status == "matched"
        assert res.asset is not None
        assert res.asset.asset_id == "fig-ok"
        assert res.asset.provenance_digest
        assert res.score >= 0.7

    def test_pending_human_review_blocked(self) -> None:
        reg = VisualAssetRegistry(
            [
                _make_asset(
                    "fig-pending",
                    rights_status="permitted",
                    review_status="pending_human_review",
                    concept_tags=["water_cycle", "evaporation"],
                )
            ]
        )
        res = reg.match_asset_for_concept(["water_cycle"], subject="science", medium="mr")
        assert res.status == "blocked_pending_review"
        assert res.asset is None
        assert res.blocked_asset_id == "fig-pending"
        assert "S10-02" in res.reason
        assert "S10-02" in res.action

    def test_rejected_crop_blocked_and_not_silently_substituted(self) -> None:
        reg = VisualAssetRegistry(
            [
                _make_asset(
                    "fig-rejected",
                    rights_status="permitted",
                    review_status="rejected",
                    concept_tags=["plant_parts", "roots", "stem"],
                ),
                _make_asset(
                    "fig-weaker-ok",
                    rights_status="permitted",
                    review_status="verified",
                    concept_tags=["plant_parts"],
                ),
            ]
        )
        res = reg.match_asset_for_concept(["plant_parts", "roots", "stem"], subject="science", medium="mr")
        assert res.status == "blocked_rejected"
        assert res.asset is None
        assert res.blocked_asset_id == "fig-rejected"
        assert len(res.candidates) == 2

    @pytest.mark.parametrize("rights_status", ["restricted", "unknown"])
    def test_non_permitted_rights_blocked(self, rights_status: str) -> None:
        reg = VisualAssetRegistry(
            [
                _make_asset(
                    "fig-rights",
                    rights_status=rights_status,
                    review_status="verified",
                    concept_tags=["geometry", "triangle"],
                )
            ]
        )
        res = reg.match_asset_for_concept(["geometry", "triangle"], subject="science", medium="mr")
        assert res.status == "blocked_rights"
        assert res.asset is None
        assert res.blocked_asset_id == "fig-rights"

    def test_uncertain_review_status_and_ambiguous_tie_surfaced(self) -> None:
        reg_uncertain = VisualAssetRegistry(
            [_make_asset("fig-unc", review_status="uncertain", concept_tags=["poem_stanza"])]
        )
        res1 = reg_uncertain.match_asset_for_concept(["poem_stanza"], subject="science", medium="mr")
        assert res1.status == "uncertain"
        assert res1.asset is None

        reg_tie = VisualAssetRegistry(
            [
                _make_asset("fig-a", page=10, concept_tags=["symmetry", "mirror"]),
                _make_asset("fig-b", page=10, concept_tags=["symmetry", "mirror"]),
            ]
        )
        res2 = reg_tie.match_asset_for_concept(["symmetry", "mirror"], subject="science", medium="mr")
        assert res2.status == "uncertain"
        assert res2.asset is None
        assert len(res2.candidates) == 2
        assert "Ambiguous match" in res2.reason

    def test_page_proximity_breaks_tie_deterministically(self) -> None:
        reg = VisualAssetRegistry(
            [
                _make_asset("fig-p10", page=10, concept_tags=["symmetry"]),
                _make_asset("fig-p20", page=20, concept_tags=["symmetry"]),
            ]
        )
        res = reg.match_asset_for_concept(["symmetry"], subject="science", medium="mr", page=10)
        assert res.status == "matched"
        assert res.asset is not None
        assert res.asset.asset_id == "fig-p10"

    def test_missing_asset_cases(self) -> None:
        reg = VisualAssetRegistry(
            [_make_asset("fig-missing-file", review_status="missing", concept_tags=["solar_system"])]
        )
        assert reg.match_asset_for_concept([]).status == "missing"
        assert reg.match_asset_for_concept(["nonexistent_topic"]).status == "missing"

        res_missing = reg.match_asset_for_concept(["solar_system"], subject="science", medium="mr")
        assert res_missing.status == "missing"
        assert res_missing.asset is None
        assert res_missing.blocked_asset_id == "fig-missing-file"

    def test_match_result_invariants(self) -> None:
        pending = _make_asset("fig-p", review_status="pending_human_review")
        verified = _make_asset("fig-v", review_status="verified")
        with pytest.raises(VisualAssetError):
            AssetMatchResult(status="matched", asset=pending, reason="illegal")
        with pytest.raises(VisualAssetError):
            AssetMatchResult(status="blocked_pending_review", asset=verified, reason="illegal")


class TestRegistryPersistenceAndCropAdapter:
    def test_save_and_load_round_trip(self, tmp_path: Path) -> None:
        reg = VisualAssetRegistry(
            [
                _make_asset("fig-01", medium="en", concept_tags=["place_value"]),
                _make_asset("fig-02", medium="mr", review_status="pending_human_review", concept_tags=["स्थानिक_किंमत"]),
            ]
        )
        path = tmp_path / "visual_assets_registry.json"
        reg.save(path)

        loaded = VisualAssetRegistry.load(path)
        assert len(loaded) == 2
        assert loaded.to_dict() == reg.to_dict()
        assert loaded.to_dict()["schema_version"] == ASSET_REGISTRY_SCHEMA_VERSION

        summary = loaded.summary()
        assert summary["total"] == 2
        assert summary["usable"] == 1
        assert summary["blocked"] == 1

    def test_duplicate_registration_and_schema_version_errors(self) -> None:
        reg = VisualAssetRegistry([_make_asset("fig-dup")])
        with pytest.raises(VisualAssetError):
            reg.register(_make_asset("fig-dup"))
        reg.register(_make_asset("fig-dup", page=99), overwrite=True)
        assert reg.get("fig-dup") is not None and reg.get("fig-dup").page == 99  # type: ignore[union-attr]

        with pytest.raises(VisualAssetError):
            VisualAssetRegistry.from_dict({"schema_version": 999, "assets": []})

    def test_non_destructive_crop_metadata_adapter(self) -> None:
        raw_crops = [
            {
                "id": "crop-01",
                "path": "balbharati/marathi-c4.pdf",
                "page": 5,
                "box": [0.1, 0.2, 0.6, 0.7],
                "state": "cropped",
                "verified": True,
                "rights_status": "permitted",
                "stanza": "stanza-1",
                "caption": "पाऊस कविता चित्र",
            },
            {
                "id": "crop-02",
                "path": "balbharati/marathi-c4.pdf",
                "page": 6,
                "box": [10, 20, 310, 220],
                "state": "cropped",
                "verified": False,
                "rights_status": "permitted",
            },
            {
                "id": "crop-03",
                "path": "balbharati/marathi-c4.pdf",
                "page": 7,
                "state": "stale",
                "verified": True,
            },
            {
                "id": "crop-04",
                "path": "balbharati/marathi-c4.pdf",
                "page": 8,
                "state": "rejected",
                "verified": False,
            },
        ]
        snapshot = copy.deepcopy(raw_crops)

        reg = VisualAssetRegistry()
        imported = reg.import_crop_metadata(raw_crops, default_subject="marathi", default_medium="mr")

        assert raw_crops == snapshot  # Non-destructive: input dicts untouched.
        assert len(imported) == 4
        assert reg.get("crop-01").review_status == "verified"  # type: ignore[union-attr]
        assert reg.get("crop-01").is_usable is True  # type: ignore[union-attr]
        assert reg.get("crop-02").review_status == "pending_human_review"  # type: ignore[union-attr]
        assert reg.get("crop-02").is_usable is False  # type: ignore[union-attr]
        assert reg.get("crop-02").bounds.unit == "px"  # type: ignore[union-attr]
        assert reg.get("crop-03").review_status == "missing"  # type: ignore[union-attr]
        assert reg.get("crop-04").review_status == "rejected"  # type: ignore[union-attr]

        single = asset_record_from_crop_metadata(raw_crops[0], default_medium="mr")
        assert "stanza:stanza-1" in single.concept_tags


def test_pending_review_overrides_conflicting_flag():
    from vlp.visuals.visual_assets import asset_record_from_crop_metadata

    asset = asset_record_from_crop_metadata({"asset_id": "demo", "source_id": "synthetic",
                                             "review_status": "pending_human_review", "verified": True})
    assert asset.review_status == "pending_human_review"
