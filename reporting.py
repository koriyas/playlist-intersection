from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from exceptions import ReportError
from models import MatchResult, MatchedPair, PlaylistCreationResult, PlaylistSnapshot, SkippedTrack, TrackRecord


def resolve_report_path(raw_path: str | None, dry_run: bool) -> Path | None:
    if raw_path and raw_path.strip():
        path = Path(raw_path.strip()).expanduser()
        if not path.suffix:
            path = path.with_suffix(".json")
        return path

    if dry_run:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return Path(".reports") / f"playlist_compare_{timestamp}.json"

    return None


def write_report(
    report_path: Path,
    *,
    playlist_a: PlaylistSnapshot,
    playlist_b: PlaylistSnapshot,
    match_result: MatchResult,
    playlist_title: str,
    visibility: str,
    duration_tolerance_sec: int,
    dry_run: bool,
    creation_result: PlaylistCreationResult | None = None,
) -> Path:
    target_path = report_path
    if not target_path.suffix:
        target_path = target_path.with_suffix(".json")

    target_path.parent.mkdir(parents=True, exist_ok=True)
    suffix = target_path.suffix.lower()

    if suffix == ".json":
        payload = build_report_payload(
            playlist_a=playlist_a,
            playlist_b=playlist_b,
            match_result=match_result,
            playlist_title=playlist_title,
            visibility=visibility,
            duration_tolerance_sec=duration_tolerance_sec,
            dry_run=dry_run,
            creation_result=creation_result,
        )
        target_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    elif suffix == ".csv":
        rows = build_csv_rows(
            playlist_a=playlist_a,
            playlist_b=playlist_b,
            match_result=match_result,
            playlist_title=playlist_title,
            visibility=visibility,
            duration_tolerance_sec=duration_tolerance_sec,
            dry_run=dry_run,
            creation_result=creation_result,
        )
        _write_csv_rows(target_path, rows)
    elif suffix == ".txt":
        text = build_text_report(
            playlist_a=playlist_a,
            playlist_b=playlist_b,
            match_result=match_result,
            playlist_title=playlist_title,
            visibility=visibility,
            duration_tolerance_sec=duration_tolerance_sec,
            dry_run=dry_run,
            creation_result=creation_result,
        )
        target_path.write_text(text, encoding="utf-8")
    else:
        raise ReportError(
            f"Unsupported report format '{target_path.suffix}'. Use .json, .txt, or .csv."
        )

    return target_path.resolve()


def build_report_payload(
    *,
    playlist_a: PlaylistSnapshot,
    playlist_b: PlaylistSnapshot,
    match_result: MatchResult,
    playlist_title: str,
    visibility: str,
    duration_tolerance_sec: int,
    dry_run: bool,
    creation_result: PlaylistCreationResult | None = None,
) -> dict[str, Any]:
    return {
        "generated_at": datetime.now().astimezone().isoformat(),
        "dry_run": dry_run,
        "settings": {
            "match_mode": match_result.mode.value,
            "duration_tolerance_sec": duration_tolerance_sec,
            "visibility": visibility,
        },
        "playlists": {
            "a": _playlist_to_dict(playlist_a),
            "b": _playlist_to_dict(playlist_b),
        },
        "summary": {
            "exact_matches": len(match_result.exact_matches),
            "smart_matches": len(match_result.smart_matches),
            "unique_common_tracks": len(match_result.common_tracks),
            "duplicates_removed_before_creation": len(match_result.skipped_common_tracks),
            "left_unmatched": len(match_result.left_unmatched),
            "right_unmatched": len(match_result.right_unmatched),
        },
        "matches": {
            "exact": [_matched_pair_to_dict(pair) for pair in match_result.exact_matches],
            "smart": [_matched_pair_to_dict(pair) for pair in match_result.smart_matches],
            "common_tracks": [_track_to_dict(track) for track in match_result.common_tracks],
            "skipped_common_tracks": [_skipped_track_to_dict(item) for item in match_result.skipped_common_tracks],
        },
        "output_playlist": _output_playlist_to_dict(
            playlist_title=playlist_title,
            visibility=visibility,
            creation_result=creation_result,
        ),
    }


