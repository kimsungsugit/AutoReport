import json
from datetime import date

from scripts import portal_sync, weekly_digest


def test_brief_extras_builds_briefing_and_metrics(tmp_path, monkeypatch):
    monkeypatch.setattr(portal_sync, "PLACES_JSON", tmp_path / "places.json")
    report = {"projects": [
        {"name": "AutoReport", "dirty": 20, "jira_open": 0, "jira_late": 0, "last_commit": "2026-12-09",
         "history": [{"date": "2026-12-10", "count": 3}, {"date": "2026-12-11", "count": 1}],
         "jira": [], "current": {"recent": [{"subject": "허브 챗"}]}},
        {"name": "GreencoreMaster", "dirty": 0, "jira_open": 4, "jira_late": 1, "last_commit": "2026-12-09T10:00",
         "history": [{"date": "2026-12-10", "count": 9}],
         "jira": [{"key": "APPL-9", "summary": "부저", "end": "2026-12-15", "late": False}], "current": {"recent": []}},
    ]}
    snapshot = {"items": [{"type": "task", "status": "open", "key": "APPL-3", "summary": "매뉴얼", "end": "2026-12-12"},
                          {"type": "task", "status": "open", "key": "APPL-1", "summary": "지난 일", "end": "2026-12-01"},
                          {"type": "task", "status": "done", "key": "APPL-2", "summary": "끝", "end": "2026-12-13"}]}
    changes = [{"status": "approved", "decided_at": "2026-12-11T09:00:00"}, {"status": "pending"}]
    requests = [{"status": "dismissed", "updated_at": "2026-12-11T10:00:00"}]
    out = portal_sync.brief_extras(report, snapshot, [{"date": "2026-12-11", "tokens": 4315}], changes, requests, today=date(2026, 12, 11))
    assert out["recap"] == "어제 커밋 12건 (AutoReport 3, GreencoreMaster 9)"
    assert [t["key"] for t in out["next3"]] == ["APPL-3"]
    assert out["dirty"] == [{"project": "AutoReport", "count": 20}]
    assert out["places"] == {"회사": "work"} and json.loads((tmp_path / "places.json").read_text(encoding="utf-8")) == {"회사": "work"}
    green = next(p for p in out["projects"] if p["name"] == "GreencoreMaster")
    assert green["open"] == 4 and green["items"][0]["key"] == "APPL-9" and green["last_commit"] == "2026-12-09"
    days = out["metrics"]["days"]
    assert len(days) == 30 and days[-1] == {"date": "2026-12-11", "tokens": 4315, "commits": 1, "decided": 2}


def test_take_phone_items_routes_places_todos_memos(tmp_path, monkeypatch):
    monkeypatch.setattr(portal_sync, "PLACE_LOG", tmp_path / "places.jsonl")
    acts, reqs, posts, refreshed = [], [], [], []

    class Hub:
        @staticmethod
        def record_activity(body):
            acts.append(body)
            return {"ok": True}

        @staticmethod
        def start_refresh():
            refreshed.append(1)
            return True

    class Req:
        @staticmethod
        def add(body):
            reqs.append(body)
            return {"id": "r"}

    monkeypatch.setattr(portal_sync, "_hub", lambda: Hub)
    monkeypatch.setattr(portal_sync, "_sib", lambda name: Req)
    response = {"places": [{"id": "p1", "at": "2026-12-11T00:05:00.000Z", "place": "회사", "event": "enter", "kind": "work", "project": ""}],
                "inbox": [{"id": "t1", "kind": "todo", "text": "성적서 보내기", "at": "2026-12-11T05:00:00Z"},
                          {"id": "m1", "kind": "memo", "text": "배포 끝", "at": "2026-12-11T09:00:00Z"}],
                "requests": {"refresh": True}}
    counts = portal_sync.take_phone_items({"url": "x"}, response, lambda cfg, path, body: posts.append((path, body)) or {})
    assert counts == {"places": 1, "todos": 1, "memos": 1, "voices": 0, "refresh": 1}
    assert acts[0]["type"] == "place" and acts[0]["title"] == "회사 도착" and acts[0]["dedup"] == "place|p1"
    assert reqs[0]["source"] == "telegram" and reqs[0]["mail_key"] == "tg|t1" and reqs[0]["subject"] == "성적서 보내기"
    assert acts[1]["type"] == "memo" and acts[1]["title"] == "배포 끝"
    assert posts == [("/api/pc/taken", {"ids": ["p1", "t1", "m1"]})] and refreshed == [1]
    assert "회사" in (tmp_path / "places.jsonl").read_text(encoding="utf-8")


def test_weekly_digest_lists_places_and_memos():
    digest = weekly_digest.build_digest(date(2026, 12, 11), {}, [
        {"type": "place", "title": "그린코어 도착", "ts": "2026-12-09T10:00:00", "metadata": {"at": "2026-12-09 10:02"}},
        {"type": "memo", "title": "시험 끝", "ts": "2026-12-09T18:30:00"},
        {"type": "mail", "title": "메일"},
    ], {})
    text = weekly_digest.render_markdown(digest)
    assert "## 현장·출장 기록 (폰 위치)" in text and "2026-12-09 10:02 그린코어 도착" in text
    assert "## 퇴근 메모" in text and "시험 끝" in text
    assert digest["activity_counts"] == {"메일 확인": 1}
