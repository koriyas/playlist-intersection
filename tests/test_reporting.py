import csv
import json

from matcher import match_tracks
from models import MatchMode, PlaylistRef, PlaylistSnapshot, TrackRecord
from reporting import build_csv_rows, build_report_payload, resolve_report_path, write_report


def make_track(
    track_id: str,
    album_id: str | None,
    title: str,
    artists: tuple[str, ...],
    duration_ms: int | None,
    playlist_title: str,
    playlist_kind: int,
    index: int,
) -> TrackRecord:
    return TrackRecord(
        track_id=track_id,
        album_id=album_id,
        title=title,
        artists=artists,
        duration_ms=duration_ms,
        source_playlist_title=playlist_title,
        source_playlist_kind=playlist_kind,
        original_index=index,
    )


def make_snapshot(
    *,
    user_id: str,
    kind: int,
    title: str,
    tracks: list[TrackRecord],
) -> PlaylistSnapshot:
    return PlaylistSnapshot(
        ref=PlaylistRef(user_id=user_id, kind=kind, original_url=f"https://music.yandex.ru/users/{user_id}/playlists/{kind}"),
        title=title,
        owner_name=user_id,
        owner_id=user_id,
        track_count=len(tracks),
        tracks=tracks,
        visibility="public",
    )


def test_resolve_report_path_generates_json_for_dry_run() -> None:
    path = resolve_report_path(None, dry_run=True)

    assert path is not None
    assert path.suffix == ".json"
    assert str(path.parent) == ".reports"


def test_build_report_payload_separates_exact_and_smart_matches() -> None:
    left_tracks = [
        make_track("1", "10", "Song 1", ("Artist",), 180000, "A", 1, 1),
        make_track("2", "20", "Song 2!", ("Artist",), 181000, "A", 1, 2),
    ]
    right_tracks = [
        make_track("1", "11", "Different title", ("Other",), 999000, "B", 2, 1),
        make_track("999", "21", "song 2", ("artist",), 182000, "B", 2, 2),
    ]
    playlist_a = make_snapshot(user_id="left", kind=1, title="Playlist A", tracks=left_tracks)
    playlist_b = make_snapshot(user_id="right", kind=2, title="Playlist B", tracks=right_tracks)
    result = match_tracks(left_tracks, right_tracks, mode=MatchMode.SMART, duration_tolerance_sec=2)

    payload = build_report_payload(
        playlist_a=playlist_a,
        playlist_b=playlist_b,
        match_result=result,
        playlist_title="Output",
        visibility="private",
        duration_tolerance_sec=2,
        dry_run=True,
    )

    assert payload["summary"]["exact_matches"] == 1
    assert payload["summary"]["smart_matches"] == 1
    assert len(payload["matches"]["exact"]) == 1
    assert len(payload["matches"]["smart"]) == 1
    assert payload["output_playlist"]["created"] is False
    assert payload["output_playlist"]["title"] == "Output"


def test_write_report_supports_json_txt_and_csv(tmp_path) -> None:
    left_tracks = [make_track("1", "10", "Song", ("Artist",), 180000, "A", 1, 1)]
    right_tracks = [make_track("1", "10", "Song", ("Artist",), 180000, "B", 2, 1)]
    playlist_a = make_snapshot(user_id="left", kind=1, title="Playlist A", tracks=left_tracks)
    playlist_b = make_snapshot(user_id="right", kind=2, title="Playlist B", tracks=right_tracks)
    result = match_tracks(left_tracks, right_tracks, mode=MatchMode.EXACT)

    json_path = write_report(
        tmp_path / "report.json",
        playlist_a=playlist_a,
        playlist_b=playlist_b,
        match_result=result,
        playlist_title="Output",
        visibility="private",
        duration_tolerance_sec=2,
        dry_run=True,
    )
    txt_path = write_report(
        tmp_path / "report.txt",
        playlist_a=playlist_a,
        playlist_b=playlist_b,
        match_result=result,
        playlist_title="Output",
        visibility="private",
        duration_tolerance_sec=2,
        dry_run=True,
    )
    csv_path = write_report(
        tmp_path / "report.csv",
        playlist_a=playlist_a,
        playlist_b=playlist_b,
        match_result=result,
        playlist_title="Output",
        visibility="private",
        duration_tolerance_sec=2,
        dry_run=True,
    )

    assert json.loads(json_path.read_text(encoding="utf-8"))["summary"]["exact_matches"] == 1
    assert "Exact matches" in txt_path.read_text(encoding="utf-8")
    rows = list(csv.DictReader(csv_path.open("r", encoding="utf-8-sig", newline="")))
    assert any(row["section"] == "exact_match" for row in rows)
    assert any(row["section"] == "common_track" for row in rows)


def test_build_csv_rows_include_smart_matches() -> None:
    left_tracks = [make_track("2", "20", "Song 2!", ("Artist",), 181000, "A", 1, 1)]
    right_tracks = [make_track("999", "21", "song 2", ("artist",), 182000, "B", 2, 1)]
    playlist_a = make_snapshot(user_id="left", kind=1, title="Playlist A", tracks=left_tracks)
    playlist_b = make_snapshot(user_id="right", kind=2, title="Playlist B", tracks=right_tracks)
    result = match_tracks(left_tracks, right_tracks, mode=MatchMode.SMART, duration_tolerance_sec=2)

    rows = build_csv_rows(
        playlist_a=playlist_a,
        playlist_b=playlist_b,
        match_result=result,
        playlist_title="Custom Output",
        visibility="private",
        duration_tolerance_sec=2,
        dry_run=True,
    )

    assert any(row["section"] == "smart_match" for row in rows)
    assert any(row["playlist_title"] == "Custom Output" for row in rows)
