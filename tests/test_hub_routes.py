from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request

import pytest

from scripts import hub_routes


class FakeProvider:
    def __init__(self, ok=True):
        self.ok = ok
        self.calls = []
        self.last_error = "boom" if not ok else ""

    def update_dates(self, key, start, end):
        self.calls.append(("dates", key, start, end))
        return self.ok

    def complete_issue(self, key, comment=""):
        self.calls.append(("complete", key))
        return self.ok

    def _request(self, method, path, body=None):
        return {"fields": {"customfield_10230": "2026-12-01"}}


@pytest.fixture
def hub_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(hub_routes, "TASKS_JSON", tmp_path / "tasks.json")
    monkeypatch.setattr(hub_routes, "REFRESH_STATUS_JSON", tmp_path / "refresh.json")
    monkeypatch.setattr(hub_routes, "CALENDAR_STATUS_JSON", tmp_path / "calendar.json")
    monkeypatch.setattr(hub_routes, "CHANGES_DIR", tmp_path / "changes")
    monkeypatch.setattr(hub_routes, "CHANGES_QUEUE", tmp_path / "changes" / "queue.json")
    monkeypatch.setattr(hub_routes, "CHANGES_LOG", tmp_path / "changes" / "log.jsonl")
    monkeypatch.setattr(hub_routes, "USAGE_LOG", tmp_path / "usage.jsonl")
    monkeypatch.setattr(hub_routes, "ACTIVITY_DIR", tmp_path / "activity")
    monkeypatch.setattr(hub_routes, "_notify_change", lambda change: None)
    monkeypatch.setattr(hub_routes, "start_refresh", lambda: True)
    (tmp_path / "tasks.json").write_text(json.dumps({
        "items": [{"key": "APPL-7", "summary": "작업", "start": "2026-12-02", "end": "2026-12-12"}],
        "stats": {"overdue": 0},
    }), encoding="utf-8")
    return tmp_path


def make_ctx(provider):
    return hub_routes.HubContext(
        json_response=lambda *a, **k: None,
        csrf_script=lambda: "",
        provider_getter=lambda: provider,
        suggestions_loader=lambda d: (None, {"date": "2026-12-10", "suggestions": [{"status": "pending"}, {"status": "approved"}]}),
        last_error=lambda: provider.last_error,
    )


def test_create_change_validates_and_dedupes(hub_paths):
    with pytest.raises(ValueError):
        hub_routes.create_change({"key": "bad", "type": "dates", "end": "2026-12-20"})
    with pytest.raises(ValueError):
        hub_routes.create_change({"key": "APPL-7", "type": "dates", "end": "12/20"})
    first = hub_routes.create_change({"key": "APPL-7", "type": "dates", "end": "2026-12-20", "source": "extension"})
    assert first["current_end"] == "2026-12-12"
    second = hub_routes.create_change({"key": "appl-7", "type": "dates", "end": "2026-12-22"})
    assert second["id"] == first["id"]
    assert len(hub_routes.load_changes()) == 1
    assert hub_routes.load_changes()[0]["end"] == "2026-12-22"


def test_approve_dates_keeps_current_start(hub_paths):
    provider = FakeProvider()
    change = hub_routes.create_change({"key": "APPL-7", "type": "dates", "end": "2026-12-20"})
    result = hub_routes.decide_change(change["id"], True, make_ctx(provider))
    assert result["status"] == "approved"
    assert provider.calls == [("dates", "APPL-7", "2026-12-02", "2026-12-20")]
    assert "approve" in (hub_paths / "changes" / "log.jsonl").read_text(encoding="utf-8")


def test_approve_complete_and_failure_is_recorded(hub_paths):
    provider = FakeProvider(ok=False)
    change = hub_routes.create_change({"key": "APPL-9", "type": "complete"})
    result = hub_routes.decide_change(change["id"], True, make_ctx(provider))
    assert result["status"] == "failed"
    assert result["error"] == "boom"
    assert provider.calls == [("complete", "APPL-9")]


def test_reject_does_not_touch_jira(hub_paths):
    provider = FakeProvider()
    change = hub_routes.create_change({"key": "APPL-7", "type": "complete"})
    assert hub_routes.decide_change(change["id"], False, make_ctx(provider))["status"] == "rejected"
    assert provider.calls == []


