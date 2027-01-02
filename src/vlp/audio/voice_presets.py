"""Voice presets with cached Edge previews and public cloud voice demos."""

from __future__ import annotations

import asyncio
import copy
import os
import subprocess
import urllib.request
from pathlib import Path
from typing import Any

from vlp.audio.tts import GEMINI_VOICES

_PRESETS_BY_LANG: dict[str, list[dict[str, str]]] = {
    "mr": [
        {
            "id": "mr-aarohi-natural",
            "label": "Aarohi · Natural Teacher",
            "description": "Clear, calm, natural pace",
            "provider": "edge",
            "voice": "mr-IN-AarohiNeural",
            "rate": "+0%",
            "pitch": "+0Hz",
            "volume": "+0%",
            "sample_text": "नमस्कार मित्रांनो! आज आपण ही संकल्पना सोप्या उदाहरणातून समजून घेऊया.",
        },
        {
            "id": "mr-aarohi-warm",
            "label": "Aarohi · Warm & Gentle",
            "description": "Soft, unhurried pace for younger students",
            "provider": "edge",
            "voice": "mr-IN-AarohiNeural",
            "rate": "-6%",
            "pitch": "+4Hz",
            "volume": "+0%",
            "sample_text": "नमस्कार मित्रांनो! आज आपण ही संकल्पना सोप्या उदाहरणातून समजून घेऊया.",
        },
        {
            "id": "mr-aarohi-brisk",
            "label": "Aarohi · Brisk & Energetic",
            "description": "Upbeat pace great for quick revision",
            "provider": "edge",
            "voice": "mr-IN-AarohiNeural",
            "rate": "+10%",
            "pitch": "+0Hz",
            "volume": "+0%",
            "sample_text": "नमस्कार मित्रांनो! आज आपण ही संकल्पना सोप्या उदाहरणातून समजून घेऊया.",
        },
        {
            "id": "mr-manohar-natural",
            "label": "Manohar · Natural Teacher (Male)",
            "description": "Calm, steady male teacher voice",
            "provider": "edge",
            "voice": "mr-IN-ManoharNeural",
            "rate": "+0%",
            "pitch": "+0Hz",
            "volume": "+0%",
            "sample_text": "नमस्कार मित्रांनो! आज आपण ही संकल्पना सोप्या उदाहरणातून समजून घेऊया.",
        },
        {
            "id": "mr-manohar-clear",
            "label": "Manohar · Friendly & Clear (Male)",
            "description": "Slower pace with crisp articulation",
            "provider": "edge",
            "voice": "mr-IN-ManoharNeural",
            "rate": "-5%",
            "pitch": "+6Hz",
            "volume": "+0%",
            "sample_text": "नमस्कार मित्रांनो! आज आपण ही संकल्पना सोप्या उदाहरणातून समजून घेऊया.",
        },
    ],
    "en": [
        {
            "id": "en-neerja-natural",
            "label": "Neerja · Natural Teacher",
            "description": "Clear, calm Indian English pace",
            "provider": "edge",
            "voice": "en-IN-NeerjaNeural",
            "rate": "-5%",
            "pitch": "+0Hz",
            "volume": "+0%",
            "sample_text": "Hello students! Today we will learn this concept step by step.",
        },
        {
            "id": "en-neerja-expressive",
            "label": "Neerja · Expressive",
            "description": "Warm, engaging storytelling delivery",
            "provider": "edge",
            "voice": "en-IN-NeerjaExpressiveNeural",
            "rate": "+0%",
            "pitch": "+0Hz",
            "volume": "+0%",
            "sample_text": "Hello students! Today we will learn this concept step by step.",
        },
        {
            "id": "en-prabhat-natural",
            "label": "Prabhat · Natural Teacher (Male)",
            "description": "Calm, steady male teacher voice",
            "provider": "edge",
            "voice": "en-IN-PrabhatNeural",
            "rate": "-5%",
            "pitch": "+0Hz",
            "volume": "+0%",
            "sample_text": "Hello students! Today we will learn this concept step by step.",
        },
        {
            "id": "en-prabhat-brisk",
            "label": "Prabhat · Brisk & Clear (Male)",
            "description": "Slightly faster revision pace",
            "provider": "edge",
            "voice": "en-IN-PrabhatNeural",
            "rate": "+5%",
            "pitch": "+0Hz",
            "volume": "+0%",
            "sample_text": "Hello students! Today we will learn this concept step by step.",
        },
    ],
    "hi": [
        {
            "id": "hi-swara-natural",
            "label": "Swara · Natural Teacher",
            "description": "Clear, calm Hindi narration",
            "provider": "edge",
            "voice": "hi-IN-SwaraNeural",
            "rate": "+0%",
            "pitch": "+0Hz",
            "volume": "+0%",
            "sample_text": "नमस्कार बच्चों! आज हम यह विषय आसान उदाहरणों से समझेंगे।",
        },
        {
            "id": "hi-swara-warm",
            "label": "Swara · Warm & Gentle",
            "description": "Soft, unhurried pace for primary classes",
            "provider": "edge",
            "voice": "hi-IN-SwaraNeural",
            "rate": "-6%",
            "pitch": "+4Hz",
            "volume": "+0%",
            "sample_text": "नमस्कार बच्चों! आज हम यह विषय आसान उदाहरणों से समझेंगे।",
        },
        {
            "id": "hi-madhur-natural",
            "label": "Madhur · Natural Teacher (Male)",
            "description": "Calm, steady male teacher voice",
            "provider": "edge",
            "voice": "hi-IN-MadhurNeural",
            "rate": "+0%",
            "pitch": "+0Hz",
            "volume": "+0%",
            "sample_text": "नमस्कार बच्चों! आज हम यह विषय आसान उदाहरणों से समझेंगे।",
        },
        {
            "id": "hi-madhur-brisk",
            "label": "Madhur · Brisk & Clear (Male)",
            "description": "Upbeat revision pace",
            "provider": "edge",
            "voice": "hi-IN-MadhurNeural",
            "rate": "+8%",
            "pitch": "+0Hz",
            "volume": "+0%",
            "sample_text": "नमस्कार बच्चों! आज हम यह विषय आसान उदाहरणों से समझेंगे।",
        },
    ],
}

