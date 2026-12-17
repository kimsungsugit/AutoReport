import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from scripts import app_data, kims_app


def test_scan_folders_filters_and_sorts(tmp_path):
    root = tmp_path / "Documents"
    (root / "프로젝트" / "deep").mkdir(parents=True)
    (root / ".hidden").mkdir()
    (root / "node_modules").mkdir()
    files = {
        root / "보고서.docx": 100, root / "프로젝트" / "예산.xlsx": 200, root / "프로젝트" / "deep" / "메모.md": 300,
        root / "사진.jpg": 400, root / "~$보고서.docx": 500, root / ".hidden" / "x.pdf": 600, root / "node_modules" / "y.pdf": 700,
        root / "옛날.pdf": -900 * 86400,
    }
    now = time.time()
    for path, age in files.items():
        path.write_text("x", encoding="utf-8")
        os.utime(path, (now - abs(age) if age < 0 else now - age, now - abs(age) if age < 0 else now - age))
    items = app_data.scan_folders([root], now=now)
    names = [i["title"] for i in items]
    assert names == ["보고서.docx", "예산.xlsx", "메모.md"]
    assert items[1]["folder"] == "문서 / 프로젝트" and items[1]["ext"] == "xlsx" and items[1]["source"] == "folder"
    assert all(len(i["id"]) == 12 for i in items)


def test_my_dirs_env(tmp_path, monkeypatch):
    (tmp_path / "a").mkdir()
    monkeypatch.setenv("MY_FILES_DIRS", f"{tmp_path / 'a'};{tmp_path / 'missing'}")
    assert app_data.my_dirs() == [tmp_path / "a"]


def test_open_path_only_known_ids(monkeypatch, tmp_path):
    f = tmp_path / "x.docx"
    f.write_text("x", encoding="utf-8")
    monkeypatch.setattr(app_data, "folder_files", lambda force=False: [{"id": "abc123abc123", "path": str(f)}])
    monkeypatch.setattr(app_data, "registry_files", lambda: [])
    opened = []
    monkeypatch.setattr(app_data.os, "startfile", lambda p: opened.append(p), raising=False)
    assert app_data.open_path("abc123abc123")["ok"] and opened == [str(f)]
    assert not app_data.open_path("C:/Windows/system32/cmd.exe")["ok"]
    assert not app_data.open_path("r-nope")["ok"]


def test_mails_keep_preview_300(monkeypatch):
    class FakeLog:
        @staticmethod
        def load():
            return {"mails": {"in:1": {"subject": "회의", "from_name": "홍길동", "date": "2026-12-14T09:00:00", "seen": False, "preview": "가" * 400},
                              "in:2": {"subject": "옛 메일", "from_email": "a@b.c", "date": "2026-12-01T09:00:00", "seen": True, "attach": True}}}
    monkeypatch.setattr(app_data, "_sib", lambda name: FakeLog if name == "mail_log" else None)
    rows = app_data.mails()
    assert [r["subject"] for r in rows] == ["회의", "옛 메일"]
    assert len(rows[0]["preview"]) == 300 and rows[0]["seen"] is False and rows[1]["from"] == "a@b.c" and rows[1]["attach"] is True


def test_cloud_payload_drops_paths_and_live_parts(monkeypatch):
    fake = {"app": "kims-hub", "tasks": [], "events": [], "mails": [], "approvals": [{"id": "1"}], "visit_error": "",
            "files": [{"id": "x", "title": "a.docx", "path": "C:/Users/me/a.docx"}], "generated_at": "t", "dashboard": {}}
    monkeypatch.setattr(app_data, "snapshot", lambda include_visits=True: json.loads(json.dumps(fake)))
    cloud = app_data.cloud_payload()
    assert "approvals" not in cloud and "visit_error" not in cloud and "path" not in cloud["files"][0]
    assert app_data.payload_hash(cloud) == app_data.payload_hash({**cloud, "generated_at": "other"})


def test_leave_events(monkeypatch):
    class Leave:
        @staticmethod
        def summary():
            return {"items": [{"doc_id": "1", "kind": "annual", "date": "2026-12-22", "end": "2026-12-23", "status": "approved", "label": "연차"},
                              {"doc_id": "2", "kind": "trip", "date": "2026-12-24", "status": "pending", "label": "출장"},
                              {"doc_id": "3", "kind": "annual", "date": "2026-12-26", "status": "rejected", "label": "연차"}]}
    monkeypatch.setattr(app_data, "_sib", lambda name: Leave)
    ev = app_data.leave_events()
    assert [(e["kind"], e["start"], e["end"]) for e in ev] == [("leave", "2026-12-22", "2026-12-23"), ("trip", "2026-12-24", "2026-12-24")]


def test_app_html_modes():
    pc = kims_app.render_app_html("pc")
    cloud = kims_app.render_app_html("cloud")
    assert "<title>킴스 허브</title>" in pc and 'data-mode="pc"' in pc and "/hub/icon.svg" in pc
    assert 'data-mode="cloud"' in cloud and 'href="/icon.svg"' in cloud and "/hub/icon.svg" not in cloud
    for view in ("home", "calendar", "gantt", "mail", "files", "chat"):
        assert f'data-view="{view}"' in pc and f'href="#{view}"' in pc
    body = pc.split("<body", 1)[1].split("<script>", 1)[0]
    assert " style=" not in body


