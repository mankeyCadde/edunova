"""Lesson video links from approved providers only (owner decision U33, Phase 7).

Videos are never uploaded to EduNova. A lesson stores an https link to YouTube or Vimeo; the
server recognises the video id with strict patterns and builds the embed URL itself, so the
browser never receives an arbitrary instructor-supplied URL to put in an <iframe>.

Accepted forms (https only, no user:password@, no port):
  YouTube  https://www.youtube.com/watch?v=ID · https://youtu.be/ID · https://www.youtube.com/embed/ID
           https://www.youtube.com/shorts/ID · https://www.youtube.com/live/ID · https://www.youtube-nocookie.com/embed/ID
           (also youtube.com and m.youtube.com; ID = 11 characters A-Z a-z 0-9 _ -)
  Vimeo    https://vimeo.com/123456 · https://vimeo.com/123456/abcdef1234 (unlisted, with its private hash)
           https://player.vimeo.com/video/123456 (optionally ?h=abcdef1234)
"""
import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlencode, urlsplit

from django.core.exceptions import ValidationError

PROVIDERS = ("youtube", "vimeo")
YOUTUBE_HOSTS = {"www.youtube.com", "youtube.com", "m.youtube.com", "youtu.be", "www.youtube-nocookie.com"}
VIMEO_HOSTS = {"vimeo.com", "www.vimeo.com", "player.vimeo.com"}
EMBED_ORIGINS = {"youtube": "https://www.youtube-nocookie.com", "vimeo": "https://player.vimeo.com"}

_YT_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_VIMEO_ID = re.compile(r"^[0-9]{1,12}$")
_VIMEO_HASH = re.compile(r"^[0-9a-f]{6,20}$")

MESSAGE = ("Use an https link to a YouTube or Vimeo video (for example https://www.youtube.com/watch?v=… "
           "or https://vimeo.com/…). Other video sites and uploaded files are not supported.")


@dataclass(frozen=True)
class VideoRef:
    provider: str
    video_id: str
    private_hash: str = ""


def parse_video_url(url: str) -> VideoRef | None:
    """The provider + id of an approved video link, or None."""
    if not url or len(url) > 500:
        return None
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError:
        return None
    if parts.scheme != "https" or parts.username or parts.password or port is not None:
        return None
    host = (parts.hostname or "").lower()
    segments = [s for s in parts.path.split("/") if s]
    query = parse_qs(parts.query)

    if host in YOUTUBE_HOSTS:
        candidate = None
        if host == "youtu.be":
            candidate = segments[0] if len(segments) == 1 else None
        elif segments == ["watch"]:
            candidate = (query.get("v") or [None])[0]
        elif len(segments) == 2 and segments[0] in ("embed", "shorts", "live"):
            candidate = segments[1]
        if host == "www.youtube-nocookie.com" and not (segments and segments[0] == "embed"):
            candidate = None
        return VideoRef("youtube", candidate) if candidate and _YT_ID.match(candidate) else None

    if host in VIMEO_HOSTS:
        video_id, private_hash = None, ""
        if host == "player.vimeo.com":
            if len(segments) == 2 and segments[0] == "video":
                video_id = segments[1]
                private_hash = (query.get("h") or [""])[0]
        elif len(segments) == 1:
            video_id = segments[0]
        elif len(segments) == 2:
            video_id, private_hash = segments
        if not video_id or not _VIMEO_ID.match(video_id):
            return None
        if private_hash and not _VIMEO_HASH.match(private_hash):
            return None
        return VideoRef("vimeo", video_id, private_hash)
    return None


def validate_video_url(value: str):
    if value and parse_video_url(value) is None:
        raise ValidationError(MESSAGE, code="video_provider")


def embed_url(url: str, *, start: int = 0, origin: str = "") -> str | None:
    """Provider embed URL built from the parsed id only (never echoes the stored URL)."""
    ref = parse_video_url(url)
    if ref is None:
        return None
    start = max(0, int(start or 0))
    if ref.provider == "youtube":
        params = {"rel": 0, "playsinline": 1, "enablejsapi": 1, "controls": 0, "modestbranding": 1}
        if origin:
            params["origin"] = origin
        if start:
            params["start"] = start
        return f"{EMBED_ORIGINS['youtube']}/embed/{ref.video_id}?{urlencode(params)}"
    params = {"dnt": 1, "playsinline": 1, "controls": 0}
    if ref.private_hash:
        params = {"h": ref.private_hash, **params}
    fragment = f"#t={start}s" if start else ""
    return f"{EMBED_ORIGINS['vimeo']}/video/{ref.video_id}?{urlencode(params)}{fragment}"