_CLOUD_KEYS = {"gemini": "GEMINI_API_KEY", "google": "GOOGLE_TTS_API_KEY", "grok": "XAI_API_KEY"}


def missing_voice_key(provider: str) -> str:
    key = _CLOUD_KEYS.get(provider, "")
    return key if key and not os.getenv(key, "").strip() else ""


for _voice in ("Chirp3-HD-Charon", "Chirp3-HD-Fenrir", "Chirp3-HD-Orus", "Wavenet-B"):
    _PRESETS_BY_LANG["mr"].append({
        **_PRESETS_BY_LANG["mr"][0], "id": "mr-google-" + _voice.lower(),
        "label": "Google · " + _voice, "voice": "mr-IN-" + _voice,
        "provider": "google", "description": "Free monthly quota, then paid",
    })
_PRESETS_BY_LANG["en"].append({
    **_PRESETS_BY_LANG["en"][0], "id": "en-grok-naksh", "label": "Grok · Naksh",
    "voice": "naksh", "provider": "grok", "description": "English · metered API", "rate": "+0%",
})

_PRESETS_BY_LANG["mr"][:0] = [
    {**_PRESETS_BY_LANG["mr"][0], "id": "mr-gemini-" + name.lower(), "provider": "gemini",
     "voice": name, "label": "Gemini · " + name, "description": tone}
    for name, tone in zip(GEMINI_VOICES, ("Firm", "Informative", "Smooth", "Steady", "Energetic", "Warm"), strict=True)
]
_PRESETS_BY_LANG["mr"].insert(0, {
    "id": "mr-edge-default",
    "label": "Default · Edge TTS (Aarohi)",
    "description": "Free default voice · +10% pace, +0Hz pitch (zero quota)",
    "provider": "edge",
    "voice": "mr-IN-AarohiNeural",
    "rate": "+10%",
    "pitch": "+0Hz",
    "volume": "+0%",
    "sample_text": "नमस्कार मित्रांनो! आज आपण ही संकल्पना सोप्या उदाहरणातून समजून घेऊया.",
})
_PRESETS_BY_LANG["en"].insert(0, {
    "id": "en-edge-default",
    "label": "Default · Edge TTS (Neerja)",
    "description": "Free default Indian English voice (zero quota)",
    "provider": "edge",
    "voice": "en-IN-NeerjaNeural",
    "rate": "-5%",
    "pitch": "+0Hz",
    "volume": "+0%",
    "sample_text": "Hello students! Today we will learn this concept step by step.",
})
_PRESETS_BY_LANG["hi"].insert(0, {
    "id": "hi-edge-default",
    "label": "Default · Edge TTS (Swara)",
    "description": "Free default Hindi voice (zero quota)",
    "provider": "edge",
    "voice": "hi-IN-SwaraNeural",
    "rate": "+0%",
    "pitch": "+0Hz",
    "volume": "+0%",
    "sample_text": "नमस्कार बच्चों! आज हम यह विषय आसान उदाहरणों से समझेंगे।",
})

