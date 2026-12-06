"""Opt-in, read-only audit of cached video IDs against the owning YouTube channel.

Usage:
  python -m rg_youtube_control.inventory_audit --db "PATH_TO_DB" --profile live \
      --channel-id UCTZxf8k7ADN4XXqUVixBloA --limit 100

Output: JSON to stdout only. Never deletes, uploads, updates or publishes.
No scheduled execution, no filesystem writes, no mutation of the SQLite DB.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path
# pathlib.as_uri handles Windows drive letters and spaces correctly.

from .service import plan_video_inventory_reconciliation


def read_cached_videos(db_path: Path, profile: str, limit: int) -> list[dict]:
    """Open the cache with SQLite mode=ro; refuse missing files."""
    if not db_path.is_file():
        raise FileNotFoundError(str(db_path))
    uri = db_path.resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as conn:
        conn.row_factory = sqlite3.Row
        records = conn.execute(
            """SELECT video_id, title, privacy_status, channel_id
               FROM videos WHERE profile=? ORDER BY last_synced_at DESC LIMIT ?""",
            (profile, limit),
        ).fetchall()
        return [dict(record) for record in records]


def audit_cached_inventory(
    cached_rows: list[dict], api_video_details, *,
    expected_channel_id: str, batch_size: int = 50,
) -> dict:
    """API getter must accept a list of video IDs. Missing IDs are unverified."""
    if not expected_channel_id:
        raise ValueError("expected_channel_id must be supplied")
    if not 1 <= batch_size <= 50:
        raise ValueError("batch_size must be 1..50")
    rows = [r for r in cached_rows
            if str(r.get("channel_id") or "") == expected_channel_id
            and str(r.get("video_id") or "")]
    if not rows:
        raise ValueError("No cached videos belong to the selected channel; refusing empty all-clear")
    ids = list(dict.fromkeys(str(row["video_id"]) for row in rows))
    requested_ids = set(ids)
    remote = []
    for i in range(0, len(ids), batch_size):
        remote.extend(api_video_details(ids[i:i + batch_size]))
    other_channel_ids = []
    unrequested_ids = []
    normalized = []
    for item in remote:
        video_id = str(item.get("id") or "")
        if video_id not in requested_ids:
            unrequested_ids.append(video_id)
            continue
        snippet = item.get("snippet") or {}
        owner = str(snippet.get("channelId") or "")
        if owner != expected_channel_id:
            other_channel_ids.append(video_id)
            continue
        normalized.append({
            "video_id": video_id,
            "title": str(snippet.get("title") or ""),
            "privacy_status": str((item.get("status") or {}).get("privacyStatus") or ""),
        })
    report = plan_video_inventory_reconciliation(rows, normalized)
    report.update({
        "profile_cached_rows": len(cached_rows),
        "channel_id": expected_channel_id,
        "api_queries": (len(ids) + batch_size - 1) // batch_size,
        "inaccessible_or_absent_unverified_ids":
            report.pop("not_in_scan_unverified_ids"),
        "unexpected_channel_ids": sorted(other_channel_ids),
        "unrequested_api_ids": sorted(unrequested_ids),
        "warning": "Missing from videos.list does not prove deletion. Review in YouTube Studio.",
    })
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--channel-id", required=True)
    parser.add_argument("--limit", type=int, default=100)
    args = parser.parse_args(argv)
    if not 1 <= args.limit <= 500:
        parser.error("--limit must be 1..500")
    from .config import PROFILE_TARGETS
    if PROFILE_TARGETS.get(args.profile) != args.channel_id:
        parser.error("Profile and channel ID mismatch")
    from .youtube_api import YouTubeClient
    rows = read_cached_videos(args.db, args.profile, args.limit)
    if not rows:
        parser.error("No cached records for this profile; refusing an empty all-clear")
    client = YouTubeClient(profile=args.profile)
    authenticated_channel = str(client.my_channel().get("id") or "")
    if authenticated_channel != args.channel_id:
        parser.error("OAuth profile does not own the expected channel")
    report = audit_cached_inventory(
        rows, client.video_details, expected_channel_id=args.channel_id
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
