from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable

from requests import exceptions as requests_exceptions
from yandex_music.exceptions import NotFoundError, TimedOutError as YandexTimedOutError, YandexMusicError

from exceptions import (
    AuthenticationError,
    EmptyPlaylistError,
    NetworkError,
    PlaylistAccessError,
    PlaylistCreationError,
)
from models import AccountIdentity, PlaylistCreationResult, PlaylistRef, PlaylistSnapshot, SkippedTrack, TrackRecord

LOGGER = logging.getLogger(__name__)


class YandexMusicPlaylistService:
    def __init__(self, client: object) -> None:
        self.client = client
        self._account_cache: AccountIdentity | None = None
        self.request_timeout_sec = _get_positive_int_env("YANDEX_MUSIC_REQUEST_TIMEOUT_SEC", default=20)
        self.retry_count = _get_positive_int_env("YANDEX_MUSIC_RETRY_COUNT", default=2)

    def get_current_account(self) -> AccountIdentity:
        if self._account_cache is not None:
            return self._account_cache

        try:
            status = self._call_with_timeout_retry("load current account information", self.client.account_status)
        except (YandexMusicError, requests_exceptions.RequestException) as exc:
            raise NetworkError(f"Unable to load current account information: {exc}") from exc

        account = getattr(status, "account", None)
        if account is None:
            raise AuthenticationError("Authenticated client does not expose account information.")

        uid = _first_non_empty_attr(account, "uid", "id")
        if uid is None:
            raise AuthenticationError("Unable to resolve current user identifier from account status.")

        login = _first_non_empty_attr(account, "login", "username")
        display_name = _first_non_empty_attr(account, "display_name", "full_name", "first_name")
        self._account_cache = AccountIdentity(uid=str(uid), login=_to_optional_str(login), display_name=_to_optional_str(display_name))
        return self._account_cache

    def get_playlist(self, ref: PlaylistRef) -> PlaylistSnapshot:
        try:
            if ref.uuid:
                playlist = self._call_with_timeout_retry("load shared playlist", self.client.playlist, ref.uuid)
            else:
                playlist = self._call_with_timeout_retry(
                    "load user playlist", self.client.users_playlists, ref.kind, ref.user_id
                )
        except NotFoundError as exc:
            raise PlaylistAccessError(f"Playlist not found: {ref.original_url}") from exc
        except (YandexMusicError, requests_exceptions.RequestException) as exc:
            raise NetworkError(f"Unable to load playlist {ref.original_url}: {exc}") from exc

        if playlist is None:
            raise PlaylistAccessError(f"Playlist is unavailable or inaccessible: {ref.original_url}")

        playlist_absence = getattr(playlist, "playlist_absence", None)
        if playlist_absence is not None:
            reason = _first_non_empty_attr(playlist_absence, "reason") or "unknown reason"
            raise PlaylistAccessError(f"Playlist is unavailable or private: {reason}")

        if getattr(playlist, "available", True) is False:
            raise PlaylistAccessError("Playlist is marked as unavailable by Yandex Music.")

        track_items = getattr(playlist, "tracks", None)
        if track_items is None:
            try:
                track_items = self._call_with_timeout_retry(
                    f"load tracks for playlist {ref.original_url}",
                    playlist.fetch_tracks,
                )
            except NotFoundError as exc:
                raise PlaylistAccessError("Playlist tracks are not accessible.") from exc
            except (YandexMusicError, requests_exceptions.RequestException) as exc:
                raise NetworkError(f"Unable to load tracks for playlist {ref.original_url}: {exc}") from exc

        if not track_items:
            raise EmptyPlaylistError(f"Playlist has no tracks: {ref.original_url}")

        title = _to_optional_str(getattr(playlist, "title", None)) or f"Playlist {ref.kind}"
        tracks = [self._build_track_record(playlist, item, index) for index, item in enumerate(track_items, start=1)]
        owner_name = _to_optional_str(_first_non_empty_attr(getattr(playlist, "owner", None), "name", "login", "uid"))
        owner_id = _to_optional_str(_first_non_empty_attr(playlist, "uid")) or ref.user_id

        return PlaylistSnapshot(
            ref=ref,
            title=title,
            owner_name=owner_name,
            owner_id=owner_id,
            track_count=len(tracks),
            tracks=tracks,
            visibility=_to_optional_str(getattr(playlist, "visibility", None)),
        )

    def build_common_playlist_title(self, left_title: str, right_title: str, max_length: int = 120) -> str:
        prefix = "\u041e\u0431\u0449\u0438\u0435 \u0442\u0440\u0435\u043a\u0438"
        full_title = f"{prefix} - {left_title} x {right_title}"
        if len(full_title) <= max_length:
            return full_title

        available = max_length - len(prefix) - len(" -  x ")
        per_title = max(10, available // 2)
        return f"{prefix} - {_trim_text(left_title, per_title)} x {_trim_text(right_title, per_title)}"

    def create_common_playlist(
        self,
        title: str,
        tracks: list[TrackRecord],
        visibility: str = "private",
        progress: Callable[[str, int, int], None] | None = None,
    ) -> PlaylistCreationResult:
        account = self.get_current_account()

        try:
            created_playlist = self._call_with_timeout_retry(
                f"create playlist '{title}'",
                self.client.users_playlists_create,
                title,
                visibility=visibility,
                user_id=account.uid,
            )
        except (YandexMusicError, requests_exceptions.RequestException) as exc:
            raise PlaylistCreationError(f"Unable to create playlist '{title}': {exc}") from exc

        if created_playlist is None:
            raise PlaylistCreationError(f"Yandex Music did not return a playlist object for '{title}'.")

        playlist_kind = _to_required_int(getattr(created_playlist, "kind", None), error_message="Created playlist kind is missing.")
        revision = _to_optional_int(getattr(created_playlist, "revision", None)) or 1

        added_tracks: list[TrackRecord] = []
        skipped_tracks: list[SkippedTrack] = []

        playlist_url = f"https://music.yandex.ru/users/{account.playlist_user_segment}/playlists/{playlist_kind}"
        for track in tracks:
            if progress:
                progress(playlist_url, len(added_tracks), len(skipped_tracks))
            if not track.album_id:
                skipped_tracks.append(
                    SkippedTrack(track=track, reason="Track has no album_id, so it cannot be inserted into a playlist.")
                )
                continue

            try:
                updated = self._call_with_timeout_retry(
                    f"insert track {track.track_id} into playlist {playlist_kind}",
                    self.client.users_playlists_insert_track,
                    playlist_kind,
                    track.track_id,
                    track.album_id,
                    at=len(added_tracks),
                    revision=revision,
                    user_id=account.uid,
                )
                added_tracks.append(track)
                revision = _to_optional_int(getattr(updated, "revision", None)) or (revision + 1)
            except NotFoundError as exc:
                skipped_tracks.append(SkippedTrack(track=track, reason=f"Track was not found for insertion: {exc}"))
            except (YandexMusicError, requests_exceptions.RequestException) as exc:
                skipped_tracks.append(SkippedTrack(track=track, reason=f"API error during playlist insertion: {exc}"))

        return PlaylistCreationResult(
            title=title,
            kind=playlist_kind,
            user_id=account.uid,
            url=playlist_url,
            added_tracks=added_tracks,
            skipped_tracks=skipped_tracks,
        )

    def _call_with_timeout_retry(self, action: str, func: object, *args: object, **kwargs: object) -> object:
        kwargs.setdefault("timeout", self.request_timeout_sec)
        total_attempts = self.retry_count + 1

        for attempt in range(1, total_attempts + 1):
            try:
                return func(*args, **kwargs)
            except (YandexTimedOutError, requests_exceptions.Timeout) as exc:
                if attempt >= total_attempts:
                    raise NetworkError(
                        f"Request timed out while trying to {action}. "
                        f"Tried {total_attempts} time(s) with timeout={self.request_timeout_sec}s. "
                        "Retry later or increase YANDEX_MUSIC_REQUEST_TIMEOUT_SEC."
                    ) from exc

                LOGGER.warning(
                    "Timeout while trying to %s (attempt %s/%s, timeout=%ss). Retrying.",
                    action,
                    attempt,
                    total_attempts,
                    self.request_timeout_sec,
                )
                time.sleep(min(attempt, 2))

    def _build_track_record(self, playlist: object, track_item: object, original_index: int) -> TrackRecord:
        full_track = getattr(track_item, "track", None)
        if full_track is None:
            try:
                full_track = self._call_with_timeout_retry(
                    f"load metadata for track #{original_index} from playlist '{getattr(playlist, 'title', 'unknown')}'",
                    track_item.fetch_track,
                )
            except (NotFoundError, YandexMusicError, requests_exceptions.RequestException) as exc:
                LOGGER.warning(
                    "Unable to fetch full track details for playlist '%s' item #%s: %s",
                    getattr(playlist, "title", None),
                    original_index,
                    exc,
                )
                full_track = None

        track_id = _to_optional_str(_first_non_empty_attr(full_track, "id")) or _to_optional_str(
            _first_non_empty_attr(track_item, "id")
        )
        if not track_id:
            raise PlaylistAccessError(
                f"Encountered a track without an ID in playlist '{getattr(playlist, 'title', 'unknown')}'."
            )

        album_id = _to_optional_str(_first_non_empty_attr(track_item, "album_id"))
        if album_id is None and full_track is not None:
            albums = getattr(full_track, "albums", None) or []
            if albums:
                album_id = _to_optional_str(_first_non_empty_attr(albums[0], "id"))

        title = _to_optional_str(_first_non_empty_attr(full_track, "title")) or f"Track {track_id}"
        artists = _extract_artists(full_track)
        duration_ms = _to_optional_int(getattr(full_track, "duration_ms", None))
        playlist_title = _to_optional_str(getattr(playlist, "title", None)) or f"Playlist {getattr(playlist, 'kind', '?')}"
        playlist_kind = _to_optional_int(getattr(playlist, "kind", None)) or 0

        return TrackRecord(
            track_id=track_id,
            album_id=album_id,
            title=title,
            artists=artists,
            duration_ms=duration_ms,
            source_playlist_title=playlist_title,
            source_playlist_kind=playlist_kind,
            original_index=original_index,
        )


def _extract_artists(full_track: object | None) -> tuple[str, ...]:
    if full_track is None:
        return tuple()

    artists_name = getattr(full_track, "artists_name", None)
    if callable(artists_name):
        try:
            raw_names = artists_name() or []
        except TypeError:
            raw_names = []
    else:
        raw_names = []

    if not raw_names:
        raw_artists = getattr(full_track, "artists", None) or []
        raw_names = [getattr(artist, "name", None) for artist in raw_artists]

    result: list[str] = []
    seen: set[str] = set()
    for name in raw_names:
        normalized = _to_optional_str(name)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        result.append(normalized)
    return tuple(result)


def _trim_text(value: str, max_length: int) -> str:
    if len(value) <= max_length:
        return value
    return value[: max_length - 3].rstrip() + "..."


def _first_non_empty_attr(obj: object | None, *attribute_names: str) -> object | None:
    if obj is None:
        return None

    for attribute_name in attribute_names:
        value = getattr(obj, attribute_name, None)
        if value not in (None, ""):
            return value
    return None


def _to_optional_str(value: object | None) -> str | None:
    if value in (None, ""):
        return None
    return str(value).strip() or None


def _to_optional_int(value: object | None) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _to_required_int(value: object | None, error_message: str) -> int:
    converted = _to_optional_int(value)
    if converted is None:
        raise PlaylistCreationError(error_message)
    return converted


def _get_positive_int_env(name: str, default: int) -> int:
    raw_value = os.getenv(name)
    if raw_value in (None, ""):
        return default
    try:
        value = int(raw_value)
    except (TypeError, ValueError):
        LOGGER.warning("Ignoring invalid %s=%r and using %s.", name, raw_value, default)
        return default
    if value <= 0:
        LOGGER.warning("Ignoring non-positive %s=%r and using %s.", name, raw_value, default)
        return default
    return value