def test_hub_data_summarizes(hub_paths):
    (hub_paths / "usage.jsonl").write_text(json.dumps({
        "date": __import__("datetime").date.today().isoformat(), "prompt_tokens": 100, "completion_tokens": 20,
    }) + "\n", encoding="utf-8")
    data = hub_routes.hub_data(make_ctx(FakeProvider()))
    assert "suggestions_pending" not in data  # 옛 리포트 생성기의 제안은 허브에서 뺐다
    assert data["usage"]["today_tokens"] == 120
    assert len(data["usage"]["days"]) == 7
    assert data["schedule"]["items"][0]["key"] == "APPL-7"


def test_hub_html_is_one_screen_without_inline_styles():
    html = hub_routes.render_hub_html()
    for element_id in ("ganttBox", "todayBox", "approveBox", "statusBox", "btnRefresh"):
        assert f'id="{element_id}"' in html
    assert "style=" not in html.split("</style>", 1)[1]


def _request(port, path, payload=None, headers=None):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data,
                                 method="GET" if payload is None else "POST",
                                 headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            body = resp.read().decode("utf-8")
            return resp.status, body
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8")


def test_proxy_routes_and_csrf(hub_paths, monkeypatch):
    from scripts import jira_proxy as jp

    provider = FakeProvider()
    monkeypatch.setattr(jp, "provider", provider)
    server = jp._ReusableHTTPServer(("127.0.0.1", 0), jp.ProxyHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    try:
        code, html = _request(port, "/hub")
        assert code == 200 and "window.__PROXY_TOKEN__" in html and "킴스 허브" in html
        code, body = _request(port, "/api/hub")
        assert code == 200 and json.loads(body)["schedule"]["items"]

        code, _ = _request(port, "/api/changes", {"key": "APPL-7", "type": "dates", "end": "2026-12-20"})
        assert code == 403
        ext = {"Origin": "chrome-extension://abcdefghijklmnopabcdefghijklmnop"}
        code, body = _request(port, "/api/changes", {"key": "APPL-7", "type": "dates", "end": "2026-12-20"}, ext)
        assert code == 200
        change_id = json.loads(body)["change"]["id"]

        code, _ = _request(port, f"/api/changes/{change_id}/approve", {}, ext)
        assert code == 403
        assert provider.calls == []
        code, body = _request(port, f"/api/changes/{change_id}/approve", {}, {"X-Proxy-Token": jp.PROXY_TOKEN})
        assert code == 200 and json.loads(body)["change"]["status"] == "approved"
        assert provider.calls[0][0] == "dates"

        monkeypatch.setenv("AUTOREPORT_EXTENSION_IDS", "otherid")
        code, _ = _request(port, "/api/calendar/status", {"ok": True}, ext)
        assert code == 403
        monkeypatch.setenv("AUTOREPORT_EXTENSION_IDS", "abcdefghijklmnopabcdefghijklmnop")
        code, _ = _request(port, "/api/calendar/status", {"ok": True, "created": 3}, ext)
        assert code == 200
        assert json.loads((hub_paths / "calendar.json").read_text(encoding="utf-8"))["created"] == 3

        code, _ = _request(port, "/api/activity", {"type": "mail", "title": "t", "summary": "s"})
        assert code == 403
        code, body = _request(port, "/api/activity", {"type": "schedule_completed", "title": "보고서", "summary": "완료", "dedup": "d1"}, ext)
        assert code == 200 and json.loads(body)["duplicate"] is False
        code, body = _request(port, "/api/activity")
        assert code == 200 and json.loads(body)["events"][0]["type"] == "schedule_completed"
    finally:
        server.shutdown()
        server.server_close()


def test_record_activity_dedupes_and_validates(hub_paths):
    first = hub_routes.record_activity({"type": "mail", "title": "견적 요청", "summary": "x" * 900, "dedup": "m1",
                                        "metadata": {"sender": "a@b.c", "mailUrl": "https://gwa/1"}})
    again = hub_routes.record_activity({"type": "mail", "title": "견적 요청", "dedup": "m1"})
    other = hub_routes.record_activity({"type": "pdf_summary", "title": "도면", "dedup": "m1"})
    assert first == {"ok": True, "duplicate": False}
    assert again["duplicate"] is True and other["duplicate"] is False
    events = hub_routes.read_activity(__import__("datetime").date.today().isoformat())
    assert [e["type"] for e in events] == ["mail", "pdf_summary"]
    assert len(events[0]["summary"]) == 500 and events[0]["metadata"]["sender"] == "a@b.c"
    with pytest.raises(ValueError):
        hub_routes.record_activity({"type": "Bad Type!"})
    assert hub_routes.read_activity("../etc") == []
