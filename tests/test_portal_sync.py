from __future__ import annotations

import hashlib
import hmac
from datetime import date
from urllib.parse import parse_qs, urlparse

import pytest

from scripts import hub_routes, portal_sync

CFG = {"url": "https://portal.example.workers.dev", "pc_secret": "pc", "signing_secret": "sig", "interval": 120, "enabled": True}


class FakeProvider:
    def __init__(self, ok=True):
        self.ok = ok
        self.calls = []
        self.last_error = "" if ok else "jira down"

    def update_dates(self, key, start, end):
        self.calls.append(("dates", key, start, end))
        return self.ok

    def complete_issue(self, key, comment=""):
        self.calls.append(("complete", key))
        return self.ok


@pytest.fixture
def paths(tmp_path, monkeypatch):
    monkeypatch.setattr(hub_routes, "TASKS_JSON", tmp_path / "tasks.json")
    monkeypatch.setattr(hub_routes, "REFRESH_STATUS_JSON", tmp_path / "refresh.json")
    monkeypatch.setattr(hub_routes, "CHANGES_DIR", tmp_path / "changes")
    monkeypatch.setattr(hub_routes, "CHANGES_QUEUE", tmp_path / "changes" / "queue.json")
    monkeypatch.setattr(hub_routes, "CHANGES_LOG", tmp_path / "changes" / "log.jsonl")
    monkeypatch.setattr(hub_routes, "USAGE_LOG", tmp_path / "usage.jsonl")
    monkeypatch.setattr(hub_routes, "start_refresh", lambda: True)
    monkeypatch.setattr(hub_routes, "_notify_change", lambda change: None)
    monkeypatch.setattr(portal_sync, "STATUS_JSON", tmp_path / "portal_status.json")
    return tmp_path


def test_signature_matches_worker_scheme():
    url = portal_sync.act_url(CFG, "abcdefabcdef", "approve")
    parsed = urlparse(url)
    q = parse_qs(parsed.query)
    assert parsed.path == "/act/abcdefabcdef/approve"
    expected = hmac.new(b"sig", f"act|abcdefabcdef|approve|{q['exp'][0]}".encode(), hashlib.sha256).hexdigest()
    assert q["sig"][0] == expected
    assert portal_sync.sign("sig", "login", [], 123) == hmac.new(b"sig", b"login|123", hashlib.sha256).hexdigest()


def test_changes_payload_sends_pending_and_recent_decisions_only():
    changes = [
        {"id": "a" * 12, "key": "APPL-1", "type": "dates", "status": "pending", "end": "2026-12-19", "summary": "x"},
        {"id": "b" * 12, "key": "APPL-2", "type": "complete", "status": "approved", "decided_at": "2026-12-09T10:00:00"},
        {"id": "c" * 12, "key": "APPL-3", "type": "complete", "status": "approved", "decided_at": "2026-11-01T10:00:00"},
    ]
    out = portal_sync.changes_payload(changes, today=date(2026, 12, 10))
    assert [c["id"] for c in out] == ["a" * 12, "b" * 12]
    assert set(out[0]) == {"id", "key", "type", "summary", "start", "end", "current_end", "status"}


def test_build_brief_buckets_and_kpis():
    snapshot = {
        "stats": {"overdue": 1, "due_today": 1, "open_tasks": 3},
        "items": [
            {"type": "task", "status": "in_progress", "key": "APPL-1", "summary": "late", "end": "2026-12-08"},
            {"type": "task", "status": "pending", "key": "APPL-2", "summary": "today", "end": "2026-12-10"},
            {"type": "task", "status": "pending", "key": "APPL-3", "summary": "soon", "end": "2026-12-15"},
            {"type": "task", "status": "done", "key": "APPL-4", "summary": "done", "end": "2026-12-09"},
            {"type": "epic", "status": "pending", "key": "APPL-5", "summary": "epic", "end": "2026-12-10"},
        ],
    }
    brief = portal_sync.build_brief(snapshot, {"ok": False, "error": "vpn"}, 2, {"budget": 1000, "today_tokens": 250}, today=date(2026, 12, 10))
    assert [(t["key"], t["bucket"]) for t in brief["today"]] == [("APPL-1", "overdue"), ("APPL-2", "today"), ("APPL-3", "week")]
    assert brief["kpis"] == {"overdue": 1, "due_today": 1, "in_progress": 3, "pending": 2, "llm_pct": 25}
    assert brief["refresh"]["ok"] is False


