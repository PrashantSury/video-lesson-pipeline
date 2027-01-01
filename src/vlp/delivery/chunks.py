"""Chunk-level editing: one slide = one chunk = one standalone MP4, cached and stitched.

    output/<series>/<ep>/chunks/
        01_hook.mp4  02_steps.mp4 ...   one playable MP4 per slide (same size, fps, codec settings)
        manifest.json                   hash, timing, frames, encoder signature and layout report per chunk
        custom/<id>.mp4|.wav|.json      replacement clips (`vlp chunks replace`), already normalised
        concat.txt                      the stream-copy join list used to build final.mp4

A chunk's *hash* covers what decides its pixels and its length: the slide JSON, the lesson's header, labels,
theme and transliteration, the style (video, fonts, voices, pauses...), the TTS provider and the vlp version.
It does not cover the chunk's position, so moving slides around reuses cached chunks. The background music,
the loudness pass and the captions are rebuilt over the whole episode every time final.mp4 is stitched.
"""

from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image

from vlp import __version__
from vlp.audio.tts import SR
from vlp.lessons.lesson import LessonError
from vlp.render.compositor import audio_args, encode_args
from vlp.render.theme import theme_shows_progress
from vlp.util import atomic_write_json, now_iso, read_json, sha256_file, sha256_json

LAYOUT_REVISION = 3  # multilingual reading, sequence and vocabulary icons change rendered pixels


def local_segment(segment: dict[str, Any], origin: float) -> dict[str, Any]:
    """Keep narration and word boundaries on the same chunk clock, preserving the episode timeline."""
    result = dict(segment)
    for key in ("t0", "t1"):
        if key in segment:
            result[key] = round(float(segment[key]) - origin, 4)
    if isinstance(segment.get("words"), list):
        result["words"] = [local_segment(w, origin) for w in segment["words"] if isinstance(w, dict)]
    return result

MANIFEST_VERSION = 1
CHUNK_DOC = 1
ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
# style sections that do not change a chunk's pixels or length (music, loudness and QA are whole-episode)
_NOT_IN_HASH = ("music", "loudness", "qa")


class ChunkError(LessonError):
    pass


@dataclass
class ChunkInfo:
    index: int  # 1-based
    id: str
    kind: str
    title: str
    slide: dict[str, Any]


def slug(text: str, limit: int = 20) -> str:
    """ASCII slug, or "" when the text has nothing usable (non-Latin script, or only digits and symbols)."""
    s = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")[:limit].strip("-")
    return s if len(s) >= 3 and re.search("[a-z]", s) else ""


def title_of(slide: dict[str, Any]) -> str:
    for key in ("title", "heading", "q", "tag"):
        if slide.get(key):
            return " ".join(str(slide[key]).split())
    return str(slide.get("kind", ""))


def derive(slides: list[dict[str, Any]]) -> list[ChunkInfo]:
    """Index every slide and give it a stable id: its own `id` field, else `<kind>[-<slug of its title>]`."""
    used: set[str] = set()
    out: list[ChunkInfo] = []
    for n, slide in enumerate(slides, 1):
        kind = str(slide.get("kind", "slide"))
        if slide.get("id"):
            base = str(slide["id"])
        else:
            tail = next((s for s in (slug(slide.get(k, "")) for k in ("title", "heading", "tag", "q")) if s and s != kind), "")
            base = f"{kind}-{tail}" if tail else kind
        cid, k = base, 2
        while cid in used:
            cid, k = f"{base}-{k}", k + 1
        used.add(cid)
        out.append(ChunkInfo(n, cid, kind, title_of(slide), slide))
    return out


def resolve(selector: str, infos: list[ChunkInfo]) -> ChunkInfo:
    """A chunk by 1-based index ('3', '03') or by id."""
    sel = str(selector).strip()
    for info in infos:
        if info.id == sel:
            return info
    if sel.isdigit() and 1 <= int(sel) <= len(infos):
        return infos[int(sel) - 1]
    known = ", ".join(f"{i.index}={i.id}" for i in infos)
    raise ChunkError(f"no chunk '{selector}'. Chunks: {known}")


def file_name(info: ChunkInfo, total: int) -> str:
    return f"{info.index:0{max(2, len(str(total)))}d}_{info.id}.mp4"


def hash_context(lesson_data: dict[str, Any], style: dict[str, Any], theme: str, logo: Path | None,
                 tts_provider: str | None) -> dict[str, Any]:
    ctx = {"v": __version__, "layout_revision": LAYOUT_REVISION, "theme": theme, "tts": tts_provider or "",
           "lesson": {k: lesson_data.get(k) for k in ("language", "header", "labels", "translit", "spoken_mr", "theme")},
           "style": {k: v for k, v in style.items() if k not in _NOT_IN_HASH},
           "logo": sha256_file(logo) if logo and logo.is_file() else ""}
    if theme_shows_progress(theme):  # the "03 / 08" counter and bar make a slide's picture depend on its place
        ctx["progress"] = len(lesson_data.get("slides") or [])
    return ctx