_PRESET_INDEX: dict[str, dict[str, str]] = {
    item["id"]: {**item, "lang": lang}
    for lang, items in _PRESETS_BY_LANG.items()
    for item in items
}


def list_voice_presets(lang: str = "mr") -> list[dict[str, str]]:
    """Return curated voice presets for a language (falls back to English)."""
    key = (lang or "en").strip().lower()[:2]
    items = _PRESETS_BY_LANG.get(key) or _PRESETS_BY_LANG["en"]
    return [{**item, "missing_key": missing_voice_key(item["provider"])} for item in items]


def get_voice_preset(preset_id: str) -> dict[str, str] | None:
    """Look up a voice preset by ID."""
    item = _PRESET_INDEX.get((preset_id or "").strip())
    return dict(item) if item is not None else None


def apply_voice_preset(style: dict[str, Any], lang: str, preset_id: str) -> dict[str, Any]:
    """Return a copy of ``style`` with ``style['voices'][lang]`` set to the given preset."""
    preset = get_voice_preset(preset_id)
    if preset is None:
        return copy.deepcopy(style)
    updated = copy.deepcopy(style)
    voices = updated.setdefault("voices", {})
    if not isinstance(voices, dict):
        voices = {}
        updated["voices"] = voices
    existing = voices.get(lang)
    merged: dict[str, Any] = dict(existing) if isinstance(existing, dict) else {}
    merged.update({
        "provider": preset["provider"],
        "voice": preset["voice"],
        "rate": preset["rate"],
        "pitch": preset["pitch"],
        "volume": preset["volume"],
    })
    voices[lang] = merged
    return updated


def render_voice_preview_mp3(preset_id: str, cache_dir: Path | None = None) -> bytes:
    """Synthesize (and cache on disk) a short MP3 sample for ``preset_id``."""
    preset = get_voice_preset(preset_id)
    if preset is None:
        raise ValueError(f"Unknown voice preset '{preset_id}'.")
    disk_path: Path | None = None
    if cache_dir is not None:
        disk_path = cache_dir / f"{preset['id']}.mp3"
        if disk_path.is_file() and not disk_path.is_symlink():
            data = disk_path.read_bytes()
            if data:
                return data
    if preset["provider"] == "gemini":
        if cache_dir is None or len(cache_dir.parents) < 2:
            raise ValueError("Gemini preview folder unavailable")
        sample = cache_dir.parents[1] / "voice-audition" / "gemini" / (preset["voice"] + ".wav")
        if not sample.is_file() or sample.is_symlink():
            raise ValueError("Local Gemini preview not installed")
        return subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(sample), "-f", "mp3", "pipe:1"],
            stdout=subprocess.PIPE, check=True, timeout=20,
        ).stdout
    import edge_tts

    from vlp.audio.tts import marathi_tts_readable

    text = marathi_tts_readable(preset["sample_text"], preset["voice"])

    async def _run() -> bytes:
        comm = edge_tts.Communicate(
            text,
            preset["voice"],
            rate=preset["rate"],
            pitch=preset["pitch"],
            volume=preset["volume"],
            connect_timeout=15,
            receive_timeout=30,
        )
        chunks = bytearray()
        async for chunk in comm.stream():
            if chunk.get("type") == "audio" and chunk.get("data"):
                chunks.extend(chunk["data"])
        return bytes(chunks)

    # Preview requests must never spend cloud synthesis credits.
    if preset["provider"] == "google":
        url = "https://docs.cloud.google.com/static/text-to-speech/docs/audio/" + preset["voice"] + ".wav"
        with urllib.request.urlopen(url, timeout=20) as response:
            audio = subprocess.run(
                ["ffmpeg", "-v", "error", "-f", "wav", "-i", "pipe:0", "-f", "mp3", "pipe:1"],
                input=response.read(), stdout=subprocess.PIPE, check=True, timeout=20,
            ).stdout
    elif preset["provider"] == "grok":
        with urllib.request.urlopen("https://docs.x.ai/assets/audio/voice_naksh.mp3", timeout=20) as response:
            audio = response.read()
    else:
        audio = asyncio.run(_run())
    if disk_path is not None and audio:
        try:
            disk_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = disk_path.with_suffix(".tmp")
            tmp.write_bytes(audio)
            tmp.replace(disk_path)
        except OSError:
            pass
    return audio
