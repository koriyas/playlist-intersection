from __future__ import annotations

import re
from urllib.parse import unquote, urlparse

from exceptions import InvalidPlaylistUrlError
from models import PlaylistRef

PLAYLIST_HOST_RE = re.compile(r"(^|\.)music\.yandex\.[a-z.]+$", flags=re.IGNORECASE)
PLAYLIST_PATH_RE = re.compile(
    r"^/users/(?P<user_id>[^/]+)/playlists/(?P<kind>\d+)/?$",
    flags=re.IGNORECASE,
)


def parse_playlist_url(raw_url: str) -> PlaylistRef:
    if not raw_url or not raw_url.strip():
        raise InvalidPlaylistUrlError("Playlist URL is empty.")

    candidate = raw_url.strip()
    if "://" not in candidate:
        candidate = f"https://{candidate}"

    parsed = urlparse(candidate)
    if parsed.scheme not in {"http", "https"}:
        raise InvalidPlaylistUrlError("Playlist URL must start with http:// or https://.")

    host = (parsed.hostname or "").strip().lower()
    if not PLAYLIST_HOST_RE.search(host):
        raise InvalidPlaylistUrlError("URL does not look like a Yandex Music playlist link.")

    shared = re.fullmatch(r"/playlists/((?:(?:lk|ch)\.)?[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12})/?", parsed.path, re.I | re.ASCII)
    if shared:
        return PlaylistRef(None, None, raw_url.strip(), shared[1])
    match = PLAYLIST_PATH_RE.match(parsed.path)
    if not match:
        raise InvalidPlaylistUrlError(
            "Unsupported playlist URL format. Expected /users/<user>/playlists/<kind>."
        )

    user_id = unquote(match.group("user_id")).strip()
    kind = int(match.group("kind"))
    if not user_id:
        raise InvalidPlaylistUrlError("Playlist URL does not contain a valid user identifier.")

    return PlaylistRef(user_id=user_id, kind=kind, original_url=raw_url.strip())
