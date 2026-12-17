from matcher import dedupe_tracks, match_tracks
from models import MatchMode, TrackRecord


def make_track(
    track_id: str,
    album_id: str | None,
    title: str,
    artists: tuple[str, ...],
    duration_ms: int | None,
    index: int,
) -> TrackRecord:
    return TrackRecord(
        track_id=track_id,
        album_id=album_id,
        title=title,
        artists=artists,
        duration_ms=duration_ms,
        source_playlist_title="Test Playlist",
        source_playlist_kind=1,
        original_index=index,
    )


def test_exact_match_uses_track_id_only() -> None:
    left = [
        make_track("100", "1", "Song One", ("Artist",), 180000, 1),
        make_track("200", "2", "Song Two", ("Artist",), 181000, 2),
    ]
    right = [
        make_track("100", "8", "Completely Different Title", ("Other",), 999000, 1),
        make_track("300", "3", "Song Three", ("Artist",), 180500, 2),
    ]

    result = match_tracks(left, right, mode=MatchMode.EXACT)

    assert len(result.exact_matches) == 1
    assert len(result.smart_matches) == 0
    assert [track.track_id for track in result.common_tracks] == ["100"]


def test_smart_match_falls_back_to_normalized_fields() -> None:
    left = [make_track("101", "1", "My Song!", ("Artist A", "Artist B"), 200000, 1)]
    right = [make_track("999", "2", "my song", ("artist b", "artist a"), 201000, 1)]

    result = match_tracks(left, right, mode=MatchMode.SMART, duration_tolerance_sec=2)

    assert len(result.exact_matches) == 0
    assert len(result.smart_matches) == 1
    assert [track.track_id for track in result.common_tracks] == ["101"]


def test_dedupe_tracks_prefers_item_with_album_id() -> None:
    tracks = [
        make_track("100", None, "Song", ("Artist",), 200000, 1),
        make_track("999", "55", "song", ("artist",), 201000, 2),
    ]

    unique_tracks, skipped_tracks = dedupe_tracks(tracks, duration_tolerance_sec=2)

    assert len(unique_tracks) == 1
    assert unique_tracks[0].album_id == "55"
    assert len(skipped_tracks) == 1
