"""YouTube upload: OAuth, resumable checkpointed upload, playlist, thumbnail, captions, idempotency.

Safety rules enforced here:
* only `approved` episodes whose final.mp4 hash equals the approved hash are uploaded;
* privacy defaults to the channel config (unlisted unless changed); public needs allow_public in
  the channel config AND --allow-public on the command line;
* madeForKids comes from config only (validated: no default);
* the upload session is checkpointed before any bytes are sent; a lost response is recovered by
  the marker tag via the channel's uploads playlist (1 quota unit) instead of uploading twice;
* an uploaded episode is frozen, so regenerating it never uploads a duplicate.
"""

from __future__ import annotations

import contextlib
import json
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from vlp.config import user_dir
from vlp.delivery.publish import limit_errors
from vlp.manifest import EpisodeState
from vlp.util import atomic_write_json, log, read_json

SCOPES = ["https://www.googleapis.com/auth/youtube.force-ssl"]  # insert, playlist, thumbnail, captions
THUMB_MAX = 2 * 1024 * 1024
DEFAULT_COSTS = {"list": 1, "videos.insert": 1600, "playlistItems.insert": 50, "thumbnails.set": 50,
                 "captions.insert": 400}


class UploadError(RuntimeError):
    pass


class QuotaExceeded(UploadError):
    pass


def http_status(exc: BaseException) -> int | None:
    status = getattr(exc, "status_code", None)
    resp = getattr(exc, "resp", None)
    if status is None and resp is not None:
        status = getattr(resp, "status", None)
    return int(status) if status is not None else None


def is_quota_error(exc: BaseException) -> bool:
    return http_status(exc) == 403 and "quota" in str(exc).lower()


class Quota:
    """Counts our own API usage per Pacific-time day (when YouTube resets quota)."""

    def __init__(self, path: Path, cfg: dict[str, Any]):
        self.path = path
        self.daily_units = int(cfg.get("daily_units", 10000))
        self.daily_inserts = int(cfg.get("daily_video_inserts", 100))
        self.costs = {**DEFAULT_COSTS, **cfg.get("costs", {})}
        self.day = datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()
        data = read_json(path) if path.is_file() else {}
        self.used = data.get(self.day, {"units": 0, "inserts": 0})

    def episode_cost(self, captions: bool) -> int:
        return (self.costs["videos.insert"] + self.costs["playlistItems.insert"] + self.costs["thumbnails.set"]
                + (self.costs["captions.insert"] if captions else 0) + 8 * self.costs["list"])

    def check(self, units: int, insert: bool = False) -> None:
        if self.used["units"] + units > self.daily_units:
            raise QuotaExceeded(f"quota: {self.used['units']}+{units} units would exceed the daily {self.daily_units}. "
                                "Stopped cleanly; run again after midnight Pacific time.")
        if insert and self.used["inserts"] + 1 > self.daily_inserts:
            raise QuotaExceeded(f"quota: daily video upload limit ({self.daily_inserts}) reached")

    def spend(self, op: str, insert: bool = False) -> None:
        self.used["units"] += int(self.costs.get(op, self.costs["list"]))
        self.used["inserts"] += 1 if insert else 0
        data = read_json(self.path) if self.path.is_file() else {}
        data[self.day] = self.used
        atomic_write_json(self.path, data)


class CheckpointedTransport:
    """Save the resumable session URI before YouTube receives any video bytes."""

    def __init__(self, transport: Any, on_session: Callable[[str], None], known: str | None):
        self.transport = transport
        self.on_session = on_session
        self.known = known

    def request(self, uri: str, method: str = "GET", *args: Any, **kwargs: Any) -> Any:
        if method == "PUT" and uri != self.known:
            self.known = uri
            self.on_session(uri)
        return self.transport.request(uri, method, *args, **kwargs)

    def __getattr__(self, name: str) -> Any:
        return getattr(self.transport, name)


