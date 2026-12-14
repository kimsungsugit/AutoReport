from __future__ import annotations

import json
from datetime import date

import pytest

from scripts import refresh_schedule as rs


def _issue(key, summary, *, kind="작업", status="진행 중", category="indeterminate", start="", end="", epic=""):
    return {
        "key": key,
        "fields": {
            "summary": summary,
            "issuetype": {"name": kind},
            "status": {"name": status, "statusCategory": {"key": category}},
            rs.START_FIELD: start,
            rs.END_FIELD: end,
            "customfield_10008": epic,
            "updated": "2026-12-09T10:00:00.000+0900",
        },
    }


ISSUES = [
    _issue("APPL-1", "큰틀", kind="에픽", start="2026-12-01", end="2026-12-31"),
    _issue("APPL-2", "지난 작업", start="2026-12-01", end="2026-12-08", epic="APPL-1"),
    _issue("APPL-3", "곧 마감", start="2026-12-09", end="2026-12-11", epic="APPL-1"),
    _issue("APPL-4", "끝난 작업", status="완료", category="done", start="2026-12-01", end="2026-12-05", epic="APPL-1"),
    _issue("APPL-5", "날짜 없음", status="할 일", category="new"),
]


def normalize(issues=ISSUES):
    return rs.normalize_issues(
        issues,
        epic_link_field="customfield_10008",
        epic_summaries={"APPL-1": "큰틀"},
        project_epics={"APPL-1": "GreencoreMaster"},
        jira_base="https://jira.example.com",
    )


def test_normalize_maps_types_status_and_project():
    items = {it["key"]: it for it in normalize()}
    assert items["APPL-1"]["type"] == "epic"
    assert items["APPL-1"]["epic_key"] == "APPL-1"
    assert items["APPL-2"]["status"] == "in_progress"
    assert items["APPL-4"]["status"] == "done"
    assert items["APPL-5"]["status"] == "pending"
    assert items["APPL-2"]["project"] == "GreencoreMaster"
    assert items["APPL-2"]["url"] == "https://jira.example.com/browse/APPL-2"
    assert len(items["APPL-2"]["rev"]) == 12


def test_rev_changes_when_dates_change():
    first = normalize()[0]["rev"]
    moved = [_issue("APPL-1", "큰틀", kind="에픽", start="2026-12-01", end="2027-01-15")]
    assert normalize(moved)[0]["rev"] != first


def test_alerts():
    alerts = rs.compute_alerts(normalize(), date(2026, 12, 10), overload_threshold=1)
    assert alerts["overdue"] == ["APPL-2"]
    assert alerts["due_soon"] == ["APPL-3"]
    assert alerts["missing_dates"] == ["APPL-5"]
    assert alerts["overload"] == []


def test_overload_detection():
    issues = [_issue(f"APPL-{n}", "x", start="2026-12-10", end="2026-12-11") for n in range(10, 13)]
    alerts = rs.compute_alerts(normalize(issues), date(2026, 12, 10), overload_threshold=2)
    assert alerts["overload"][0]["date"] == "2026-12-10"
    assert alerts["overload"][0]["count"] == 3


def test_run_from_json_writes_snapshot(tmp_path, monkeypatch):
    monkeypatch.setattr(rs, "TASKS_JSON", tmp_path / "tasks.json")
    monkeypatch.setattr(rs, "STATUS_JSON", tmp_path / "status.json")
    source = tmp_path / "search.json"
    source.write_text(json.dumps({"jira_base": "https://jira.example.com", "issues": ISSUES}), encoding="utf-8")
    assert rs.run(["--from-json", str(source), "--today", "2026-12-10", "--no-notify"]) == 0
    snapshot = json.loads((tmp_path / "tasks.json").read_text(encoding="utf-8"))
    assert snapshot["stats"]["tasks"] == 4
    assert snapshot["stats"]["overdue"] == 1
    assert json.loads((tmp_path / "status.json").read_text(encoding="utf-8"))["ok"] is True


def test_run_failure_records_status(tmp_path, monkeypatch):
    monkeypatch.setattr(rs, "TASKS_JSON", tmp_path / "tasks.json")
    monkeypatch.setattr(rs, "STATUS_JSON", tmp_path / "status.json")
    assert rs.run(["--from-json", str(tmp_path / "missing.json"), "--no-notify"]) == 1
    status = json.loads((tmp_path / "status.json").read_text(encoding="utf-8"))
    assert status["ok"] is False
    assert status["consecutive_failures"] == 1


def test_new_overdue_only_reports_new_keys(monkeypatch):
    sent = []
    import notify
    monkeypatch.setattr(notify, "send_notification", lambda **kw: sent.append(kw) or True)
    current = rs.build_snapshot(normalize(), date(2026, 12, 10), source="t", jira_base="", overload_threshold=4)
    previous = {"today": "2026-12-10", "alerts": {"overdue": ["APPL-2"]}}
    assert rs.notify_new_overdue(previous, current) == []
    assert rs.notify_new_overdue({}, current) == ["APPL-2"]
    assert len(sent) == 1


def test_describe_error_maps_connection_refused_to_friendly_message():
    import urllib.error

    import refresh_schedule

    exc = urllib.error.URLError(ConnectionRefusedError(10061, "refused"))
    assert "회사망/VPN" in refresh_schedule.describe_error(exc)
    auth = urllib.error.HTTPError("https://jira", 401, "Unauthorized", {}, None)
    assert "JIRA_TOKEN" in refresh_schedule.describe_error(auth)
    assert refresh_schedule.describe_error(ValueError("x")) == "ValueError: x"
