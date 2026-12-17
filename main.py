from __future__ import annotations

import argparse
import logging
import os
from typing import Sequence

from dotenv import load_dotenv

from auth import authenticate_client
from exceptions import AppError
from matcher import match_tracks
from models import MatchMode, MatchedPair, PlaylistCreationResult, PlaylistSnapshot, SkippedTrack, TrackRecord
from playlist_parser import parse_playlist_url
from playlist_service import YandexMusicPlaylistService
from reporting import resolve_report_path, write_report

LOGGER = logging.getLogger(__name__)


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Compare two Yandex Music playlists and create a new playlist with common tracks."
    )
    parser.add_argument("--playlist-a", help="URL of the first playlist.")
    parser.add_argument("--playlist-b", help="URL of the second playlist.")
    parser.add_argument(
        "--match-mode",
        choices=[mode.value for mode in MatchMode],
        default=os.getenv("MATCH_MODE", MatchMode.SMART.value),
        help="Comparison mode: exact or smart. Smart mode runs exact matching first, then falls back to normalized fields.",
    )
    parser.add_argument(
        "--duration-tolerance-sec",
        type=int,
        default=int(os.getenv("DURATION_TOLERANCE_SEC", "2")),
        help="Allowed duration delta in seconds for smart matching.",
    )
    parser.add_argument(
        "--visibility",
        choices=["private", "public"],
        default=os.getenv("PLAYLIST_VISIBILITY", "private"),
        help="Visibility of the created playlist: private means only your account can access it, public means it can be visible in your profile and by link.",
    )
    parser.add_argument(
        "--playlist-title",
        help="Optional custom title for the created playlist. If omitted, the app generates 'Общие треки - Playlist A x Playlist B'.",
    )
    parser.add_argument(
        "--force-reauth",
        action="store_true",
        help="Ignore cached token and start device authentication again.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Compare playlists and prepare a report, but do not create a new playlist.",
    )
    parser.add_argument(
        "--report-file",
        help="Optional path for a detailed report (.json, .txt, or .csv). In dry-run mode a JSON report is created automatically when this option is omitted.",
    )
    parser.add_argument(
        "--log-level",
        default=os.getenv("LOG_LEVEL", "INFO"),
        help="Logging level: DEBUG, INFO, WARNING, ERROR.",
    )
    return parser


