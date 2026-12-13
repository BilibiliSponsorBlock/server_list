#!/usr/bin/env python3
"""Verify mirror /api/skipSegments consistency against official authoritative upstream servers."""

from __future__ import annotations

import json
import secrets
import sys
import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlencode

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from availability import pinned_https_get

DEFAULT_REFERENCE_UPSTREAMS = (
    "https://bsb.prts.cc",
    "https://bsb.mugendaimewtype.com",
)
DEFAULT_SAMPLE_COUNT = 5
MAX_SAMPLE_ATTEMPTS = 25
SYNC_GRACE_MS = 48 * 60 * 60 * 1000
MIN_MATURE_RECALL = 0.90
TIME_TOLERANCE_SECONDS = 0.05
SEGMENT_INFO_BATCH_SIZE = 30


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def parse_skip_segments_payload(raw: bytes) -> dict[str, dict]:
    """Parse /api/skipSegments/{prefix} response into a UUID-keyed dict of normalized segments."""
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("invalid JSON payload") from error

    if not isinstance(data, list):
        raise ValueError("expected a JSON array")

    parsed: dict[str, dict] = {}
    for video_entry in data:
        if not isinstance(video_entry, dict):
            raise ValueError("expected video entry object")
        video_id = video_entry.get("videoID")
        segments = video_entry.get("segments")
        if not isinstance(video_id, str) or not video_id or not isinstance(segments, list):
            raise ValueError("video entry missing videoID or segments list")
        for segment in segments:
            if not isinstance(segment, dict):
                raise ValueError("expected segment object")
            uuid = segment.get("UUID")
            category = segment.get("category")
            action_type = segment.get("actionType")
            bounds = segment.get("segment")
            if (
                not isinstance(uuid, str)
                or not uuid
                or not isinstance(category, str)
                or not category
                or not isinstance(action_type, str)
                or not action_type
                or not isinstance(bounds, list)
                or len(bounds) != 2
                or not _is_number(bounds[0])
                or not _is_number(bounds[1])
            ):
                raise ValueError("segment missing required fields or valid segment bounds")
            cid_raw = segment.get("cid")
            cid = "" if cid_raw is None else str(cid_raw)
            parsed[uuid] = {
                "videoID": video_id,
                "cid": cid,
                "UUID": uuid,
                "category": category,
                "actionType": action_type,
                "startTime": float(bounds[0]),
                "endTime": float(bounds[1]),
            }
    return parsed


def fetch_reference_samples(
    upstreams: tuple[str, ...] = DEFAULT_REFERENCE_UPSTREAMS,
    sample_count: int = DEFAULT_SAMPLE_COUNT,
    max_attempts: int = MAX_SAMPLE_ATTEMPTS,
) -> tuple[str, dict[str, dict[str, dict]]]:
    """Collect non-empty random 4-hex /api/skipSegments buckets from an official upstream."""
    last_error = "no official upstream responded"
    for upstream in upstreams:
        samples: dict[str, dict[str, dict]] = {}
        tried_prefixes: set[str] = set()
        attempts = 0
        while len(samples) < sample_count and attempts < max_attempts:
            prefix = f"{secrets.randbelow(0x10000):04x}"
            if prefix in tried_prefixes:
                continue
            tried_prefixes.add(prefix)
            attempts += 1

            status, body, error = pinned_https_get(upstream, f"/api/skipSegments/{prefix}")
            if status is None:
                last_error = f"{upstream}: {error}"
                break
            if status == 404:
                continue
            if status != 200:
                last_error = f"{upstream}: HTTP {status} on /api/skipSegments/{prefix}"
                continue
            try:
                parsed = parse_skip_segments_payload(body)
            except ValueError as err:
                last_error = f"{upstream}: invalid payload on /api/skipSegments/{prefix}: {err}"
                continue
            if parsed:
                samples[prefix] = parsed

        if len(samples) >= sample_count:
            return upstream, samples

    raise RuntimeError(f"Failed to collect {sample_count} reference sample buckets: {last_error}")


