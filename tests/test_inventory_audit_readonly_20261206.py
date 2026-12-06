"""Regression tests for opt-in read-only video inventory audit."""
import sqlite3

from rg_youtube_control.inventory_audit import (
    audit_cached_inventory,
    read_cached_videos,
)


CHANNEL = "UCTZxf8k7ADN4XXqUVixBloA"


def row(video_id, title):
    return {"video_id": video_id, "title": title,
            "privacy_status": "public", "channel_id": CHANNEL}


def remote(video_id, title):
    return {"id": video_id, "snippet": {"title": title, "channelId": CHANNEL},
            "status": {"privacyStatus": "public"}}


def test_renamed_926_reported_by_video_id_without_upload():
    seen = []
    def fetch(ids):
        seen.append(ids)
        return [remote("eU3QZlSu4-A", "ЗАПИС СТРІМУ 926")]
    report = audit_cached_inventory(
        [row("eU3QZlSu4-A", "ЗАПИС СТРІМУ 924")],
        fetch, expected_channel_id=CHANNEL,
    )
    assert seen == [["eU3QZlSu4-A"]]
    assert len(report["renamed"]) == 1
    assert not report["new_remote_ids"]
    assert report["database_changes"] == report["youtube_changes"] == 0


def test_deleted_924_is_unverified_and_never_removed():
    report = audit_cached_inventory(
        [row("1V5-Q2Cp8eg", "ЗАПИС СТРІМУ 924")],
        lambda ids: [], expected_channel_id=CHANNEL,
    )
    assert report["inaccessible_or_absent_unverified_ids"] == ["1V5-Q2Cp8eg"]
    assert report["confirmed_absent_ids"] == []
    assert report["database_changes"] == 0


def test_only_expected_channel_is_queried_and_unexpected_owner_flagged():
    requested = []
    def fetch(ids):
        requested.extend(ids)
        return [remote("same", "Current"), {
            "id": "wrong", "snippet": {"title": "Other", "channelId": "OTHER"},
            "status": {"privacyStatus": "public"},
        }]
    report = audit_cached_inventory(
        [row("same", "Old"), row("wrong", "Old"),
         {"video_id": "outside", "channel_id": "OTHER"}],
        fetch, expected_channel_id=CHANNEL,
    )
    assert requested == ["same", "wrong"]
    assert report["unexpected_channel_ids"] == ["wrong"]
    assert "outside" not in report["inaccessible_or_absent_unverified_ids"]


def test_bounded_api_batches():
    ids = [row(str(i), str(i)) for i in range(105)]
    batches = []
    def fetch(chunk):
        batches.append(len(chunk))
        return [remote(i, i) for i in chunk]
    report = audit_cached_inventory(ids, fetch, expected_channel_id=CHANNEL)
    assert batches == [50, 50, 5]
    assert report["api_queries"] == 3


def test_sqlite_readonly_connection_does_not_change_database(tmp_path):
    db = tmp_path / "audit.sqlite"
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE videos (video_id TEXT, title TEXT, "
                     "privacy_status TEXT, channel_id TEXT, profile TEXT, "
                     "last_synced_at TEXT)")
        conn.execute("INSERT INTO videos VALUES (?, ?, ?, ?, ?, ?)",
                     ("926", "Test", "public", CHANNEL, "live", "2026-12-06"))
    before = db.read_bytes()
    assert read_cached_videos(db, "live", 10)[0]["video_id"] == "926"
    assert db.read_bytes() == before


def test_wrong_channel_cached_rows_fail_closed():
    import pytest
    with pytest.raises(ValueError, match="No cached videos belong"):
        audit_cached_inventory(
            [{"video_id": "other", "title": "Other", "channel_id": "OTHER"}],
            lambda ids: [], expected_channel_id=CHANNEL,
        )


def test_unrequested_youtube_ids_are_quarantined():
    def fetch(ids):
        return [remote(ids[0], "Valid"), remote("unexpected", "Invalid extra")]
    report = audit_cached_inventory(
        [row("known", "Original")], fetch, expected_channel_id=CHANNEL,
    )
    assert report["unrequested_api_ids"] == ["unexpected"]
    assert report["new_remote_ids"] == []
    assert report["remote_count"] == 1