def configure_logging(level_name: str) -> None:
    level = getattr(logging, level_name.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


def prompt_if_missing(value: str | None, label: str) -> str:
    if value and value.strip():
        return value.strip()

    entered = input(f"{label}: ").strip()
    if not entered:
        raise AppError(f"{label} is required.")
    return entered


def format_duration(duration_ms: int | None) -> str:
    if duration_ms is None:
        return "unknown duration"

    total_seconds = duration_ms // 1000
    minutes, seconds = divmod(total_seconds, 60)
    return f"{minutes}:{seconds:02d}"


def format_track(track: TrackRecord) -> str:
    return f"{track.display_name} [{format_duration(track.duration_ms)}] (track_id={track.track_id}, album_id={track.album_id or 'n/a'})"


def print_tracks(label: str, tracks: Sequence[TrackRecord]) -> None:
    print(f"{label}: {len(tracks)}")
    if not tracks:
        print("  - none")
        return

    for index, track in enumerate(tracks, start=1):
        print(f"  {index}. {format_track(track)}")


def print_skipped_tracks(label: str, tracks: Sequence[SkippedTrack]) -> None:
    print(f"{label}: {len(tracks)}")
    if not tracks:
        print("  - none")
        return

    for index, skipped in enumerate(tracks, start=1):
        print(f"  {index}. {format_track(skipped.track)}")
        print(f"     reason: {skipped.reason}")


def print_playlist_summary(prefix: str, snapshot: PlaylistSnapshot) -> None:
    print(f"{prefix}: {snapshot.title}")
    print(f"  owner: {snapshot.owner_name or snapshot.owner_id or 'unknown'}")
    print(f"  tracks: {snapshot.track_count}")
    print(f"  visibility: {snapshot.visibility or 'unknown'}")
    print(f"  url: {snapshot.ref.canonical_url()}")


def print_creation_result(result: PlaylistCreationResult, skipped_tracks: Sequence[SkippedTrack]) -> None:
    print()
    print("Created playlist")
    print(f"  title: {result.title}")
    print(f"  kind: {result.kind}")
    print(f"  owner: {result.user_id}")
    print(f"  url: {result.url or 'not available'}")
    print_tracks("Added tracks", result.added_tracks)
    print_skipped_tracks("Skipped tracks", skipped_tracks)


def print_match_pairs(label: str, pairs: Sequence[MatchedPair], limit: int = 20) -> None:
    print(f"{label}: {len(pairs)}")
    if not pairs:
        print("  - none")
        return

    for index, pair in enumerate(pairs[:limit], start=1):
        print(f"  {index}. A: {format_track(pair.left)}")
        print(f"     B: {format_track(pair.right)}")
        print(f"     reason: {pair.reason}")

    remaining = len(pairs) - limit
    if remaining > 0:
        print(f"  ... {remaining} more pair(s) in the report")


def run(argv: Sequence[str] | None = None) -> int:
    load_dotenv()
    parser = build_argument_parser()
    args = parser.parse_args(argv)
    configure_logging(args.log_level)

    playlist_a_url = prompt_if_missing(args.playlist_a, "Playlist A URL")
    playlist_b_url = prompt_if_missing(args.playlist_b, "Playlist B URL")

    LOGGER.info("Starting authentication.")
    client = authenticate_client(force_reauth=args.force_reauth)
    service = YandexMusicPlaylistService(client)
    account = service.get_current_account()

    print("Authenticated user")
    print(f"  uid: {account.uid}")
    print(f"  login: {account.login or 'n/a'}")
    print(f"  name: {account.display_name or 'n/a'}")
    print()

    ref_a = parse_playlist_url(playlist_a_url)
    ref_b = parse_playlist_url(playlist_b_url)

    snapshot_a = service.get_playlist(ref_a)
    snapshot_b = service.get_playlist(ref_b)

    print_playlist_summary("Playlist A", snapshot_a)
    print()
    print_playlist_summary("Playlist B", snapshot_b)
    print()

    match_mode = MatchMode(args.match_mode)
    result = match_tracks(
        snapshot_a.tracks,
        snapshot_b.tracks,
        mode=match_mode,
        duration_tolerance_sec=args.duration_tolerance_sec,
    )
    playlist_title = (
        args.playlist_title.strip()
        if args.playlist_title and args.playlist_title.strip()
        else service.build_common_playlist_title(snapshot_a.title, snapshot_b.title)
    )
    report_path = resolve_report_path(args.report_file, dry_run=args.dry_run)

    print("Match summary")
    print(f"  mode: {match_mode.value}")
    print(f"  exact matches: {len(result.exact_matches)}")
    print(f"  smart matches: {len(result.smart_matches)}")
    print(f"  unique common tracks: {len(result.common_tracks)}")
    print(f"  duplicates removed before creation: {len(result.skipped_common_tracks)}")

    if result.smart_matches:
        print()
        print_match_pairs("Smart match details", result.smart_matches)

    if not result.common_tracks:
        saved_report_path = None
        if report_path is not None:
            saved_report_path = write_report(
                report_path,
                playlist_a=snapshot_a,
                playlist_b=snapshot_b,
                match_result=result,
                playlist_title=playlist_title,
                visibility=args.visibility,
                duration_tolerance_sec=args.duration_tolerance_sec,
                dry_run=args.dry_run,
            )

        print()
        print("No common tracks were found, so no playlist was created.")
        if saved_report_path is not None:
            print(f"Detailed report: {saved_report_path}")
        return 0

    if args.dry_run:
        saved_report_path = None
        if report_path is not None:
            saved_report_path = write_report(
                report_path,
                playlist_a=snapshot_a,
                playlist_b=snapshot_b,
                match_result=result,
                playlist_title=playlist_title,
                visibility=args.visibility,
                duration_tolerance_sec=args.duration_tolerance_sec,
                dry_run=True,
            )

        print()
        print("Dry run")
        print(f"  playlist title: {playlist_title}")
        print(f"  playlist visibility: {args.visibility}")
        print(f"  tracks that would be added: {len(result.common_tracks)}")
        if saved_report_path is not None:
            print(f"  detailed report: {saved_report_path}")
        return 0

    creation = service.create_common_playlist(
        title=playlist_title,
        tracks=result.common_tracks,
        visibility=args.visibility,
    )

    all_skipped_tracks = [*result.skipped_common_tracks, *creation.skipped_tracks]
    print_creation_result(creation, all_skipped_tracks)
    if report_path is not None:
        saved_report_path = write_report(
            report_path,
            playlist_a=snapshot_a,
            playlist_b=snapshot_b,
            match_result=result,
            playlist_title=playlist_title,
            visibility=args.visibility,
            duration_tolerance_sec=args.duration_tolerance_sec,
            creation_result=creation,
            dry_run=False,
        )
        print(f"Detailed report: {saved_report_path}")

    return 0


def main() -> None:
    try:
        raise SystemExit(run())
    except KeyboardInterrupt:
        print("\nInterrupted by user.")
        raise SystemExit(130)
    except AppError as exc:
        LOGGER.error("%s", exc)
        print(f"Error: {exc}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
