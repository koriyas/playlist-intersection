from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from typing import Iterable

from models import MatchMode, MatchResult, MatchedPair, SkippedTrack, TrackRecord

NON_WORD_RE = re.compile(r"[^\w\s]+", flags=re.UNICODE)
WHITESPACE_RE = re.compile(r"\s+")


def match_tracks(
    left_tracks: Iterable[TrackRecord],
    right_tracks: Iterable[TrackRecord],
    mode: MatchMode = MatchMode.SMART,
    duration_tolerance_sec: int = 2,
) -> MatchResult:
    left = list(left_tracks)
    right = list(right_tracks)

    exact_matches, remaining_left, remaining_right = _match_exact(left, right)
    smart_matches: list[MatchedPair] = []

    if mode is MatchMode.SMART:
        smart_matches, remaining_left, remaining_right = _match_smart(
            remaining_left,
            remaining_right,
            duration_tolerance_sec=duration_tolerance_sec,
        )

    common_tracks, skipped_common_tracks = dedupe_tracks(
        [pair.left for pair in [*exact_matches, *smart_matches]],
        duration_tolerance_sec=duration_tolerance_sec,
    )

    return MatchResult(
        mode=mode,
        exact_matches=exact_matches,
        smart_matches=smart_matches,
        common_tracks=common_tracks,
        skipped_common_tracks=skipped_common_tracks,
        left_unmatched=remaining_left,
        right_unmatched=remaining_right,
    )


def dedupe_tracks(
    tracks: Iterable[TrackRecord],
    duration_tolerance_sec: int = 2,
) -> tuple[list[TrackRecord], list[SkippedTrack]]:
    unique_tracks: list[TrackRecord] = []
    skipped: list[SkippedTrack] = []
    seen_track_ids: set[str] = set()

    for track in tracks:
        if track.track_id in seen_track_ids:
            skipped.append(SkippedTrack(track=track, reason="Duplicate track ID in common results."))
            continue

        duplicate_index = _find_smart_duplicate_index(
            unique_tracks,
            track,
            duration_tolerance_sec=duration_tolerance_sec,
        )
        if duplicate_index is None:
            unique_tracks.append(track)
            seen_track_ids.add(track.track_id)
            continue

        current = unique_tracks[duplicate_index]
        preferred = _prefer_track(current, track)
        if preferred is current:
            skipped.append(SkippedTrack(track=track, reason="Duplicate common track after matching."))
            continue

        unique_tracks[duplicate_index] = preferred
        seen_track_ids.add(track.track_id)
        skipped.append(
            SkippedTrack(
                track=current,
                reason="Replaced by a duplicate match with better insertion metadata.",
            )
        )

    return unique_tracks, skipped


def _match_exact(
    left_tracks: list[TrackRecord],
    right_tracks: list[TrackRecord],
) -> tuple[list[MatchedPair], list[TrackRecord], list[TrackRecord]]:
    right_by_id = _first_track_by_id(right_tracks)

    exact_matches: list[MatchedPair] = []
    matched_track_ids: set[str] = set()

    for track in left_tracks:
        if track.track_id in matched_track_ids:
            continue

        right_match = right_by_id.get(track.track_id)
        if right_match is None:
            continue

        exact_matches.append(MatchedPair(left=track, right=right_match, reason="exact-id"))
        matched_track_ids.add(track.track_id)

    remaining_left = [track for track in left_tracks if track.track_id not in matched_track_ids]
    remaining_right = [track for track in right_tracks if track.track_id not in matched_track_ids]
    return exact_matches, remaining_left, remaining_right