def _fetch_segment_info_chunk(upstream: str, chunk: list[str], result: dict[str, dict]) -> None:
    if not chunk:
        return
    query = urlencode({"UUIDs": json.dumps(chunk)})
    status, body, error = pinned_https_get(upstream, f"/api/segmentInfo?{query}")
    if status is None:
        raise RuntimeError(f"Failed to query {upstream} /api/segmentInfo: {error}")
    if status == 400:
        # Upstream returns HTTP 400 if none of the requested UUIDs exist.
        if len(chunk) == 1:
            return
        mid = len(chunk) // 2
        _fetch_segment_info_chunk(upstream, chunk[:mid], result)
        _fetch_segment_info_chunk(upstream, chunk[mid:], result)
        return
    if status != 200:
        raise RuntimeError(f"Unexpected HTTP {status} from {upstream} /api/segmentInfo")
    try:
        items = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as err:
        raise RuntimeError(f"Invalid JSON from {upstream} /api/segmentInfo") from err
    if not isinstance(items, list):
        raise RuntimeError(f"Expected JSON array from {upstream} /api/segmentInfo")
    for item in items:
        if isinstance(item, dict) and isinstance(item.get("UUID"), str):
            result[item["UUID"]] = item


def fetch_upstream_segment_info(upstream: str, uuids: list[str]) -> dict[str, dict]:
    """Batch-fetch authoritative segment metadata from upstream /api/segmentInfo."""
    unique_uuids = list(dict.fromkeys(uuids))
    result: dict[str, dict] = {}
    for index in range(0, len(unique_uuids), SEGMENT_INFO_BATCH_SIZE):
        chunk = unique_uuids[index : index + SEGMENT_INFO_BATCH_SIZE]
        _fetch_segment_info_chunk(upstream, chunk, result)
    return result


def _matches_reference(candidate: dict, reference: dict) -> bool:
    if (
        candidate["videoID"] != reference["videoID"]
        or candidate["category"] != reference["category"]
        or candidate["actionType"] != reference["actionType"]
    ):
        return False
    if candidate["cid"] and reference["cid"] and candidate["cid"] != reference["cid"]:
        return False
    if abs(candidate["startTime"] - reference["startTime"]) > TIME_TOLERANCE_SECONDS:
        return False
    if abs(candidate["endTime"] - reference["endTime"]) > TIME_TOLERANCE_SECONDS:
        return False
    return True


def _matches_segment_info(candidate: dict, info: dict) -> bool:
    start_time = info.get("startTime")
    end_time = info.get("endTime")
    if not _is_number(start_time) or not _is_number(end_time):
        return False
    if (
        info.get("videoID") != candidate["videoID"]
        or info.get("category") != candidate["category"]
        or info.get("actionType") != candidate["actionType"]
    ):
        return False
    info_cid = "" if info.get("cid") is None else str(info.get("cid"))
    if info_cid and candidate["cid"] and info_cid != candidate["cid"]:
        return False
    if abs(float(start_time) - candidate["startTime"]) > TIME_TOLERANCE_SECONDS:
        return False
    if abs(float(end_time) - candidate["endTime"]) > TIME_TOLERANCE_SECONDS:
        return False
    return True