def build_text_report(
    *,
    playlist_a: PlaylistSnapshot,
    playlist_b: PlaylistSnapshot,
    match_result: MatchResult,
    playlist_title: str,
    visibility: str,
    duration_tolerance_sec: int,
    dry_run: bool,
    creation_result: PlaylistCreationResult | None = None,
) -> str:
    lines: list[str] = []
    lines.append("Yandex Music Playlist Compare Report")
    lines.append(f"Generated at: {datetime.now().astimezone().isoformat()}")
    lines.append(f"Dry run: {'yes' if dry_run else 'no'}")
    lines.append("")
    lines.append("Settings")
    lines.append(f"  Match mode: {match_result.mode.value}")
    lines.append(f"  Duration tolerance (sec): {duration_tolerance_sec}")
    lines.append(f"  Visibility: {visibility}")
    lines.append("")
    lines.append("Playlist A")
    lines.extend(_playlist_to_text_lines(playlist_a))
    lines.append("")
    lines.append("Playlist B")
    lines.extend(_playlist_to_text_lines(playlist_b))
    lines.append("")
    lines.append("Summary")
    lines.append(f"  Exact matches: {len(match_result.exact_matches)}")
    lines.append(f"  Smart matches: {len(match_result.smart_matches)}")
    lines.append(f"  Unique common tracks: {len(match_result.common_tracks)}")
    lines.append(f"  Duplicates removed before creation: {len(match_result.skipped_common_tracks)}")
    lines.append(f"  Left unmatched: {len(match_result.left_unmatched)}")
    lines.append(f"  Right unmatched: {len(match_result.right_unmatched)}")
    lines.append("")
    lines.append("Planned output playlist")
    lines.append(f"  Title: {playlist_title}")
    lines.append(f"  Visibility: {visibility}")

    if creation_result is not None:
        lines.append(f"  Created kind: {creation_result.kind}")
        lines.append(f"  Created owner uid: {creation_result.user_id}")
        lines.append(f"  Created url: {creation_result.url or 'not available'}")
        lines.append(f"  Added tracks: {len(creation_result.added_tracks)}")
        lines.append(f"  Skipped on insert: {len(creation_result.skipped_tracks)}")

    lines.extend(_section_for_matched_pairs("Exact matches", match_result.exact_matches))
    lines.extend(_section_for_matched_pairs("Smart matches", match_result.smart_matches))
    lines.extend(_section_for_tracks("Common tracks", match_result.common_tracks))
    lines.extend(_section_for_skipped_tracks("Duplicates removed before creation", match_result.skipped_common_tracks))

    if creation_result is not None:
        lines.extend(_section_for_tracks("Added tracks", creation_result.added_tracks))
        lines.extend(_section_for_skipped_tracks("Skipped on playlist insert", creation_result.skipped_tracks))

    return "\n".join(lines) + "\n"