def test_sync_applies_phone_decisions_and_acks(paths, monkeypatch):
    approved = hub_routes.create_change({"key": "APPL-7", "type": "dates", "end": "2026-12-20", "start": "2026-12-01"})
    rejected = hub_routes.create_change({"key": "APPL-8", "type": "complete"})
    sent = []
    notified = []
    monkeypatch.setattr(portal_sync, "notify_new_changes", lambda cfg, changes, telegram: notified.extend(c["id"] for c in changes))

    def fake_post(cfg, path, payload, timeout=20):
        sent.append((path, payload))
        if path == "/api/pc/sync":
            return {"ok": True, "inserted": [approved["id"]], "telegram": True, "decisions": [
                {"id": approved["id"], "status": "approved", "decided_via": "act"},
                {"id": rejected["id"], "status": "rejected", "decided_via": "telegram"},
                {"id": "f" * 12, "status": "approved", "decided_via": "portal"},
            ]}
        return {"ok": True}

    provider = FakeProvider()
    result = portal_sync.sync_once(lambda: provider, lambda: "", cfg=CFG, post=fake_post)
    assert result["ok"] is True and result["applied"] == 3
    assert notified == [approved["id"]]
    assert provider.calls == [("dates", "APPL-7", "2026-12-01", "2026-12-20")]
    ack = dict(sent)["/api/pc/ack"]["results"]
    by_id = {r["id"]: r for r in ack}
    assert by_id[approved["id"]]["ok"] is True and by_id[approved["id"]]["status"] == "approved"
    assert by_id[rejected["id"]]["status"] == "rejected"
    assert by_id["f" * 12]["ok"] is False
    queue = {c["id"]: c for c in hub_routes.load_changes()}
    assert queue[approved["id"]]["decided_via"] == "phone:act"
    assert queue[rejected["id"]]["status"] == "rejected"
    assert portal_sync.read_status()["telegram"] is True


def test_sync_reports_jira_failure_back(paths, monkeypatch):
    change = hub_routes.create_change({"key": "APPL-9", "type": "complete"})
    sent = {}

    def fake_post(cfg, path, payload, timeout=20):
        sent[path] = payload
        if path == "/api/pc/sync":
            return {"ok": True, "inserted": [], "decisions": [{"id": change["id"], "status": "approved", "decided_via": "portal"}]}
        return {"ok": True}

    portal_sync.sync_once(lambda: FakeProvider(ok=False), lambda: "jira down", cfg=CFG, post=fake_post)
    result = sent["/api/pc/ack"]["results"][0]
    assert result == {"id": change["id"], "ok": False, "status": "failed", "error": "jira down"}


def test_sync_records_connection_error(paths):
    def boom(cfg, path, payload, timeout=20):
        raise OSError("network unreachable")

    result = portal_sync.sync_once(lambda: FakeProvider(), lambda: "", cfg=CFG, post=boom)
    assert result["ok"] is False and "포털 연결 실패" in result["error"]


def test_create_change_triggers_portal_instead_of_ntfy(paths, monkeypatch):
    calls = []
    monkeypatch.setattr(hub_routes, "_portal_enabled", lambda: True)
    monkeypatch.setattr(hub_routes, "_portal_trigger", lambda: calls.append("trigger"))
    monkeypatch.setattr(hub_routes, "_notify_change", lambda change: calls.append("ntfy"))
    hub_routes.create_change({"key": "APPL-10", "type": "complete"})
    assert calls == ["trigger"]


def test_not_configured_is_noop(paths):
    assert portal_sync.sync_once(cfg={**CFG, "enabled": False}) == {"ok": False, "skipped": "not_configured"}


def _entry(record, project="AutoReport", date_value="2026-12-09"):
    return {"nsid": f"{project}-{record['id']}", "project": project, "date": date_value, "record": record}


CREATE = {"id": "jtp-abc", "type": "create_task", "status": "pending", "title": "새 기능 작업", "suggested_text": "새 기능 작업",
          "suggested_description": "PC 에만 있는 설명", "start": "2026-12-14", "end": "2026-12-18", "project_key": "APPL",
          "epic_key": "APPL-100", "dedupe_marker": "m1", "proposal_revision": "rev-9", "auto_apply_eligible": True}
COMMENT = {"id": "s1a2b", "type": "comment", "status": "pending", "task_key": "APPL-12", "title": "진행 댓글",
           "suggested_text": "커밋 3건 반영", "suggested_description": ""}