def default_media(path: str, mimetype: str, resumable: bool) -> Any:
    from googleapiclient.http import MediaFileUpload

    return MediaFileUpload(path, mimetype=mimetype, resumable=resumable,
                           chunksize=8 * 1024 * 1024 if resumable else -1)


class Uploader:
    def __init__(self, youtube: Any, channel: dict[str, Any], save: Callable[[], None], quota: Quota,
                 media: Callable[[str, str, bool], Any] = default_media):
        self.yt = youtube
        self.channel = channel
        self.cfg = channel["youtube"]
        self.save = save
        self.quota = quota
        self.media = media

    # ---- lookups
    def _exec(self, request: Any, op: str = "list") -> Any:
        try:
            result = request.execute(num_retries=3)
        except Exception as exc:
            if is_quota_error(exc):
                raise QuotaExceeded(f"YouTube says quota exceeded during {op}") from exc
            raise
        self.quota.spend(op)
        return result

    def verify_channel(self) -> str:
        mine = self._exec(self.yt.channels().list(part="id,contentDetails", mine=True))["items"]
        if not mine:
            raise UploadError("the authorised Google account has no YouTube channel")
        want = self.cfg.get("channel_id")
        if not want and self.cfg.get("handle"):
            target = self._exec(self.yt.channels().list(part="id", forHandle=self.cfg["handle"]))["items"]
            want = target[0]["id"] if target else None
            if not want:
                raise UploadError(f"channel handle {self.cfg['handle']} not found")
        if want and want not in {c["id"] for c in mine}:
            raise UploadError("the signed-in account does not own the configured channel. Run `vlp auth --reset` "
                              "and sign in with the channel's account.")
        self._uploads = mine[0]["contentDetails"]["relatedPlaylists"]["uploads"]
        return mine[0]["id"]

    def playlist_id(self, title: str | None, explicit: str | None) -> str | None:
        if explicit:
            return explicit
        if not title:
            return None
        req = self.yt.playlists().list(part="snippet", mine=True, maxResults=50)
        found = []
        while req is not None:
            page = self._exec(req)
            found += [p["id"] for p in page["items"] if p["snippet"]["title"].strip() == title.strip()]
            req = self.yt.playlists().list_next(req, page)
        if len(found) != 1:
            raise UploadError(f"expected exactly one playlist titled '{title}', found {len(found)}. "
                              "Create it in YouTube Studio or set playlist_id in the series file.")
        return found[0]

    def find_by_tag(self, tag: str) -> str | None:
        page = self._exec(self.yt.playlistItems().list(part="contentDetails", playlistId=self._uploads, maxResults=50))
        ids = [i["contentDetails"]["videoId"] for i in page.get("items", [])]
        if not ids:
            return None
        vids = self._exec(self.yt.videos().list(part="snippet", id=",".join(ids)))
        matches = [v["id"] for v in vids.get("items", []) if tag in v["snippet"].get("tags", [])]
        return matches[0] if len(matches) == 1 else None

    # ---- main
    def body(self, meta: dict[str, Any], privacy: str, tag: str) -> dict[str, Any]:
        status: dict[str, Any] = {"privacyStatus": privacy, "selfDeclaredMadeForKids": bool(self.cfg["made_for_kids"])}
        if self.cfg.get("contains_synthetic_media") is not None:
            status["containsSyntheticMedia"] = bool(self.cfg["contains_synthetic_media"])
        return {"snippet": {"title": meta["title"], "description": meta["description"],
                            "tags": [*meta["tags"], tag], "categoryId": str(self.cfg["category_id"]),
                            "defaultLanguage": self.cfg["default_language"],
                            "defaultAudioLanguage": self.cfg["default_audio_language"]},
                "status": status}

    def upload(self, ep: EpisodeState, files: dict[str, Path], meta: dict[str, Any], video_sha256: str, privacy: str,
               playlist: str | None, playlist_id: str | None = None, bundle_sha256: str | None = None) -> str:
        if not ep.imported:
            providers = meta.get("tts_providers")
            provider = meta.get("tts_provider")
            if (
                meta.get("preview_only") is not False
                or not isinstance(providers, list) or not providers
                or any(not isinstance(item, str) or item not in {"edge", "google", "gemini", "grok", "elevenlabs"}
                       for item in providers)
                or providers != sorted(set(providers))
                or provider != (providers[0] if len(providers) == 1 else "mixed")
            ):
                raise UploadError(
                    "render voice is preview-only or its provenance is unavailable; re-render with a publishable voice"
                )
        ep.require_uploadable(video_sha256, bundle_sha256)
        errs = limit_errors(meta["title"], meta["description"], meta["tags"] + [f"vlp-{video_sha256[:16]}"])
        if errs:
            raise UploadError("metadata breaks YouTube limits: " + "; ".join(errs))
        st = ep.data.setdefault("upload", {})
        if st:
            if st.get("video_sha256") != video_sha256:
                raise UploadError("an unfinished upload exists for a different video. Restore that video or run "
                                  f"`vlp upload --abandon {ep.id}` after checking YouTube Studio.")
            if st.get("privacy") != privacy:
                raise UploadError(f"resume this upload with --privacy {st['privacy']}")
        else:
            st.update({"video_sha256": video_sha256, "privacy": privacy, "tag": f"vlp-{video_sha256[:16]}", "steps": {}})
        captions = files.get("captions") if self.cfg.get("upload_captions", True) else None
        if not st.get("video_id"):
            self.quota.check(self.quota.episode_cost(bool(captions)), insert=True)
        self.verify_channel()
        if not st.get("video_id"):
            st["video_id"] = self._insert(st, files["video"], meta, privacy)
            st.pop("session_uri", None)
            self.save()
        vid = st["video_id"]
        pl = self.playlist_id(playlist, playlist_id)
        if pl and not st["steps"].get("playlist"):
            existing = self._exec(self.yt.playlistItems().list(part="id", playlistId=pl, videoId=vid))
            if not existing.get("items"):
                self._exec(self.yt.playlistItems().insert(part="snippet", body={"snippet": {
                    "playlistId": pl, "resourceId": {"kind": "youtube#video", "videoId": vid}}}), "playlistItems.insert")
            st["steps"]["playlist"] = pl
            self.save()
        thumb = files.get("thumbnail")
        if thumb and not st["steps"].get("thumbnail"):
            if thumb.stat().st_size > THUMB_MAX:
                raise UploadError(f"thumbnail {thumb.name} is over 2 MB")
            mime = "image/png" if thumb.suffix.lower() == ".png" else "image/jpeg"
            try:
                self._exec(self.yt.thumbnails().set(videoId=vid, media_body=self.media(str(thumb), mime, False)),
                           "thumbnails.set")
            except QuotaExceeded:
                raise
            except Exception as exc:
                raise UploadError(f"thumbnail upload failed ({exc}). Custom thumbnails need a verified channel. "
                                  "Re-run `vlp upload` to retry; the video will not be uploaded again.") from exc
            st["steps"]["thumbnail"] = True
            self.save()
        if captions and captions.is_file() and not st["steps"].get("captions"):
            self._exec(self.yt.captions().insert(part="snippet", body={"snippet": {
                "videoId": vid, "language": self.cfg["default_audio_language"],
                "name": self.cfg.get("captions_name", ""), "isDraft": False}},
                media_body=self.media(str(captions), "application/octet-stream", False)), "captions.insert")
            st["steps"]["captions"] = True
            self.save()
        st["complete"] = True
        ep.mark_uploaded(vid)
        self.save()
        return vid

    def _insert(self, st: dict[str, Any], video: Path, meta: dict[str, Any], privacy: str) -> str:
        if st.get("insert_started") and not st.get("session_uri"):
            # We crashed after starting but before YouTube gave a session: check before re-sending.
            found = self.find_by_tag(st["tag"])
            if found:
                log.info("recovered earlier upload %s by tag", found)
                return found
        st["insert_started"] = True
        self.save()
        request = self.yt.videos().insert(part="snippet,status", body=self.body(meta, privacy, st["tag"]),
                                          media_body=self.media(str(video), "video/mp4", True))
        if st.get("session_uri"):
            request.resumable_uri = st["session_uri"]
            if hasattr(request, "_in_error_state"):
                request._in_error_state = True  # probe server progress before resending bytes

        def on_session(uri: str) -> None:
            st["session_uri"] = uri
            self.save()

        transport = CheckpointedTransport(getattr(request, "http", None), on_session, st.get("session_uri"))
        result = None
        while result is None:
            try:
                progress, result = request.next_chunk(http=transport, num_retries=3)
            except Exception as exc:
                status = http_status(exc)
                if is_quota_error(exc):
                    raise QuotaExceeded("YouTube says the upload quota is exceeded") from exc
                if status in (404, 410) and st.get("session_uri"):
                    found = self.find_by_tag(st["tag"])
                    if found:
                        return found
                    raise UploadError("the upload session expired and the video could not be found by its tag. "
                                      "A second upload is suppressed: check YouTube Studio, then run "
                                      "`vlp upload --abandon EP` to allow a fresh upload.") from exc
                raise UploadError(f"YouTube upload failed (HTTP {status}): {exc}") from exc
            if progress:
                log.info("upload %.0f%%", progress.progress() * 100)
        self.quota.spend("videos.insert", insert=True)
        return str(result["id"])


