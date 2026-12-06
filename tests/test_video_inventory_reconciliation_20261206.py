"""Safety tests for inventory reconciliation after renamed/deleted streams."""

from rg_youtube_control.service import plan_video_inventory_reconciliation


def test_rename_926_is_same_video_id_not_a_new_upload():
    cached = [{"video_id": "eU3QZlSu4-A", "title": "ЗАПИС СТРІМУ 924", "privacy_status": "public"}]
    remote = [{"video_id": "eU3QZlSu4-A", "title": "ЗАПИС СТРІМУ 926", "privacy_status": "public"}]
    report = plan_video_inventory_reconciliation(cached, remote)
    assert len(report["renamed"]) == 1
    assert report["new_remote_ids"] == []
    assert report["confirmed_absent_ids"] == []
    assert report["database_changes"] == report["youtube_changes"] == 0


def test_missing_from_recent_uploads_is_not_automatically_deleted():
    cached = [{"video_id": "old924", "title": "ЗАПИС СТРІМУ 924"}]
    report = plan_video_inventory_reconciliation(cached, [])
    assert report["confirmed_absent_ids"] == []
    assert report["not_in_scan_unverified_ids"] == ["old924"]


def test_confirmed_absence_is_only_reported_not_applied():
    cached = [{"video_id": "old924", "title": "ЗАПИС СТРІМУ 924"}]
    report = plan_video_inventory_reconciliation(
        cached, [], authoritative_absent_ids={"old924"}
    )
    assert report["confirmed_absent_ids"] == ["old924"]
    assert report["database_changes"] == report["youtube_changes"] == 0


def test_privacy_change_is_only_reported():
    cached = [{"video_id": "123", "title": "A", "privacy_status": "private"}]
    remote = [{"video_id": "123", "title": "A", "privacy_status": "public"}]
    report = plan_video_inventory_reconciliation(cached, remote)
    assert report["privacy_changed"][0]["video_id"] == "123"
    assert report["database_changes"] == 0