def chunk_hash(info: ChunkInfo, ctx: dict[str, Any], first: bool, last: bool) -> str:
    """Hash of everything that decides this slide's video and length. First/last matter: the first chunk
    carries the lead-in and the last one the tail. Position only counts for themes that draw a progress bar."""
    where = {"pos": info.index} if ctx.get("progress") else {}
    if info.slide.get("why_steps"):
        where["answer_banner_revision"] = 1
    return sha256_json({"ctx": ctx, "slide": info.slide, "first": first, "last": last, **where})


def custom_hash(clip_sha: str, ctx: dict[str, Any]) -> str:
    return sha256_json({"custom": clip_sha, "v": __version__, "video": ctx["style"].get("video")})


# ---------------------------------------------------------------- manifest
def manifest_path(cdir: Path) -> Path:
    return cdir / "manifest.json"


def load_manifest(cdir: Path) -> dict[str, Any]:
    try:
        data = read_json(manifest_path(cdir))
        if data.get("version") == MANIFEST_VERSION:
            return data
    except (OSError, ValueError):
        pass
    return {"version": MANIFEST_VERSION, "chunks": [], "stitched": None}


def save_manifest(cdir: Path, data: dict[str, Any]) -> None:
    cdir.mkdir(parents=True, exist_ok=True)
    atomic_write_json(manifest_path(cdir), data)


def merge_layout(reports: list[dict[str, Any]]) -> dict[str, Any]:
    """Combine per-chunk render reports (chunks that were not re-rendered contribute their cached report)."""
    out: dict[str, Any] = {"missing_glyphs": {}, "drawn_symbols": {}, "fallback_font_chars": {}, "overflow": []}
    for r in reports:
        for ch, where in (r.get("missing_glyphs") or {}).items():
            out["missing_glyphs"].setdefault(ch, []).extend(w for w in where if w not in out["missing_glyphs"][ch])
        for ch, n in (r.get("drawn_symbols") or {}).items():
            out["drawn_symbols"][ch] = out["drawn_symbols"].get(ch, 0) + n
        out["fallback_font_chars"].update(r.get("fallback_font_chars") or {})
        out["overflow"].extend(r.get("overflow") or [])
    return out


# ---------------------------------------------------------------- custom (replacement) clips
def custom_dir(cdir: Path) -> Path:
    return cdir / "custom"


def load_custom(cdir: Path) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for js in sorted(custom_dir(cdir).glob("*.json")):
        info = read_json(js)
        if (js.with_suffix(".mp4")).is_file() and js.with_suffix(".wav").is_file():
            out[js.stem] = info
    return out


def drop_custom(cdir: Path, cid: str) -> bool:
    found = False
    for ext in (".json", ".mp4", ".wav"):
        p = custom_dir(cdir) / f"{cid}{ext}"
        if p.is_file():
            p.unlink()
            found = True
    return found


def _run(cmd: list[str], timeout: int = 3600) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)


def probe_enc(path: Path) -> dict[str, Any]:
    """Encoder signature of a chunk: chunks can be joined by stream copy only if these all match."""
    r = _run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
              "stream=codec_name,profile,width,height,pix_fmt,r_frame_rate,nb_frames", "-of", "json", str(path)], 120)
    if r.returncode:
        raise ChunkError(f"cannot read {path}: {r.stderr.strip()[-200:]}")
    streams = json.loads(r.stdout)["streams"]
    if not streams:
        raise ChunkError(f"{path} has no video stream")
    s = streams[0]
    return {k: s.get(k) for k in ("codec_name", "profile", "width", "height", "pix_fmt", "r_frame_rate")} | {
        "frames": int(s["nb_frames"]) if str(s.get("nb_frames", "")).isdigit() else None}


def signature(enc: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in enc.items() if k != "frames"}


def media_duration(path: Path) -> float:
    r = _run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)], 120)
    try:
        return float(r.stdout.strip())
    except ValueError as exc:
        raise ChunkError(f"cannot read {path}: {r.stderr.strip()[-200:]}") from exc


