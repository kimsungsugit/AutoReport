from __future__ import annotations

import json
import subprocess
from datetime import date, datetime

from scripts import daily_brief

TODAY = date(2026, 12, 10)


def task(key, end, status="todo", summary="작업"):
    return {"key": key, "type": "task", "status": status, "end": end, "summary": f"{summary} {key}"}


SNAP = {"items": [
    task("A-1", "2026-12-08"), task("A-2", "2026-12-10"), task("A-3", "2026-12-11"),
    task("A-4", "2026-12-20", status="in_progress"), task("A-5", ""), task("A-6", "2026-12-09", status="done"),
    {"key": "E-1", "type": "epic", "status": "todo", "end": "2026-12-01", "summary": "큰틀"},
]}


def test_top_today_orders_overdue_today_in_progress():
    keys = [t["key"] for t in daily_brief.top_today(daily_brief.open_tasks(SNAP), TODAY)]
    assert keys == ["A-1", "A-2", "A-4"]


def test_morning_brief_text():
    title, message = daily_brief.morning_brief(SNAP, TODAY, 2, {"ok": True})
    assert title == "오늘 마감 1건, 지연 1건"
    assert "A-1 작업 A-1 (지연)" in message and "(오늘 마감)" in message and "(마감 12-20)" in message
    assert "승인 대기 2건" in message


def test_morning_brief_without_snapshot_explains():
    title, message = daily_brief.morning_brief({}, TODAY, 0, {"ok": False})
    assert title == "오늘 마감 0건, 지연 0건" and "회사망" in message


def test_morning_brief_stale_snapshot_note():
    _, message = daily_brief.morning_brief(SNAP, TODAY, 0, {"ok": False, "last_success_at": "2026-12-09T17:05:00"})
    assert "2026-12-09 17:05 기준" in message


def test_evening_wrap_friday_rolls_to_monday():
    snap = {"items": [task("B-1", "2026-12-14"), task("B-2", "2026-12-12")]}
    projects = [{"name": "AutoReport", "dirty": 3, "commits": 2}, {"name": "Email", "dirty": 0, "commits": 1}]
    title, message = daily_brief.evening_wrap(snap, date(2026, 12, 11), 1, projects)
    assert title == "오늘 커밋 3건, 다음 근무일 마감 1건"
    assert "- AutoReport 파일 3개" in message and "Email" not in message
    assert "다음 근무일(12/14) 마감" in message and "B-1" in message and "B-2" not in message


def test_evening_wrap_clean():
    title, message = daily_brief.evening_wrap(SNAP, TODAY, 0, [])
    assert title == "오늘 커밋 0건, 내일 마감 1건" and "커밋 안 한 변경이 없습니다." in message


def test_due_kind_once_per_day():
    assert daily_brief.due_kind(datetime(2026, 12, 10, 7, 30), {}) == ""
    assert daily_brief.due_kind(datetime(2026, 12, 10, 8, 5), {}) == "morning"
    assert daily_brief.due_kind(datetime(2026, 12, 10, 9, 5), {"morning": "2026-12-10"}) == ""
    assert daily_brief.due_kind(datetime(2026, 12, 10, 18, 5), {"morning": "2026-12-10"}) == "evening"
    assert daily_brief.due_kind(datetime(2026, 12, 10, 19, 5), {"morning": "2026-12-10", "evening": "2026-12-10"}) == ""
    assert daily_brief.due_kind(datetime(2026, 12, 12, 9, 0), {}) == ""


def test_project_states_counts_git(tmp_path):
    repo = tmp_path / "proj"
    repo.mkdir()
    run = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)
    run("init", "-q")
    run("-c", "user.email=a@b", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "first")
    (repo / "x.txt").write_text("x", encoding="utf-8")
    states = daily_brief.project_states(date.today(), [{"name": "p", "path": str(repo)}, {"name": "off", "path": str(repo), "enabled": False}])
    assert states == [{"name": "p", "dirty": 1, "commits": 1}]


def test_run_auto_records_state(tmp_path, monkeypatch):
    monkeypatch.setattr(daily_brief, "STATE_JSON", tmp_path / "state.json")
    monkeypatch.setattr(daily_brief, "build", lambda kind, today: ("t", "m"))
    sent = []
    monkeypatch.setattr(daily_brief, "send", lambda kind, title, message: sent.append(kind) or True)

    class FixedNow(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 10, 8, 5)

    monkeypatch.setattr(daily_brief, "datetime", FixedNow)
    daily_brief.run(["--auto"])
    daily_brief.run(["--auto"])
    assert sent == ["morning"]
    assert json.loads((tmp_path / "state.json").read_text(encoding="utf-8"))["morning"] == "2026-12-10"