def _match_smart(
    left_tracks: list[TrackRecord],
    right_tracks: list[TrackRecord],
    duration_tolerance_sec: int,
) -> tuple[list[MatchedPair], list[TrackRecord], list[TrackRecord]]:
    right_buckets: dict[tuple[str, tuple[str, ...]], list[TrackRecord]] = defaultdict(list)
    for track in right_tracks:
        right_buckets[_smart_identity(track)].append(track)

    smart_matches: list[MatchedPair] = []
    unmatched_left: list[TrackRecord] = []
    used_candidates: dict[tuple[str, tuple[str, ...]], set[int]] = defaultdict(set)

    for left_track in left_tracks:
        identity = _smart_identity(left_track)
        candidates = right_buckets.get(identity, [])
        candidate_index = _pick_best_candidate_index(
            left_track,
            candidates,
            used_candidates[identity],
            duration_tolerance_sec=duration_tolerance_sec,
        )
        if candidate_index is None:
            unmatched_left.append(left_track)
            continue

        used_candidates[identity].add(candidate_index)
        matched_right = candidates[candidate_index]
        smart_matches.append(MatchedPair(left=left_track, right=matched_right, reason="smart-normalized"))

    unmatched_right: list[TrackRecord] = []
    for identity, bucket in right_buckets.items():
        for index, track in enumerate(bucket):
            if index not in used_candidates[identity]:
                unmatched_right.append(track)

    return smart_matches, unmatched_left, unmatched_right


def _pick_best_candidate_index(
    left_track: TrackRecord,
    candidates: list[TrackRecord],
    used_indices: set[int],
    duration_tolerance_sec: int,
) -> int | None:
    best_index: int | None = None
    best_score: int | None = None

    for index, candidate in enumerate(candidates):
        if index in used_indices:
            continue
        if not _duration_is_close(left_track, candidate, duration_tolerance_sec):
            continue

        score = _duration_delta(left_track, candidate)
        if best_score is None or score < best_score:
            best_index = index
            best_score = score

    return best_index


def _first_track_by_id(tracks: list[TrackRecord]) -> dict[str, TrackRecord]:
    result: dict[str, TrackRecord] = {}
    for track in tracks:
        result.setdefault(track.track_id, track)
    return result


def _find_smart_duplicate_index(
    unique_tracks: list[TrackRecord],
    candidate: TrackRecord,
    duration_tolerance_sec: int,
) -> int | None:
    for index, existing in enumerate(unique_tracks):
        if _same_smart_identity(existing, candidate, duration_tolerance_sec):
            return index
    return None


def _same_smart_identity(
    left: TrackRecord,
    right: TrackRecord,
    duration_tolerance_sec: int,
) -> bool:
    return _smart_identity(left) == _smart_identity(right) and _duration_is_close(
        left,
        right,
        duration_tolerance_sec=duration_tolerance_sec,
    )


def _smart_identity(track: TrackRecord) -> tuple[str, tuple[str, ...]]:
    return _normalize_text(track.title), _normalize_artists(track.artists)


def _normalize_artists(artists: Iterable[str]) -> tuple[str, ...]:
    normalized = {_normalize_text(name) for name in artists if _normalize_text(name)}
    return tuple(sorted(normalized))


def _normalize_text(value: str) -> str:
    text = unicodedata.normalize("NFKC", value.casefold().replace("ё", "е"))
    text = NON_WORD_RE.sub(" ", text)
    return WHITESPACE_RE.sub(" ", text).strip()


def _duration_is_close(left: TrackRecord, right: TrackRecord, duration_tolerance_sec: int) -> bool:
    if left.duration_ms is None or right.duration_ms is None:
        return True
    return _duration_delta(left, right) <= duration_tolerance_sec * 1000


def _duration_delta(left: TrackRecord, right: TrackRecord) -> int:
    if left.duration_ms is None or right.duration_ms is None:
        return 0
    return abs(left.duration_ms - right.duration_ms)


def _prefer_track(current: TrackRecord, candidate: TrackRecord) -> TrackRecord:
    current_score = _track_quality_score(current)
    candidate_score = _track_quality_score(candidate)
    if candidate_score > current_score:
        return candidate
    return current


def _track_quality_score(track: TrackRecord) -> int:
    score = 0
    if track.album_id:
        score += 10
    if track.title:
        score += 2
    if track.artists:
        score += 2
    if track.duration_ms is not None:
        score += 1
    return score
