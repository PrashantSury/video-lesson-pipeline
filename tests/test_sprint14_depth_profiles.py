"""Sprint 14 B3: depth profile budgets (Quick 3-5, Standard 5-8, Deep 8-12 minutes)."""

from __future__ import annotations

import pytest

from vlp.lessons.depth_profiles import (
    DEPTH_PROFILE_NAMES,
    LEGACY_DURATION_RANGE_SECONDS,
    STAGE_SHARES,
    STAGES,
    DepthProfileError,
    allocate_stage_seconds,
    check_duration,
    get_depth_profile,
    list_depth_profiles,
    normalize_depth_profile,
    profile_for_duration,
    profile_from_mapping,
    validate_depth_profile,
)


def test_profile_ranges_match_spec() -> None:
    q, s, d = list_depth_profiles()
    assert (q.name, q.min_seconds, q.max_seconds) == ("quick", 180, 300)
    assert (s.name, s.min_seconds, s.max_seconds) == ("standard", 300, 480)
    assert (d.name, d.min_seconds, d.max_seconds) == ("deep", 480, 720)
    for p in (q, s, d):
        assert p.min_seconds <= p.target_seconds <= p.max_seconds
        assert p.min_beats >= len(STAGES)
        assert p.min_beats <= p.max_beats
        assert p.min_beat_seconds < p.max_beat_seconds


def test_profiles_are_ordered_and_contiguous() -> None:
    q, s, d = list_depth_profiles()
    assert q.max_seconds == s.min_seconds
    assert s.max_seconds == d.min_seconds
    assert tuple(p.name for p in list_depth_profiles()) == DEPTH_PROFILE_NAMES
    assert q.max_beats <= s.max_beats <= d.max_beats


def test_legacy_duration_range_unchanged() -> None:
    assert LEGACY_DURATION_RANGE_SECONDS == (180, 420)


def test_stage_shares_sum_to_one_and_cover_all_stages() -> None:
    assert tuple(STAGE_SHARES) == STAGES
    assert abs(sum(STAGE_SHARES.values()) - 1.0) < 1e-9


EXPECTED_STAGE_BEATS = {
    "quick": {
        "hook": (1, 1),
        "concept": (1, 2),
        "guided_application": (1, 2),
        "misconception": (1, 1),
        "practice": (1, 1),
        "recap": (1, 1),
    },
    "standard": {
        "hook": (1, 2),
        "concept": (1, 3),
        "guided_application": (1, 3),
        "misconception": (1, 2),
        "practice": (1, 2),
        "recap": (1, 1),
    },
    "deep": {
        "hook": (1, 2),
        "concept": (2, 4),
        "guided_application": (2, 5),
        "misconception": (1, 2),
        "practice": (1, 3),
        "recap": (1, 2),
    },
}


@pytest.mark.parametrize("name", DEPTH_PROFILE_NAMES)
def test_stage_budgets(name: str) -> None:
    p = get_depth_profile(name)
    budgets = p.stage_budgets()
    assert tuple(b.stage for b in budgets) == STAGES
    assert p.stage_beats == EXPECTED_STAGE_BEATS[name]
    for b in budgets:
        assert b.min_beats >= 1
        assert b.min_beats <= b.max_beats
        assert b.min_seconds <= b.target_seconds <= b.max_seconds
        assert b.share == STAGE_SHARES[b.stage]
    # Stage minimums must be feasible within the profile beat budget.
    assert sum(b.min_beats for b in budgets) <= p.max_beats
    assert sum(b.max_beats for b in budgets) >= p.min_beats


def test_unknown_stage_budget_rejected() -> None:
    with pytest.raises(DepthProfileError):
        get_depth_profile("quick").stage_budget("intro")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("quick", "quick"),
        ("Quick", "quick"),
        (" quick-revision ", "quick"),
        ("standard", "standard"),
        ("Standard Learning", "standard"),
        ("deep", "deep"),
        ("detailed", "deep"),
        ("Detailed-Learning", "deep"),
        (None, "standard"),
        ("", "standard"),
    ],
)
def test_normalize_aliases_and_default(raw: object, expected: str) -> None:
    assert normalize_depth_profile(raw) == expected
    assert validate_depth_profile(raw) == expected


@pytest.mark.parametrize("bad", ["masterclass", "long", "medium", "qwick"])
def test_unknown_profile_rejected(bad: str) -> None:
    with pytest.raises(DepthProfileError):
        get_depth_profile(bad)


@pytest.mark.parametrize("bad", [3, 5.0, ["quick"], {"name": "quick"}])
def test_non_string_profile_rejected(bad: object) -> None:
    with pytest.raises(DepthProfileError):
        get_depth_profile(bad)


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (179, ()),
        (180, ("quick",)),
        (240, ("quick",)),
        (300, ("quick", "standard")),
        (420, ("standard",)),
        (480, ("standard", "deep")),
        (720, ("deep",)),
        (721, ()),
    ],
)
def test_duration_boundaries_inclusive(seconds: int, expected: tuple[str, ...]) -> None:
    assert profile_for_duration(seconds) == expected


def test_check_duration_within_budget() -> None:
    assert check_duration("standard", 390) == []
    assert check_duration(get_depth_profile("quick"), 180) == []
    assert check_duration("quick", 300) == []


def test_check_duration_above_maximum_always_flagged() -> None:
    assert check_duration("quick", 301)
    assert check_duration("quick", 301, short_complete_note="short topic")
    assert check_duration("deep", 721)


def test_check_duration_below_minimum_needs_honest_note() -> None:
    assert check_duration("standard", 250)
    assert check_duration("standard", 250, short_complete_note="   ")
    assert check_duration("standard", 250, short_complete_note="Short complete topic: single rule") == []


@pytest.mark.parametrize("name", DEPTH_PROFILE_NAMES)
@pytest.mark.parametrize("total", [180, 241, 390, 600, 719])
def test_stage_allocation_sums_exactly(name: str, total: int) -> None:
    alloc = allocate_stage_seconds(name, total)
    assert tuple(alloc) == STAGES
    assert sum(alloc.values()) == total
    assert all(v >= 0 for v in alloc.values())


def test_stage_allocation_defaults_to_target_and_is_deterministic() -> None:
    p = get_depth_profile("deep")
    assert sum(allocate_stage_seconds(p).values()) == p.target_seconds
    assert allocate_stage_seconds("standard") == allocate_stage_seconds("standard")


def test_stage_allocation_rejects_negative() -> None:
    with pytest.raises(DepthProfileError):
        allocate_stage_seconds("quick", -1)


def test_profile_to_dict_is_json_safe() -> None:
    import json

    data = get_depth_profile("standard").to_dict()
    assert json.loads(json.dumps(data)) == data
    assert [s["stage"] for s in data["stages"]] == list(STAGES)


def test_profile_from_mapping_contract() -> None:
    assert profile_from_mapping({"depth_profile": "deep"}) == "deep"
    assert profile_from_mapping({}) == "standard"
    with pytest.raises(DepthProfileError):
        profile_from_mapping({"depth_profile": "masterclass"})


def test_contains_helpers() -> None:
    q = get_depth_profile("quick")
    assert q.contains_duration(200) and not q.contains_duration(400)
    assert q.contains_beat_count(6) and not q.contains_beat_count(9)
