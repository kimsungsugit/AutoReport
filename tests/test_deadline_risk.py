from datetime import date, datetime

from scripts import deadline_risk, notify

TODAY = date(2026, 12, 11)  # 금요일 → 2근무일 뒤는 12월 15일(화)


def _snap():
    return {"items": [
        {"key": "A-1", "type": "task", "status": "in_progress", "summary": "조용한 작업", "end": "2026-12-14", "project": "P"},
        {"key": "A-2", "type": "task", "status": "todo", "summary": "커밋 있는 작업", "end": "2026-12-15", "project": "P"},
        {"key": "A-3", "type": "task", "status": "todo", "summary": "메일 활동 있는 작업", "end": "2026-12-11", "project": "P"},
        {"key": "A-4", "type": "task", "status": "todo", "summary": "먼 작업", "end": "2026-12-20", "project": "P"},
        {"key": "A-5", "type": "task", "status": "done", "summary": "끝난 작업", "end": "2026-12-12"},
        {"key": "A-6", "type": "task", "status": "todo", "summary": "프로젝트만 바쁨", "end": "2026-12-15", "project": "P"},
    ]}


def test_risk_finds_quiet_tasks_near_deadline():
    progress = {"A-2": {"last_commit": "2026-12-10"}, "A-6": {"last_commit": "", "project_commits": 4}}
    res = deadline_risk.compute(TODAY, _snap(), progress, activity=lambda key: ["메일"] if key == "A-3" else [])
    assert res["until"] == "2026-12-15"
    assert [(r["key"], r["level"]) for r in res["items"]] == [("A-1", "high"), ("A-6", "medium")]


def test_notify_once_per_business_day(tmp_path, monkeypatch):
    monkeypatch.setattr(deadline_risk, "STATE_JSON", tmp_path / "state.json")
    sent = []
    monkeypatch.setattr(notify, "send_notification", lambda title, message, **kw: sent.append((title, message, kw)) or True)
    res = deadline_risk.compute(TODAY, _snap(), {}, activity=lambda key: [])
    assert deadline_risk.notify_once(res, datetime(2026, 12, 11, 8, 30)) is False  # 9시 전
    assert deadline_risk.notify_once(res, datetime(2026, 12, 11, 9, 5)) is True
    assert deadline_risk.notify_once(res, datetime(2026, 12, 11, 15, 0)) is False  # 하루 한 번
    assert deadline_risk.notify_once(res, datetime(2026, 12, 12, 10, 0)) is False  # 토요일
    assert len(sent) == 1 and sent[0][0].startswith("마감 위험") and sent[0][2]["priority"] == 4
