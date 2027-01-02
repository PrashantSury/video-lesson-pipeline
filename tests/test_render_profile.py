"""Tests for hardware-aware render profile selection."""

from __future__ import annotations

from vlp.config import DEFAULT_STYLE
from vlp.render.compositor import encode_args
from vlp.visuals.render_profile import detect_render_profile


def test_default_style_uses_veryfast_and_auto_workers() -> None:
    assert DEFAULT_STYLE["video"]["preset"] == "veryfast"
    assert DEFAULT_STYLE["video"]["workers"] == "auto"
    args = encode_args(DEFAULT_STYLE["video"])
    idx = args.index("-preset")
    assert args[idx + 1] == "veryfast"


def test_profile_low_cpu_and_low_ram_fall_back_to_single_worker() -> None:
    p_cpu = detect_render_profile({}, cpu_count=2, total_ram_gb=8.0, available_ram_gb=4.0, probe_hw=False)
    assert p_cpu.max_workers == 1
    p_ram = detect_render_profile({}, cpu_count=12, total_ram_gb=16.0, available_ram_gb=1.8, probe_hw=False)
    assert p_ram.max_workers == 1
    p_small = detect_render_profile({}, cpu_count=8, total_ram_gb=4.0, available_ram_gb=3.0, probe_hw=False)
    assert p_small.max_workers == 1


def test_profile_i5_1334u_laptop_picks_two_workers_and_veryfast() -> None:
    p = detect_render_profile({}, cpu_count=12, total_ram_gb=16.0, available_ram_gb=8.5, probe_hw=False)
    assert p.max_workers == 2
    assert p.preset == "veryfast"


def test_profile_workstation_scales_up_safely() -> None:
    p = detect_render_profile({}, cpu_count=16, total_ram_gb=32.0, available_ram_gb=20.0, probe_hw=False)
    assert p.max_workers == 4


def test_profile_respects_config_and_env_overrides(monkeypatch: object) -> None:
    from typing import Any

    mp: Any = monkeypatch
    p_cfg = detect_render_profile(
        {"workers": 3, "preset": "superfast"},
        cpu_count=12,
        total_ram_gb=16.0,
        available_ram_gb=8.0,
        probe_hw=False,
    )
    assert p_cfg.max_workers == 3
    assert p_cfg.preset == "superfast"

    mp.setenv("VLP_RENDER_WORKERS", "1")
    mp.setenv("VLP_VIDEO_PRESET", "faster")
    p_env = detect_render_profile(
        {"workers": 4, "preset": "superfast"},
        cpu_count=12,
        total_ram_gb=16.0,
        available_ram_gb=8.0,
        probe_hw=False,
    )
    assert p_env.max_workers == 1
    assert p_env.preset == "faster"


def test_live_memory_can_reduce_cached_profile() -> None:
    from unittest.mock import patch

    from vlp.visuals import render_profile as rp

    rp._static_hardware.cache_clear()
    try:
        with patch.object(rp.os, "cpu_count", return_value=12) as cpu, patch.object(
            rp, "_memory_gb", side_effect=[(16, 8), (16, 8), (16, 1)]
        ):
            assert detect_render_profile({"workers": 3}, probe_hw=False).max_workers == 3
            assert detect_render_profile({"workers": 3}, probe_hw=False).max_workers == 1
            cpu.assert_called_once()
    finally:
        rp._static_hardware.cache_clear()