def test_visit_events_waits_once_then_refreshes_in_background(monkeypatch):
    calls = []

    class Chat:
        @staticmethod
        def visit_api(action):
            calls.append(action)
            if len(calls) > 1:
                time.sleep(0.15)
            return {"ok": True, "items": [{"id": f"v{len(calls)}", "name": f"회의{len(calls)}", "kind": "meeting", "start": "2026-12-20T06:00:00Z"}]}
    monkeypatch.setattr(app_data, "_sib", lambda name: Chat)
    monkeypatch.setattr(app_data, "_visit_cache", {"at": 0.0, "items": [], "error": "", "busy": False})
    items, err = app_data.visit_events(wait=True)
    assert [i["title"] for i in items] == ["회의1"] and err == "" and len(calls) == 1
    assert app_data.visit_events()[0][0]["title"] == "회의1" and len(calls) == 1
    app_data._visit_cache["at"] = 1.0
    assert app_data.visit_events()[0][0]["title"] == "회의1"
    for _ in range(50):
        if app_data._visit_cache["items"][0]["title"] == "회의2":
            break
        time.sleep(0.02)
    assert app_data._visit_cache["items"][0]["title"] == "회의2" and not app_data._visit_cache["busy"]


@pytest.mark.skipif(not shutil.which("node"), reason="node 없음")
def test_mail_summary_rules_in_app():
    html = kims_app.render_app_html("pc")
    assert "data-mail-sum" in html and "kh-sum-opt" in kims_app.render_app_html("cloud")
    block = html[html.index("/* ---------- 메일 요약"):html.index("  function msumItem(")]
    mails = [
        {"id": "m1", "from": "이류환", "email": "a@x", "subject": "견적서 검토 요청", "preview": "12/17까지 회신 부탁드립니다", "date": "2026-12-15 08:10:00", "seen": False, "attach": False, "box": "INBOX"},
        {"id": "m2", "from": "권하은", "email": "b@x", "subject": "RE: 견적서 검토 요청", "preview": "확인했습니다", "date": "2026-12-15 08:30:00", "seen": True, "attach": True, "box": "INBOX"},
        {"id": "m3", "from": "현보 MES", "email": "no-reply@hyunbo.com", "subject": "근태 알림(20261215)", "preview": "", "date": "2026-12-15 09:10:01", "seen": True, "attach": False, "box": "INBOX"},
        {"id": "m4", "from": "이찬현", "email": "c@keyence", "subject": "(광고) 측정기 소개", "preview": "", "date": "2026-12-15 09:11:54", "seen": True, "attach": False, "box": "INBOX"},
        {"id": "m5", "from": "조승민", "email": "d@x", "subject": "회의 일정 안내", "preview": "", "date": "2026-12-14 17:00:00", "seen": True, "attach": False, "box": "INBOX"},
        {"id": "m6", "from": "김성수", "email": "me@x", "subject": "보고드립니다", "preview": "", "date": "2026-12-15 08:00:00", "seen": True, "attach": False, "box": "SENT"},
        {"id": "m7", "from": "조재윤", "email": "e@x", "subject": "［ 공 지 ］ AI 콘테스트 개최", "preview": "12/19까지 응모 바랍니다", "date": "2026-12-15 07:00:00", "seen": True, "attach": False, "box": "INBOX"},
        {"id": "m8", "from": "인사총무팀", "email": "hr@x", "subject": "[연차현황] 연차 사용현황 안내_발신전용", "preview": "확인 바랍니다", "date": "2026-12-15 06:00:00", "seen": True, "attach": False, "box": "INBOX"},
    ]
    harness = ("var S = {mail: {seg: 'all', q: ''}}; var MAILS = " + json.dumps(mails, ensure_ascii=False) + ";\n"
               "function D() { return {mails: MAILS}; } function pad(n) { return (n < 10 ? '0' : '') + n; }\n"
               "function iso(d) { return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()); }\n"
               "function today() { return new Date(2026, 11, 15); } function addDays(d, n) { return new Date(d.getFullYear(), d.getMonth(), d.getDate() + n); }\n"
               "function md(d) { return (d.getMonth() + 1) + '/' + d.getDate(); } function mailItems() { return MAILS; }\n"
               + block +
               "var sc = msumScopes(), g = msumDigest(sc[0].list);\n"
               "console.log(JSON.stringify({counts: sc.map(function (s) { return [s.key, s.list.length]; }), auto: g.auto.map(function (m) { return m.id; }),"
               " first: g.first.map(function (x) { return [x.m.id, x.tags.map(function (t) { return t[0]; }), x.due]; }),"
               " rest: g.rest.map(function (x) { return x.m.id; }), notice: g.notice.map(function (x) { return [x.m.id, x.due]; }), threads: g.threads.map(function (t) { return [t.title, t.mails.length]; }), unread: g.unread}));\n")
    out = json.loads(subprocess.run(["node", "-e", harness], capture_output=True, text=True, timeout=30, check=True).stdout)
    assert out["counts"] == [["today", 6], ["unread", 1], ["yesterday", 1], ["week", 7], ["attach", 1], ["view", 8]]
    assert out["auto"] == ["m3", "m4", "m8"] and out["rest"] == ["m2"] and out["unread"] == 1 and out["notice"] == [["m7", "12/19까지"]]
    assert out["first"] == [["m1", ["요청", "회신", "검토"], "12/17까지"]]
    assert out["threads"] == [["견적서 검토 요청", 2]]
