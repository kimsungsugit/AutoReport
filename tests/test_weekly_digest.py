from __future__ import annotations

from datetime import date, datetime

from scripts import hub_routes, weekly_digest as wd

SNAPSHOT = {
    "generated_at": "2026-12-11T09:05:00",
    "items": [
        {"key": "APPL-7", "summary": "보고서 자동화", "type": "task", "status": "in_progress", "status_name": "진행 중",
         "end": "2026-12-12", "weekly_report": True, "project": "AutoReport"},
        {"key": "APPL-8", "summary": "UDS 시퀀스", "type": "task", "status": "pending", "status_name": "할 일",
         "end": "2026-12-16", "weekly_report": True},
        {"key": "APPL-9", "summary": "지연 작업", "type": "task", "status": "pending", "end": "2026-12-01", "weekly_report": False},
        {"key": "APPL-1", "summary": "큰틀", "type": "epic", "status": "in_progress", "weekly_report": True},
    ],
}
COMMITS = {"AutoReport": [{"sha": "abc1234", "date": "2026-12-10", "subject": "APPL-7 허브 디자인 개편"},
                          {"sha": "def5678", "date": "2026-12-09", "subject": "테스트 정리"}]}
ACTIVITY = [{"type": "schedule_completed", "title": "APPL-7 리뷰 반영", "metadata": {"jiraKey": "APPL-7"}},
            {"type": "mail_summary", "title": "견적 요청", "metadata": {}}]


def test_week_helpers():
    assert wd.week_range(date(2026, 12, 10)) == (date(2026, 12, 7), date(2026, 12, 13))
    assert wd.week_label(date(2026, 12, 10)) == "2026-W50"
    assert wd.should_run_auto(datetime(2026, 12, 9, 16, 0)) is False
    assert wd.should_run_auto(datetime(2026, 12, 11, 14, 59)) is False


def test_build_digest_maps_evidence_to_flagged_tasks():
    digest = wd.build_digest(date(2026, 12, 10), COMMITS, ACTIVITY, SNAPSHOT)
    items = {it["key"]: it for it in digest["report_items"]}
    assert set(items) == {"APPL-7", "APPL-8"}
    assert items["APPL-7"]["commits"] == ["APPL-7 허브 디자인 개편 (AutoReport abc1234)"]
    assert items["APPL-7"]["activity"] == ["일정 완료: APPL-7 리뷰 반영"]
    assert [it["key"] for it in digest["upcoming"]] == ["APPL-8"]
    assert [it["key"] for it in digest["overdue"]] == ["APPL-9"]
    assert digest["commit_counts"] == {"AutoReport": 2}
    md = wd.render_markdown(digest)
    assert "## 주간보고 대상 작업" in md and "APPL-8 UDS 시퀀스" in md and "이번 주 기록된 근거 없음" in md
    assert "테스트 정리" in md


def test_comments_go_to_approval_queue_only_with_evidence(tmp_path, monkeypatch):
    monkeypatch.setattr(hub_routes, "CHANGES_DIR", tmp_path)
    monkeypatch.setattr(hub_routes, "CHANGES_QUEUE", tmp_path / "queue.json")
    monkeypatch.setattr(hub_routes, "TASKS_JSON", tmp_path / "tasks.json")
    monkeypatch.setattr(hub_routes, "_portal_enabled", lambda: False)
    monkeypatch.setattr(hub_routes, "_notify_change", lambda change: None)
    digest = wd.build_digest(date(2026, 12, 10), COMMITS, ACTIVITY, SNAPSHOT)
    ids = wd.propose_comments(digest)
    queue = hub_routes.load_changes()
    assert len(ids) == 1 and queue[0]["type"] == "comment" and queue[0]["key"] == "APPL-7"
    assert queue[0]["text"].startswith("[주간보고 2026-W50]") and "허브 디자인 개편" in queue[0]["text"]


def test_comment_change_applies_add_comment(tmp_path, monkeypatch):
    monkeypatch.setattr(hub_routes, "CHANGES_DIR", tmp_path)
    monkeypatch.setattr(hub_routes, "CHANGES_QUEUE", tmp_path / "queue.json")
    monkeypatch.setattr(hub_routes, "CHANGES_LOG", tmp_path / "log.jsonl")
    monkeypatch.setattr(hub_routes, "TASKS_JSON", tmp_path / "tasks.json")
    monkeypatch.setattr(hub_routes, "_portal_enabled", lambda: False)
    monkeypatch.setattr(hub_routes, "_notify_change", lambda change: None)
    monkeypatch.setattr(hub_routes, "start_refresh", lambda: True)
    calls = []

    class Provider:
        last_error = ""

        def add_comment(self, key, text):
            calls.append((key, text))
            return True

    change = hub_routes.create_change({"key": "APPL-7", "type": "comment", "text": "진행 메모"})
    ctx = hub_routes.HubContext(lambda *a, **k: None, lambda: "", lambda: Provider(), lambda p: (None, {}), lambda: "")
    result = hub_routes.decide_change(change["id"], True, ctx)
    assert result["status"] == "approved" and calls == [("APPL-7", "진행 메모")]
    import pytest

    with pytest.raises(ValueError):
        hub_routes.create_change({"key": "APPL-7", "type": "comment"})
