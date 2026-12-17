from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class MatchMode(str, Enum):
    EXACT = "exact"
    SMART = "smart"


@dataclass(frozen=True, slots=True)
class PlaylistRef:
    user_id: str | None
    kind: int | None
    original_url: str
    uuid: str | None = None

    def canonical_url(self) -> str:
        if self.uuid:
            return f"https://music.yandex.ru/playlists/{self.uuid}"
        return f"https://music.yandex.ru/users/{self.user_id}/playlists/{self.kind}"


@dataclass(frozen=True, slots=True)
class TrackRecord:
    track_id: str
    album_id: str | None
    title: str
    artists: tuple[str, ...]
    duration_ms: int | None
    source_playlist_title: str
    source_playlist_kind: int
    original_index: int

    @property
    def display_name(self) -> str:
        artist_text = ", ".join(self.artists) if self.artists else "Unknown artist"
        title = self.title or "Unknown track"
        return f"{artist_text} - {title}"


@dataclass(slots=True)
class PlaylistSnapshot:
    ref: PlaylistRef
    title: str
    owner_name: str | None
    owner_id: str | None
    track_count: int
    tracks: list[TrackRecord] = field(default_factory=list)
    visibility: str | None = None


@dataclass(frozen=True, slots=True)
class MatchedPair:
    left: TrackRecord
    right: TrackRecord
    reason: str


@dataclass(frozen=True, slots=True)
class SkippedTrack:
    track: TrackRecord
    reason: str


@dataclass(slots=True)
class MatchResult:
    mode: MatchMode
    exact_matches: list[MatchedPair] = field(default_factory=list)
    smart_matches: list[MatchedPair] = field(default_factory=list)
    common_tracks: list[TrackRecord] = field(default_factory=list)
    skipped_common_tracks: list[SkippedTrack] = field(default_factory=list)
    left_unmatched: list[TrackRecord] = field(default_factory=list)
    right_unmatched: list[TrackRecord] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class AccountIdentity:
    uid: str
    login: str | None = None
    display_name: str | None = None

    @property
    def playlist_user_segment(self) -> str:
        return self.login or self.uid


@dataclass(slots=True)
class PlaylistCreationResult:
    title: str
    kind: int
    user_id: str
    url: str | None
    added_tracks: list[TrackRecord] = field(default_factory=list)
    skipped_tracks: list[SkippedTrack] = field(default_factory=list)
