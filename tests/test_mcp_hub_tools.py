from __future__ import annotations

import importlib.util
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location("hub_tools", Path(__file__).resolve().parents[1] / "scripts" / "mcp" / "hub_tools.py")
hub_tools = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(hub_tools)

HUB_DATA = {
    "schedule": {"stats": {"overdue": 2, "due_today": 1, "open_tasks": 7}},
    "refresh_status": {"ok": False, "error": "Jira 서버에 연결하지 못했습니다"},
    "calendar_status": {"ok": True, "calendar_kind": "dedicated", "last_sync_at": "2026-12-10T22:42:00"},
    "changes_pending": [{"id": "a1b2c3d4e5f6", "key": "APPL-1", "type": "dates", "end": "2026-12-20", "current_end": "2026-12-15", "status": "pending", "summary": "로그인"}],
    "suggestions_pending": 3,
    "suggestions_date": "2026-12-09",
    "usage": {"today_tokens": 1200, "today_calls": 2, "budget": 400000},
    "portal": {"enabled": True, "last_sync_at": "2026-12-10T22:23:00"},
    "activity_today": 4,
    "weekly": {"week": "2026-W50", "items": 5},
}


class Stub(BaseHTTPRequestHandler):
    posts: list = []

    def log_message(self, *args):
        pass

    def _send(self, body, status=200, ctype="application/json"):
        raw = body.encode("utf-8") if isinstance(body, str) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/hub":
            self._send('<script>window.__PROXY_TOKEN__="tok-123";</script>', ctype="text/html")
        elif self.path == "/api/hub":
            self._send(HUB_DATA)
        elif self.path.startswith("/api/activity"):
            self._send({"date": "2026-12-10", "events": [{"ts": "2026-12-10T09:15:00", "type": "mail_summary", "title": "주간 회의 안내"}]})
        else:
            self._send({}, 404)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        Stub.posts.append((self.path, self.headers.get("X-Proxy-Token"), body))
        if self.path == "/api/changes":
            if body.get("type") == "comment" and not body.get("text"):
                self._send({"ok": False, "error": "댓글 내용이 필요합니다"}, 400)
                return
            self._send({"ok": True, "change": {"id": "ffffffffffff", "key": body["key"], "type": body["type"]}})
        elif self.path == "/api/schedule/refresh":
            self._send({"ok": True, "started": True})
        else:
            self._send({}, 404)


@pytest.fixture
def hub(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    Stub.posts = []
    monkeypatch.setattr(hub_tools, "HUB", f"http://127.0.0.1:{server.server_address[1]}")
    yield Stub
    server.shutdown()


def test_tool_specs_match_handlers():
    names = [spec["name"] for spec in hub_tools.TOOL_SPECS]
    assert sorted(names) == sorted(hub_tools.HANDLERS)
    assert all(spec["inputSchema"]["type"] == "object" for spec in hub_tools.TOOL_SPECS)


def test_hub_status_summarises(hub):
    text = hub_tools.HANDLERS["hub_status"]({})
    assert "지연 2건" in text and "오늘 마감 1건" in text and "진행 중 7건" in text
    assert "변경 1건" in text and "커밋 제안 3건" in text
    assert "실패" in text and "dedicated" in text and "2026-W50" in text


def test_list_approvals(hub):
    text = hub_tools.HANDLERS["list_approvals"]({})
    assert "APPL-1" in text and "2026-12-15 → 2026-12-20" in text and "커밋에서 나온 작업 제안 3건" in text


def test_propose_change_goes_to_queue_with_token(hub):
    text = hub_tools.HANDLERS["propose_jira_change"]({"key": "APPL-1", "type": "complete"})
    assert "승인 큐에 올렸습니다" in text
    path, token, body = hub.posts[-1]
    assert path == "/api/changes" and token == "tok-123"
    assert body == {"key": "APPL-1", "type": "complete", "source": "claude"}
    assert not any(p[0].endswith(("/approve", "/reject")) for p in hub.posts)


def test_propose_change_reports_error(hub):
    text = hub_tools.HANDLERS["propose_jira_change"]({"key": "APPL-1", "type": "comment"})
    assert "올리지 못했습니다" in text and "댓글 내용" in text


def test_activity_and_refresh(hub):
    assert "09:15 [mail_summary] 주간 회의 안내" in hub_tools.HANDLERS["get_activity"]({"date": "2026-12-10"})
    assert "시작" in hub_tools.HANDLERS["refresh_schedule"]({})


def test_weekly_digest_reads_latest(tmp_path, monkeypatch):
    monkeypatch.setattr(hub_tools, "WEEKLY_DIR", tmp_path)
    assert "아직" in hub_tools.HANDLERS["get_weekly_digest"]({})
    (tmp_path / "2026-W49.md").write_text("old", encoding="utf-8")
    (tmp_path / "2026-W50.md").write_text("# 주간보고 W50", encoding="utf-8")
    assert hub_tools.HANDLERS["get_weekly_digest"]({}) == "# 주간보고 W50"
