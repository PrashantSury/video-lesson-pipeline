"""Hardware-aware render profile selection (zero external dependencies).

Inspects CPU logical threads, total/available RAM, and (optionally) ffmpeg hardware H.264
encoders to pick a safe, fast ``preset`` and parallel chunk ``max_workers`` count without
overloading laptops or low-RAM machines.
"""

from __future__ import annotations

import ctypes
import os
import re
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

_HW_ENCODERS: tuple[str, ...] = ("h264_qsv", "h264_nvenc", "h264_videotoolbox", "h264_amf")
_VALID_PRESETS = frozenset(
    {"ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow"}
)


@dataclass(frozen=True)
class RenderProfile:
    cpu_count: int
    total_ram_gb: float | None
    available_ram_gb: float | None
    preset: str
    max_workers: int
    hw_encoders: tuple[str, ...]
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "cpu_count": self.cpu_count,
            "total_ram_gb": self.total_ram_gb,
            "available_ram_gb": self.available_ram_gb,
            "preset": self.preset,
            "max_workers": self.max_workers,
            "hw_encoders": list(self.hw_encoders),
            "reason": self.reason,
        }


class _MemoryStatusEx(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def _memory_gb() -> tuple[float | None, float | None]:
    """Return (total_ram_gb, available_ram_gb) using stdlib only."""
    if os.name == "nt":
        status = _MemoryStatusEx()
        status.dwLength = ctypes.sizeof(_MemoryStatusEx)
        try:
            windll = getattr(ctypes, "windll", None)
            if windll is not None and windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                gib = float(1024**3)
                return round(status.ullTotalPhys / gib, 2), round(status.ullAvailPhys / gib, 2)
        except (OSError, ValueError, AttributeError):
            pass
        return None, None

    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        try:
            text = meminfo.read_text(encoding="utf-8")
            total_m = re.search(r"^MemTotal:\s+(\d+)\s+kB", text, re.M)
            avail_m = re.search(r"^MemAvailable:\s+(\d+)\s+kB", text, re.M)
            gib_kb = float(1024**2)
            total = round(int(total_m.group(1)) / gib_kb, 2) if total_m else None
            avail = round(int(avail_m.group(1)) / gib_kb, 2) if avail_m else None
            return total, avail
        except (OSError, ValueError):
            return None, None

    return None, None


@lru_cache(maxsize=1)
def detect_hw_encoders() -> tuple[str, ...]:
    """Probe ffmpeg once for available hardware H.264 encoders (read-only, never fails)."""
    try:
        res = subprocess.run(
            ["ffmpeg", "-hide_banner", "-encoders"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ()
    out = res.stdout or ""
    return tuple(enc for enc in _HW_ENCODERS if re.search(rf"\b{re.escape(enc)}\b", out))


def _choose_workers(
    cpu_count: int,
    total_ram_gb: float | None,
    available_ram_gb: float | None,
) -> tuple[int, str]:
    if cpu_count <= 2:
        return 1, f"low CPU count ({cpu_count})"
    if available_ram_gb is not None and available_ram_gb < 2.5:
        return 1, f"low free RAM ({available_ram_gb:.1f} GB)"
    if total_ram_gb is not None and total_ram_gb < 6.0:
        return 1, f"low total RAM ({total_ram_gb:.1f} GB)"
    if cpu_count >= 14 and (total_ram_gb is None or total_ram_gb >= 24.0):
        workers = min(4, max(2, cpu_count // 4))
        return workers, f"workstation ({cpu_count} threads, {total_ram_gb or '?'} GB RAM)"
    return 2, f"balanced laptop/desktop ({cpu_count} threads, {total_ram_gb or '?'} GB RAM)"


def _parse_worker_override(raw: Any) -> int | None:
    if raw is None:
        return None
    if isinstance(raw, bool):
        return None
    s = str(raw).strip().lower()
    if not s or s == "auto":
        return None
    try:
        val = int(s)
    except ValueError:
        return None
    return max(1, min(8, val))


@lru_cache(maxsize=1)
def _static_hardware() -> tuple[int, float | None]:
    return os.cpu_count() or 1, _memory_gb()[0]


def detect_render_profile(
    video_cfg: dict[str, Any] | None = None,
    *,
    cpu_count: int | None = None,
    total_ram_gb: float | None = None,
    available_ram_gb: float | None = None,
    probe_hw: bool = True,
) -> RenderProfile:
    """Resolve optimal preset and chunk parallelism from hardware + explicit config/env overrides."""
    cfg = video_cfg if isinstance(video_cfg, dict) else {}
    cpus = max(1, int(cpu_count if cpu_count is not None else _static_hardware()[0]))
    if total_ram_gb is None and available_ram_gb is None:
        total_ram_gb = _static_hardware()[1]
        available_ram_gb = _memory_gb()[1]

    auto_workers, reason = _choose_workers(cpus, total_ram_gb, available_ram_gb)
    env_workers = _parse_worker_override(os.environ.get("VLP_RENDER_WORKERS"))
    cfg_workers = _parse_worker_override(cfg.get("workers"))
    if available_ram_gb is not None and available_ram_gb < 2.5:
        max_workers = 1
    elif env_workers is not None:
        max_workers = env_workers
        reason = f"env VLP_RENDER_WORKERS={env_workers}"
    elif cfg_workers is not None:
        max_workers = cfg_workers
        reason = f"config video.workers={cfg_workers}"
    else:
        max_workers = auto_workers

    env_preset = str(os.environ.get("VLP_VIDEO_PRESET") or "").strip().lower()
    cfg_preset = str(cfg.get("preset") or "").strip().lower()
    if env_preset in _VALID_PRESETS:
        preset = env_preset
    elif cfg_preset in _VALID_PRESETS and cfg_preset != "auto":
        preset = cfg_preset
    else:
        preset = "veryfast"

    hw = detect_hw_encoders() if probe_hw else ()
    return RenderProfile(
        cpu_count=cpus,
        total_ram_gb=total_ram_gb,
        available_ram_gb=available_ram_gb,
        preset=preset,
        max_workers=max_workers,
        hw_encoders=hw,
        reason=reason,
    )