def build_csv_rows(
    *,
    playlist_a: PlaylistSnapshot,
    playlist_b: PlaylistSnapshot,
    match_result: MatchResult,
    playlist_title: str,
    visibility: str,
    duration_tolerance_sec: int,
    dry_run: bool,
    creation_result: PlaylistCreationResult | None = None,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    generated_at = datetime.now().astimezone().isoformat()
    shared = {
        "generated_at": generated_at,
        "dry_run": dry_run,
        "match_mode": match_result.mode.value,
        "duration_tolerance_sec": duration_tolerance_sec,
        "playlist_a_title": playlist_a.title,
        "playlist_b_title": playlist_b.title,
        "playlist_title": playlist_title,
        "visibility": visibility,
        "created": creation_result is not None,
        "created_kind": creation_result.kind if creation_result is not None else "",
        "created_url": creation_result.url if creation_result is not None and creation_result.url else "",
    }

    for pair in match_result.exact_matches:
        rows.append(
            {
                **shared,
                "section": "exact_match",
                "reason": pair.reason,
                **_pair_row_columns(pair),
            }
        )

    for pair in match_result.smart_matches:
        rows.append(
            {
                **shared,
                "section": "smart_match",
                "reason": pair.reason,
                **_pair_row_columns(pair),
            }
        )

    for track in match_result.common_tracks:
        rows.append(
            {
                **shared,
                "section": "common_track",
                "reason": "",
                **_single_track_row_columns(track),
            }
        )

    for skipped in match_result.skipped_common_tracks:
        rows.append(
            {
                **shared,
                "section": "skipped_common_track",
                "reason": skipped.reason,
                **_single_track_row_columns(skipped.track),
            }
        )

    if creation_result is not None:
        for track in creation_result.added_tracks:
            rows.append(
                {
                    **shared,
                    "section": "added_track",
                    "reason": "",
                    **_single_track_row_columns(track),
                }
            )

        for skipped in creation_result.skipped_tracks:
            rows.append(
                {
                    **shared,
                    "section": "skipped_insert_track",
                    "reason": skipped.reason,
                    **_single_track_row_columns(skipped.track),
                }
            )

    return rows


def _playlist_to_dict(playlist: PlaylistSnapshot) -> dict[str, Any]:
    return {
        "title": playlist.title,
        "owner_name": playlist.owner_name,
        "owner_id": playlist.owner_id,
        "track_count": playlist.track_count,
        "visibility": playlist.visibility,
        "url": playlist.ref.canonical_url(),
    }


def _output_playlist_to_dict(
    *,
    playlist_title: str,
    visibility: str,
    creation_result: PlaylistCreationResult | None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "title": playlist_title,
        "visibility": visibility,
        "created": creation_result is not None,
    }
    if creation_result is None:
        return payload

    payload.update(
        {
            "kind": creation_result.kind,
            "owner_uid": creation_result.user_id,
            "url": creation_result.url,
            "added_tracks": [_track_to_dict(track) for track in creation_result.added_tracks],
            "skipped_tracks": [_skipped_track_to_dict(item) for item in creation_result.skipped_tracks],
        }
    )
    return payload


def _track_to_dict(track: TrackRecord) -> dict[str, Any]:
    return {
        "track_id": track.track_id,
        "album_id": track.album_id,
        "title": track.title,
        "artists": list(track.artists),
        "duration_ms": track.duration_ms,
        "display_name": track.display_name,
        "source_playlist_title": track.source_playlist_title,
        "source_playlist_kind": track.source_playlist_kind,
        "original_index": track.original_index,
    }


def _matched_pair_to_dict(pair: MatchedPair) -> dict[str, Any]:
    return {
        "reason": pair.reason,
        "left": _track_to_dict(pair.left),
        "right": _track_to_dict(pair.right),
    }


def _skipped_track_to_dict(item: SkippedTrack) -> dict[str, Any]:
    return {
        "reason": item.reason,
        "track": _track_to_dict(item.track),
    }


def _playlist_to_text_lines(playlist: PlaylistSnapshot) -> list[str]:
    return [
        f"  Title: {playlist.title}",
        f"  Owner: {playlist.owner_name or playlist.owner_id or 'unknown'}",
        f"  Tracks: {playlist.track_count}",
        f"  Visibility: {playlist.visibility or 'unknown'}",
        f"  URL: {playlist.ref.canonical_url()}",
    ]


def _section_for_matched_pairs(title: str, pairs: list[MatchedPair]) -> list[str]:
    lines = ["", title, f"  Count: {len(pairs)}"]
    if not pairs:
        lines.append("  - none")
        return lines

    for index, pair in enumerate(pairs, start=1):
        lines.append(
            f"  {index}. {pair.left.display_name} | left_id={pair.left.track_id} | right_id={pair.right.track_id} | reason={pair.reason}"
        )
    return lines


def _section_for_tracks(title: str, tracks: list[TrackRecord]) -> list[str]:
    lines = ["", title, f"  Count: {len(tracks)}"]
    if not tracks:
        lines.append("  - none")
        return lines

    for index, track in enumerate(tracks, start=1):
        artists = ", ".join(track.artists) if track.artists else "Unknown artist"
        lines.append(
            f"  {index}. {artists} - {track.title} | track_id={track.track_id} | album_id={track.album_id or 'n/a'} | duration_ms={track.duration_ms or 'n/a'}"
        )
    return lines


def _section_for_skipped_tracks(title: str, tracks: list[SkippedTrack]) -> list[str]:
    lines = ["", title, f"  Count: {len(tracks)}"]
    if not tracks:
        lines.append("  - none")
        return lines

    for index, skipped in enumerate(tracks, start=1):
        lines.append(
            f"  {index}. {skipped.track.display_name} | track_id={skipped.track.track_id} | reason={skipped.reason}"
        )
    return lines


def _pair_row_columns(pair: MatchedPair) -> dict[str, Any]:
    return {
        "left_track_id": pair.left.track_id,
        "left_album_id": pair.left.album_id or "",
        "left_title": pair.left.title,
        "left_artists": ", ".join(pair.left.artists),
        "left_duration_ms": pair.left.duration_ms if pair.left.duration_ms is not None else "",
        "right_track_id": pair.right.track_id,
        "right_album_id": pair.right.album_id or "",
        "right_title": pair.right.title,
        "right_artists": ", ".join(pair.right.artists),
        "right_duration_ms": pair.right.duration_ms if pair.right.duration_ms is not None else "",
        "track_id": pair.left.track_id,
        "album_id": pair.left.album_id or "",
        "title": pair.left.title,
        "artists": ", ".join(pair.left.artists),
        "duration_ms": pair.left.duration_ms if pair.left.duration_ms is not None else "",
    }


def _single_track_row_columns(track: TrackRecord) -> dict[str, Any]:
    return {
        "left_track_id": "",
        "left_album_id": "",
        "left_title": "",
        "left_artists": "",
        "left_duration_ms": "",
        "right_track_id": "",
        "right_album_id": "",
        "right_title": "",
        "right_artists": "",
        "right_duration_ms": "",
        "track_id": track.track_id,
        "album_id": track.album_id or "",
        "title": track.title,
        "artists": ", ".join(track.artists),
        "duration_ms": track.duration_ms if track.duration_ms is not None else "",
    }


def _write_csv_rows(target_path: Path, rows: list[dict[str, Any]]) -> None:
    fieldnames = [
        "generated_at",
        "dry_run",
        "match_mode",
        "duration_tolerance_sec",
        "playlist_a_title",
        "playlist_b_title",
        "playlist_title",
        "visibility",
        "created",
        "created_kind",
        "created_url",
        "section",
        "reason",
        "left_track_id",
        "left_album_id",
        "left_title",
        "left_artists",
        "left_duration_ms",
        "right_track_id",
        "right_album_id",
        "right_title",
        "right_artists",
        "right_duration_ms",
        "track_id",
        "album_id",
        "title",
        "artists",
        "duration_ms",
    ]

    with target_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