def test_suggestions_payload_keeps_description_on_pc():
    payload = portal_sync.suggestions_payload([_entry(CREATE), _entry({**CREATE, "id": "jtp-x", "auto_apply_eligible": False}), _entry(COMMENT)])
    assert [p["approvable"] for p in payload] == [True, False, True]
    assert payload[0]["revision"] == "rev-9" and payload[2]["revision"].startswith("fp-")
    assert payload[0]["label"] == "신규 작업" and payload[0]["key"] == "APPL" and payload[2]["key"] == "APPL-12"
    assert all("PC 에만" not in json_dumps(p) for p in payload)
    assert all(len(p["id"]) == 12 and p["id"].startswith("s") for p in payload)


def json_dumps(value):
    import json

    return json.dumps(value, ensure_ascii=False)


def test_apply_suggestion_decision_uses_local_route_with_stored_values():
    calls = []

    def local_post(path, body):
        calls.append((path, body))
        return 200, {"ok": True}

    entries = [_entry(CREATE), _entry(COMMENT)]
    pid = portal_sync.suggestion_pid(entries[0]["nsid"])
    result = portal_sync.apply_suggestion_decision({"id": pid, "status": "approved", "revision": "rev-9"}, entries, local_post)
    assert result["ok"] is True and result["status"] == "approved"
    path, body = calls[0]
    assert path == "/api/suggestions/AutoReport-jtp-abc/approve"
    assert body["proposal_revision"] == "rev-9" and body["description"] == "PC 에만 있는 설명"
    assert (body["project_key"], body["epic_key"], body["dedupe_marker"], body["date"]) == ("APPL", "APPL-100", "m1", "2026-12-09")

    changed = portal_sync.apply_suggestion_decision({"id": pid, "status": "approved", "revision": "rev-8"}, entries, local_post)
    assert changed["status"] == "changed" and len(calls) == 1

    cpid = portal_sync.suggestion_pid(entries[1]["nsid"])
    rejected = portal_sync.apply_suggestion_decision({"id": cpid, "status": "rejected", "revision": ""}, entries, local_post)
    assert rejected["status"] == "rejected" and calls[-1] == ("/api/suggestions/AutoReport-s1a2b/reject", {"date": "2026-12-09"})

    missing = portal_sync.apply_suggestion_decision({"id": "s00000000000", "status": "approved"}, entries, local_post)
    assert missing["ok"] is False and missing["status"] == "missing"


def test_apply_suggestion_reports_server_refusal():
    entries = [_entry(COMMENT)]
    pid = portal_sync.suggestion_pid(entries[0]["nsid"])
    rev = portal_sync.suggestion_revision(COMMENT)
    result = portal_sync.apply_suggestion_decision({"id": pid, "status": "approved", "revision": rev}, entries,
                                                   lambda path, body: (409, {"ok": False, "error": "stored proposal changed"}))
    assert result == {"id": pid, "ok": False, "status": "failed", "error": "stored proposal changed"}


def test_sync_includes_suggestions_and_applies_their_decisions(paths, monkeypatch):
    entries = [_entry(COMMENT)]
    pid = portal_sync.suggestion_pid(entries[0]["nsid"])
    sent = {}
    monkeypatch.setattr(portal_sync, "notify_new_changes", lambda cfg, changes, telegram: sent.setdefault("notified", [c["id"] for c in changes]))

    def fake_post(cfg, path, payload, timeout=20):
        sent[path] = payload
        if path == "/api/pc/sync":
            return {"ok": True, "inserted": [pid], "decisions": [{"id": pid, "kind": "suggestion", "status": "approved",
                                                                 "revision": portal_sync.suggestion_revision(COMMENT)}]}
        return {"ok": True}

    local_calls = []
    result = portal_sync.sync_once(lambda: FakeProvider(), lambda: "", cfg=CFG, post=fake_post,
                                   suggestions=lambda: entries, local_post=lambda p, b: (local_calls.append(p), (200, {"ok": True}))[1])
    sync_payload = sent["/api/pc/sync"]
    assert sync_payload["suggestions_included"] is True
    assert [c["id"] for c in sync_payload["changes"]] == [pid]
    assert sync_payload["brief"]["kpis"]["pending"] == 1
    assert sent["notified"] == [pid]
    assert local_calls == ["/api/suggestions/AutoReport-s1a2b/approve"]
    assert sent["/api/pc/ack"]["results"][0]["ok"] is True and result["applied"] == 1


def test_sync_without_suggestion_provider_does_not_withdraw(paths):
    sent = {}

    def fake_post(cfg, path, payload, timeout=20):
        sent[path] = payload
        return {"ok": True, "inserted": [], "decisions": []}

    portal_sync.sync_once(lambda: FakeProvider(), lambda: "", cfg=CFG, post=fake_post)
    assert sent["/api/pc/sync"]["suggestions_included"] is False