def compare_candidate_with_reference(
    candidate_buckets: dict[str, dict[str, dict]],
    reference_buckets: dict[str, dict[str, dict]],
    fetch_segment_info_fn: Callable[[list[str]], dict[str, dict]],
    now_ms: int | None = None,
    min_mature_recall: float = MIN_MATURE_RECALL,
    sync_grace_ms: int = SYNC_GRACE_MS,
) -> tuple[bool, str]:
    """Compare candidate server buckets against reference upstream buckets."""
    effective_now_ms = int(time.time() * 1000) if now_ms is None else now_ms

    extra_segments: list[tuple[str, dict]] = []
    for bucket, ref_bucket in reference_buckets.items():
        cand_bucket = candidate_buckets.get(bucket, {})
        for uuid, cand_seg in cand_bucket.items():
            ref_seg = ref_bucket.get(uuid)
            if ref_seg is not None:
                if not _matches_reference(cand_seg, ref_seg):
                    return False, f"tampered segment fields for UUID {uuid} in bucket {bucket}"
            else:
                extra_segments.append((bucket, cand_seg))

    verified_tie_keys: set[tuple[str, str, str, str]] = set()
    if extra_segments:
        extra_info_map = fetch_segment_info_fn([seg["UUID"] for _, seg in extra_segments])
        for bucket, seg in extra_segments:
            info = extra_info_map.get(seg["UUID"])
            if info is None:
                return False, f"unverified segment UUID {seg['UUID']} in bucket {bucket} (not found on official upstream)"
            if not _matches_segment_info(seg, info):
                return False, f"tampered segment data for UUID {seg['UUID']} in bucket {bucket}"
            if info.get("shadowHidden", 0) != 0:
                return False, f"served shadow-hidden segment UUID {seg['UUID']} in bucket {bucket}"
            verified_tie_keys.add((bucket, seg["videoID"], seg["cid"], seg["category"]))
            verified_tie_keys.add((bucket, seg["videoID"], "", seg["category"]))

    matched_count = 0
    potentially_missing: list[tuple[str, dict]] = []
    for bucket, ref_bucket in reference_buckets.items():
        cand_bucket = candidate_buckets.get(bucket, {})
        for uuid, ref_seg in ref_bucket.items():
            if uuid in cand_bucket:
                matched_count += 1
            elif (bucket, ref_seg["videoID"], ref_seg["cid"], ref_seg["category"]) in verified_tie_keys or (
                bucket,
                ref_seg["videoID"],
                "",
                ref_seg["category"],
            ) in verified_tie_keys:
                matched_count += 1
            else:
                potentially_missing.append((bucket, ref_seg))

    mature_missing: list[tuple[str, dict]] = []
    mature_missing_per_bucket: dict[str, int] = {}
    if potentially_missing:
        miss_info_map = fetch_segment_info_fn([seg["UUID"] for _, seg in potentially_missing])
        for bucket, ref_seg in potentially_missing:
            info = miss_info_map.get(ref_seg["UUID"])
            if info is not None:
                if info.get("hidden", 0) != 0 or info.get("shadowHidden", 0) != 0:
                    continue
                submitted = info.get("timeSubmitted")
                if _is_number(submitted) and effective_now_ms - int(submitted) < sync_grace_ms:
                    continue
            mature_missing.append((bucket, ref_seg))
            mature_missing_per_bucket[bucket] = mature_missing_per_bucket.get(bucket, 0) + 1

        for bucket, miss_count in mature_missing_per_bucket.items():
            if len(candidate_buckets.get(bucket, {})) == 0 and miss_count >= 3:
                return (
                    False,
                    f"returned 0 segments for non-empty upstream bucket {bucket} ({miss_count} mature segments missing)",
                )

    mature_total = matched_count + len(mature_missing)
    if mature_total > 0:
        recall = matched_count / mature_total
        if recall < min_mature_recall:
            return (
                False,
                f"stale or incomplete data: matched {matched_count}/{mature_total} mature upstream segments ({recall:.0%} < {min_mature_recall:.0%})",
            )

    return (
        True,
        f"matched {matched_count}/{mature_total} mature segments across {len(reference_buckets)} random buckets, 0 unverified",
    )


def probe_server_consistency(
    origin: str,
    reference_upstream: str,
    reference_buckets: dict[str, dict[str, dict]],
) -> tuple[bool, str]:
    """Fetch sampled /api/skipSegments buckets from candidate origin and verify consistency."""
    if origin.rstrip("/") == reference_upstream.rstrip("/"):
        return True, "reference upstream"

    candidate_buckets: dict[str, dict[str, dict]] = {}
    for bucket in reference_buckets:
        status, body, error = pinned_https_get(origin, f"/api/skipSegments/{bucket}")
        if status is None:
            return False, error
        if status == 404:
            candidate_buckets[bucket] = {}
            continue
        if status != 200:
            return False, f"GET /api/skipSegments/{bucket} returned HTTP {status}"
        try:
            candidate_buckets[bucket] = parse_skip_segments_payload(body)
        except ValueError as err:
            return False, f"invalid JSON payload on /api/skipSegments/{bucket}: {err}"

    return compare_candidate_with_reference(
        candidate_buckets,
        reference_buckets,
        lambda uuids: fetch_upstream_segment_info(reference_upstream, uuids),
    )