def normalise_clip(src: Path, cid: str, cdir: Path, video: dict[str, Any]) -> dict[str, Any]:
    """Transcode an external clip to the episode's exact video format (size with white padding, fps, yuv420p,
    the same x264 settings, AAC mono 48 kHz) and keep its sound as a wav for the final mix.
    A clip with no audio gets silence. Returns the clip's record."""
    if not src.is_file():
        raise ChunkError(f"clip not found: {src}")
    w, h, fps = int(video["width"]), int(video["height"]), int(video["fps"])
    dur = media_duration(src)
    frames = max(1, int(dur * fps + 1e-6))
    secs = frames / fps
    dest = custom_dir(cdir)
    dest.mkdir(parents=True, exist_ok=True)
    vf = (f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=white,"
          f"setsar=1,fps={fps},format=yuv420p")
    has_audio = bool(_run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of",
                           "csv=p=0", str(src)], 120).stdout.strip())
    a_in = ["-i", str(src)] if has_audio else ["-f", "lavfi", "-t", f"{secs:.6f}", "-i", "anullsrc=r=48000:cl=mono"]
    amap = "0:a:0" if has_audio else "1:a:0"
    af = f"aresample=48000,aformat=channel_layouts=mono,apad,atrim=0:{secs:.6f}"
    mp4, wav = dest / f"{cid}.part.mp4", dest / f"{cid}.part.wav"
    cmd = ["ffmpeg", "-y", "-nostdin", "-loglevel", "error", "-i", str(src), *(a_in if not has_audio else []),
           "-map", "0:v:0", "-map", amap, "-vf", vf, "-af", af, *encode_args(video), *audio_args(video),
           "-frames:v", str(frames), "-t", f"{secs:.6f}", "-movflags", "+faststart", str(mp4)]
    r = _run(cmd)
    if r.returncode:
        raise ChunkError(f"could not transcode {src}: {r.stderr.strip()[-300:]}")
    r = _run(["ffmpeg", "-y", "-nostdin", "-loglevel", "error", "-i", str(mp4), "-vn", "-ac", "1", "-ar", str(SR),
              "-c:a", "pcm_s16le", str(wav)])
    if r.returncode:
        raise ChunkError(f"could not extract the clip's sound: {r.stderr.strip()[-300:]}")
    record = {"id": cid, "source": str(src), "source_sha256": sha256_file(src), "frames": frames,
              "duration": round(secs, 4), "had_audio": has_audio, "added": now_iso()}
    record["sha256"] = sha256_file(mp4)
    mp4.replace(dest / f"{cid}.mp4")
    wav.replace(dest / f"{cid}.wav")
    atomic_write_json(dest / f"{cid}.json", record)
    return record


# ---------------------------------------------------------------- stitching
def write_concat(cdir: Path, names: list[str]) -> Path:
    path = cdir / "concat.txt"
    path.write_text("".join(f"file '{n}'\n" for n in names), encoding="utf-8")
    return path


def stitch(cdir: Path, names: list[str], audio: Path, out: Path, total: float, video: dict[str, Any],
           copy: bool) -> None:
    """Join the chunk videos (stream copy when `copy`, else re-encode) and add the whole-episode audio."""
    listing = write_concat(cdir, names)
    tmp = out.with_suffix(".part.mp4")
    vcodec = ["-c:v", "copy"] if copy else encode_args(video)
    cmd = ["ffmpeg", "-y", "-nostdin", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
           "-i", str(audio), "-map", "0:v:0", "-map", "1:a:0", *vcodec, "-c:a", "aac", "-b:a", str(video["audio_bitrate"]),
           "-ar", "48000", "-t", f"{total:.4f}", "-movflags", "+faststart", str(tmp)]
    r = _run(cmd)
    if r.returncode:
        tmp.unlink(missing_ok=True)
        raise ChunkError(f"ffmpeg could not stitch the chunks: {r.stderr.strip()[-400:]}")
    tmp.replace(out)


def extract_frame(video: Path, t: float) -> Image.Image:
    r = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1",
                        "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True, timeout=120, check=False)
    if r.returncode or not r.stdout:
        raise ChunkError(f"could not read a frame at {t:.1f}s of {video}")
    return Image.open(io.BytesIO(r.stdout)).convert("RGB")


def prune(cdir: Path, keep: set[str]) -> list[str]:
    """Delete chunk mp4s that no manifest record points at any more (renamed, reordered or removed slides)."""
    gone = []
    for p in cdir.glob("*.mp4"):
        if p.name not in keep:
            p.unlink()
            gone.append(p.name)
    return gone


def copy_atomic(src: Path, dst: Path) -> None:
    tmp = dst.with_suffix(".tmp")
    shutil.copy2(src, tmp)
    tmp.replace(dst)


# ---------------------------------------------------------------- export / apply documents
def export_doc(ep_id: str, info: ChunkInfo) -> dict[str, Any]:
    return {"vlp_chunk": CHUNK_DOC, "episode": ep_id, "index": info.index, "id": info.id,
            "base_sha256": sha256_json(info.slide),
            "note": "Edit only the 'slide' object, then: vlp chunks apply --series <S> <ep> <this file>",
            "slide": info.slide}


def read_doc(path: Path) -> dict[str, Any]:
    """A chunk document. Accepts the exported form or a bare slide object."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except OSError as exc:
        raise ChunkError(f"cannot read {path}: {exc}") from exc
    except ValueError as exc:
        raise ChunkError(f"{path}: invalid JSON ({exc})") from exc
    if not isinstance(data, dict):
        raise ChunkError(f"{path}: expected a JSON object")
    if "slide" in data:
        if not isinstance(data["slide"], dict):
            raise ChunkError(f"{path}: 'slide' must be an object")
        return data
    if "kind" in data:
        return {"slide": data}
    raise ChunkError(f"{path}: neither a chunk document (with a 'slide') nor a slide (with a 'kind')")