# ---- OAuth (real client)
def build_client(channel: dict[str, Any], reset: bool = False, *, interactive: bool = True) -> Any:
    """Authorised YouTube client. `interactive=False` (dashboard publishing) never opens a browser sign-in."""
    import httplib2
    from google.auth.exceptions import RefreshError
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_httplib2 import AuthorizedHttp
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    folder = user_dir()
    folder.mkdir(parents=True, exist_ok=True)
    yt = channel["youtube"]
    secrets = Path(yt.get("oauth_client_file") or folder / "client_secret.json").expanduser()
    token = folder / f"token-{yt.get('handle', 'default').lstrip('@')}.json"
    if reset:
        token.unlink(missing_ok=True)
    creds = Credentials.from_authorized_user_file(str(token), SCOPES) if token.is_file() else None
    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
        except RefreshError:
            log.warning("saved YouTube token was revoked or expired (Testing-mode tokens last 7 days); signing in again")
            token.unlink(missing_ok=True)
            creds = None
    if not creds or not creds.valid:
        if not interactive:
            raise UploadError("YouTube sign-in is missing or expired. Run `vlp auth` in a terminal.")
        if not secrets.is_file():
            raise UploadError(f"OAuth client file not found: {secrets}. Download a 'Desktop app' OAuth client from "
                              "Google Cloud Console and save it there (see README, 'First upload').")
        flow = InstalledAppFlow.from_client_secrets_file(str(secrets), SCOPES)
        creds = flow.run_local_server(port=0, open_browser=True)
    from vlp.util import atomic_write_text

    atomic_write_text(token, creds.to_json())
    with contextlib.suppress(OSError):
        token.chmod(0o600)
    http = AuthorizedHttp(creds, http=httplib2.Http(timeout=120))
    return build("youtube", "v3", http=http, cache_discovery=False)


def dry_run_report(meta: dict[str, Any], body: dict[str, Any], files: dict[str, Path], playlist: str | None,
                   status: str | None = None) -> str:
    return ("DRY RUN: " + (f"Status: {status}\n" if status else "") + "would call videos.insert(part=snippet,status) with\n"
            + json.dumps(body, ensure_ascii=False, indent=1)
            + f"\nmedia={files['video']}\nthen playlistItems.insert(playlist={playlist}), "
              f"thumbnails.set({files.get('thumbnail')}), captions.insert({files.get('captions')})")
