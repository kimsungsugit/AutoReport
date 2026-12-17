import json
from datetime import date

import pytest

from scripts import hub_chat, hub_routes, report_view


@pytest.fixture()
def chat_env(tmp_path, monkeypatch):
    monkeypatch.setattr(hub_chat, "CHAT_DIR", tmp_path / "chat")
    monkeypatch.setattr(hub_chat, "HISTORY_LOG", tmp_path / "chat" / "history.jsonl")
    monkeypatch.setattr(hub_chat, "PENDING_JSON", tmp_path / "chat" / "pending.json")
    monkeypatch.setattr(hub_routes, "COMMANDS_DIR", tmp_path / "cmd")
    monkeypatch.setattr(hub_routes, "COMMANDS_QUEUE", tmp_path / "cmd" / "queue.json")
    tasks = tmp_path / "tasks.json"
    today = date.today().isoformat()
    tasks.write_text(json.dumps({"generated_at": today, "items": [
        {"key": "APPL-1", "type": "task", "status": "in_progress", "status_name": "진행 중", "summary": "지난 작업", "end": "2026-01-02", "project": "A"},
        {"key": "APPL-2", "type": "task", "status": "todo", "status_name": "할 일", "summary": "먼 작업", "end": "2099-01-01", "project": "A"},
        {"key": "APPL-3", "type": "task", "status": "done", "summary": "끝난 작업", "end": "2026-01-01"},
    ]}), encoding="utf-8")
    monkeypatch.setattr(hub_routes, "TASKS_JSON", tasks)
    monkeypatch.setattr(hub_chat._mod("task_progress"), "cached", lambda force=False: {"tasks": {}})
    cfg = tmp_path / "startup_projects.json"
    cfg.write_text(json.dumps({"projects": [{"name": "AutoReport", "path": "x"}]}), encoding="utf-8")
    monkeypatch.setattr(report_view, "PROJECTS_JSON", cfg)
    monkeypatch.setattr(hub_chat, "gemini_config", lambda: None)
    return tmp_path


def test_rules_answer_without_gemini(chat_env):
    out = hub_chat.respond("지연된 작업")
    assert out["via"] == "rule" and "APPL-1" in out["text"] and "APPL-2" not in out["text"]
    out = hub_chat.respond("도움말")
    assert "근태" in out["text"]
    out = hub_chat.respond("아무 말이나 해 봐")
    assert "Gemini 키가 없어" in out["text"]
    assert [h["role"] for h in hub_chat.history()] == ["user", "assistant"] * 3


def test_attendance_card_then_confirm_queues_command(chat_env):
    out = hub_chat.respond("2099-01-05 오후 반차 사유 병원 채워만 줘")
    assert out["cards"] and out["cards"][0]["button"] == "근태신청서 채우기"
    card_id = out["cards"][0]["id"]
    result = hub_chat.confirm(card_id, ctx=None)
    assert result["ok"] and hub_routes.load_commands()[0]["intent"]["kind"] == "half_pm"
    assert hub_chat.confirm(card_id, ctx=None)["ok"] is False  # 한 번만 실행


def test_project_card_and_cancel(chat_env):
    res = hub_chat.card_project_report("autoreport", False)
    assert res["card"]["title"] == "AutoReport 건너뛰기"
    assert hub_chat.cancel(res["card"]["id"]) == {"ok": True}
    res = hub_chat.card_project_report("AutoReport", False)
    assert hub_chat.confirm(res["card"]["id"], ctx=None)["ok"]
    assert json.loads(report_view.PROJECTS_JSON.read_text(encoding="utf-8"))["projects"][0]["report"] is False
    assert "error" in hub_chat.card_project_report("없는것", True)


def test_gemini_function_call_round_trip(chat_env):
    calls = []

    def fake_post(cfg, body):
        calls.append(body)
        if len(calls) == 1:
            assert any(d["name"] == "fill_attendance" for d in body["tools"][0]["functionDeclarations"])
            return {"candidates": [{"content": {"role": "model", "parts": [
                {"functionCall": {"name": "get_tasks", "args": {"scope": "overdue"}}},
                {"functionCall": {"name": "fill_attendance", "args": {"kind": "trip", "start": "2099-01-05", "end": "2099-01-06", "place": "부산", "reason": "점검"}}},
            ]}}], "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5}}
        responses = body["contents"][-1]["parts"]
        assert responses[0]["functionResponse"]["response"]["count"] == 1
        assert responses[1]["functionResponse"]["response"]["status"] == "사용자 확인을 기다림"
        return {"candidates": [{"content": {"parts": [{"text": "생각", "thought": True}, {"text": "지연 1건. 아래 단추를 누르면 출장을 채웁니다."}]}}]}

    out = hub_chat.gemini_reply("밀린 거 보여주고 다음 달 부산 출장 올려줘", [{"role": "assistant", "text": "안녕"}],
                                post=fake_post, cfg={"model": "gemini-3.5-flash-lite", "api_key": "k"})
    assert out["via"] == "gemini" and out["text"].startswith("지연 1건") and out["tools"] == ["get_tasks", "fill_attendance"]
    card = out["cards"][0]
    assert "부산" in card["title"] and "점검" in card["title"]
    assert calls[0]["contents"][0]["role"] == "model" and calls[0]["generationConfig"]["temperature"] == 1.0


def test_chat_routes_need_token(chat_env):
    sent = {}

    class Ctx:
        def json_response(self, handler, data, code=200):
            sent["r"] = (code, data)

    assert hub_routes.handle_post(None, "/api/chat", {"message": "도움말"}, Ctx(), token_ok=False)
    assert sent["r"][0] == 403
    assert hub_routes.handle_post(None, "/api/chat", {"message": "도움말"}, Ctx(), token_ok=True)
    assert sent["r"][0] == 200 and sent["r"][1]["ok"] and "근태" in sent["r"][1]["text"]
    html = hub_routes.render_hub_html()
    assert 'id="chatPanel"' in html and 'id="btnChat"' in html and "cmdCard" not in html


def test_groupware_requests_go_to_extension_queue(chat_env, monkeypatch):
    monkeypatch.setattr(hub_routes, "GW_DIR", chat_env / "gw")
    out = hub_chat.respond("안 읽은 메일 요약해줘")
    assert out["via"] == "rule" and len(out["pending"]) == 1
    cmd = hub_routes.load_commands()[0]
    assert cmd["intent"] == {"action": "gw_chat", "message": "안 읽은 메일 요약해줘"} and cmd["id"] == out["pending"][0]
    assert [c["id"] for c in hub_routes.due_commands()] == [cmd["id"]]
    done = hub_routes.finish_command(cmd["id"], "filled", "요약", None, {"text": "안 읽은 메일 3통", "tools": ["summarize_current_view"], "view": "inbox"})
    assert done["result"]["text"] == "안 읽은 메일 3통"
    sent = {}

    class Ctx:
        def json_response(self, handler, data, code=200):
            sent["r"] = (code, data)

    from urllib.parse import urlparse
    assert hub_routes.handle_get(None, urlparse(f"/api/commands/{cmd['id']}"), Ctx())
    assert sent["r"][1]["command"]["status"] == "filled"
    assert hub_routes.handle_post(None, "/api/gw/docs", {"source": "eap126A04", "docs": [
        {"docId": "1", "title": "[결재수신참조] 시험 문서", "sts": "20", "rep": "2026-12-10", "mine": False},
        {"docId": "2", "title": "[연차]R&D본부_김성수_261222", "sts": "90", "mine": True}]}, Ctx(), token_ok=False)
    assert sent["r"][1] == {"ok": True, "count": 2}
    text = hub_chat.respond("결재 문서 목록")["text"]
    assert "그룹웨어 홈 결재함 2건" in text and "시험 문서 (진행)" in text and "내 문서" in text
    assert hub_chat.tool_gw_docs(only_open=True)["lists"][0]["count"] == 1


def test_gantt_drag_proposes_dates_change(chat_env, monkeypatch, tmp_path):
    monkeypatch.setattr(hub_routes, "CHANGES_DIR", tmp_path / "changes")
    monkeypatch.setattr(hub_routes, "CHANGES_QUEUE", tmp_path / "changes" / "queue.json")
    monkeypatch.setattr(hub_routes, "_portal_enabled", lambda: False)
    monkeypatch.setattr(hub_routes, "_notify_change", lambda change: None)
    html = hub_routes.render_hub_html()
    assert 'id="ganttCard"' in html and "source: 'gantt'" in html and "ganttHold" in html
    change = hub_routes.create_change({"key": "APPL-2", "type": "dates", "start": "2099-01-03", "end": "2099-01-05", "source": "gantt"})
    assert change["status"] == "pending" and change["source"] == "gantt" and change["current_end"] == "2099-01-01"


def test_meeting_rule_installs_first_then_runs(monkeypatch):
    started = []
    state = {"setup": {}, "waiting": ["주간.m4a"], "running": False, "job_running": False, "inbox": "D:/x/inbox", "notes": []}
    monkeypatch.setattr(hub_routes, "meeting_status", lambda: dict(state))
    monkeypatch.setattr(hub_routes, "start_meeting_job", lambda cmd: started.append(cmd) or {"ok": True, "started": True})
    first = hub_chat.rule_reply("회의 녹음 정리해줘")
    assert started == ["setup"] and "설치" in first["text"]
    state["setup"] = {"ok": True}
    second = hub_chat.rule_reply("회의록 만들어줘 회의 녹음")
    assert started == ["setup", "run"] and "녹음 1개" in second["text"]
    state.update(waiting=[], notes=[{"name": "2026-12-11-주간", "filled": False, "actions": 0}])
    third = hub_chat.rule_reply("회의 녹음 어떻게 됐어")
    assert "받은 녹음이 없습니다" in third["text"] and "요약 대기" in third["text"]


def test_phone_reply_reads_only(monkeypatch):
    monkeypatch.setattr(hub_chat, "_project_in", lambda text: "GreencoreMaster" if "greencore" in text.lower() else "")
    monkeypatch.setattr(hub_chat, "tool_report", lambda period, project: {
        "period": "이번 주", "start": "2026-12-07", "end": "2026-12-11", "skipped": [],
        "projects": [{"project": project, "commits": 7, "previous_commits": 3, "last_commit": "2026-12-09T10:00:00", "areas": ["fw"],
                      "recent": ["BLF 수정", "매뉴얼"], "jira_open": 4, "jira_late": 1, "uncommitted": 0}]})
    out = hub_chat.phone_reply("GreencoreMaster 이번 주 어때?")
    assert "커밋 7건 (지난 기간보다 +4)" in out["text"] and "지연 1건" in out["text"] and "BLF 수정" in out["text"]
    called = []
    monkeypatch.setattr(hub_chat, "act_groupware", lambda raw: called.append(raw) or {"command_id": "x"})
    monkeypatch.setattr(hub_chat, "card_attendance", lambda text: called.append(text) or {"card": {"title": "t"}})
    monkeypatch.setattr(hub_chat, "act_meetings", lambda: called.append("m") or {})
    for text in ("안 읽은 메일 요약해줘", "회의 녹음 정리해줘", "APPL-1 마감 12/20으로 바꿔줘"):
        assert "PC 킴스 허브" in hub_chat.phone_reply(text)["text"]
    assert called == []
    monkeypatch.setattr(hub_chat, "submit_request_reply", lambda intent, via="hub": called.append((intent["kind"], via)) or "승인 요청")
    assert hub_chat.phone_reply("내일 반차 신청")["text"] == "승인 요청" and called[-1][1] == "phone"
    monkeypatch.setattr(hub_chat, "rule_reply", lambda text: None)
    monkeypatch.setattr(hub_chat, "gemini_config", lambda: None)
    assert "알아듣지 못했습니다" in hub_chat.phone_reply("날씨 어때")["text"]


def test_canonical_visit_phrases():
    today = date(2026, 12, 13)
    cv = hub_chat.canonical_visit
    assert cv("내일 오후 2시 그린코어 방문", today) == "일정: 12/14 14:00 그린코어"
    assert cv("12/15 2시 반 화성 그린코어 출장", today) == "일정: 12/15 14:30 화성 그린코어"
    assert cv("12/15 14:00 그린코어, 경기 화성시 동탄대로 123 방문", today) == "일정: 12/15 14:00 그린코어, 경기 화성시 동탄대로 123"
    assert cv("12월 20일 오전 10시 본사 미팅", today) == "일정: 12/20 10:00 본사"
    assert cv("모레 9시에 서울역에서 약속 잡아줘", today) == "약속: 12/15 09:00 서울역"
    assert cv("약속: 12/20 19:00 친구, 강남역", today) == "약속: 12/20 19:00 친구, 강남역"
    assert cv("미팅: 12/20 10:00 거래처", today) == "일정: 12/20 10:00 거래처"
    assert cv("내일 오후 2시 주간 회의", today) == "회의: 12/14 14:00 주간 회의"
    assert cv("내일 3시 회의 일정 등록", today) == "회의: 12/14 15:00 회의"
    assert cv("12/15 2시 설계 리뷰 회의 90분", today) == "회의: 12/15 14:00 설계 리뷰 회의 (90분)"
    assert cv("회의: 12/15 14:00 설계 리뷰 (90분)", today) == "회의: 12/15 14:00 설계 리뷰 (90분)"
    assert cv("일정: 12/15 14:00 그린코어", today) == "일정: 12/15 14:00 그린코어"
    for text in ("12/15 부산 출장", "12/15~17 부산 출장", "내일 2시 그린코어 방문?", "오늘 할 일"):
        assert cv(text, today) is None, text


def _fake_visit_api(calls):
    item = {"id": "abcdef123456", "code": "abcd", "when": "12/14 14:00", "name": "그린코어", "label": "경기 화성시 동탄대로 123",
            "lat": 37.2, "lon": 127.07, "confirmed": False, "rev": 1, "map": "https://map.kakao.com/link/map/x,37.2,127.07", "kakao": "",
            "candidates": [{"index": 0, "label": "경기 화성시 동탄대로 123", "map": "https://map.kakao.com/link/map/a"},
                           {"index": 1, "label": "경기 화성시 동탄대로 200", "map": "https://map.kakao.com/link/map/b"}]}

    def api(action, **payload):
        calls.append((action, payload))
        if action in ("add", "address"):
            return {"ok": True, "item": item}
        if action == "pick":
            return {"ok": True, "item": {**item, "confirmed": True, "candidates": [], "label": item["candidates"][payload["index"]]["label"], "kakao": "ok"}}
        if action == "list":
            return {"ok": True, "items": [item]}
        if action == "cancel":
            return {"ok": True}
        if action == "kakao":
            return {"ok": True, "status": {"key": True, "linked": False}, "link": "https://p/kakao/start?exp=1&sig=2", "guide": "준비"}
        return {"ok": False}
    return api


def test_visit_rules_show_candidates_and_confirm(chat_env, monkeypatch):
    calls = []
    monkeypatch.setattr(hub_chat, "visit_api", _fake_visit_api(calls))
    out = hub_chat.respond("내일 오후 2시 그린코어 방문")
    assert calls[0][0] == "add" and calls[0][1]["text"].endswith("14:00 그린코어")
    assert len(out["cards"]) == 2 and out["cards"][1]["title"] == "2번: 경기 화성시 동탄대로 200" and "map.kakao.com" in out["text"]
    res = hub_chat.confirm(out["cards"][1]["id"], ctx=None)
    assert res["ok"] and calls[-1] == ("pick", {"id": "abcdef123456", "rev": 1, "index": 1}) and "카카오톡 캘린더에도" in res["message"]
    out = hub_chat.respond("주소 abcd: 경기 화성시 동탄대로 200")
    assert calls[-1] == ("address", {"code": "abcd", "query": "경기 화성시 동탄대로 200"}) and out["cards"]
    assert "주소 확인 필요" in hub_chat.respond("방문 일정")["text"]
    assert "취소했습니다" in hub_chat.respond("일정 취소 abcd")["text"] and calls[-1] == ("cancel", {"code": "abcd"})
    assert "kakao/start" in hub_chat.respond("카카오 캘린더 연결")["text"]
    assert "12/15~17" not in str(calls) and hub_chat.respond("12/15 부산 출장 채워만 줘")["cards"][0]["button"] == "근태신청서 채우기"


def test_visit_gemini_tool_returns_candidate_cards(chat_env, monkeypatch):
    calls = []
    monkeypatch.setattr(hub_chat, "visit_api", _fake_visit_api(calls))
    res = hub_chat.run_tool("add_visit", {"date": "2026-12-16", "time": "15:00", "place": "그린코어", "address": "화성"})
    assert calls[0] == ("add", {"text": "일정: 12/16 15:00 그린코어, 화성"}) and len(res["cards"]) == 2
    assert hub_chat.run_tool("cancel_visit", {"code": "abcd"})["card"]["button"] == "취소하기"


def test_phone_cannot_create_visits(monkeypatch):
    calls = []
    monkeypatch.setattr(hub_chat, "visit_api", _fake_visit_api(calls))
    out = hub_chat.phone_reply("내일 오후 2시 그린코어 방문")
    assert "텔레그램" in out["text"] and calls == []
    out = hub_chat.phone_reply("방문 일정?")
    assert "그린코어" in out["text"] and [c[0] for c in calls] == ["list"]


def test_visit_api_without_portal(monkeypatch):
    monkeypatch.setattr(hub_chat._mod("portal_sync"), "portal_config", lambda: {"enabled": False})
    assert hub_chat.visit_api("list")["ok"] is False
    assert "폰 포털" in hub_chat.respond.__globals__["_fmt_visits"](hub_chat.tool_visits())


def test_meeting_registration_text_and_tool(chat_env, monkeypatch):
    calls = []
    meeting = {"id": "fedcba654321", "code": "fedc", "when": "12/14 14:00", "until": "15:30", "name": "주간 회의", "label": "",
               "lat": None, "lon": None, "confirmed": True, "rev": 1, "map": "", "kakao": "", "kind": "meeting", "candidates": []}

    def api(action, **payload):
        calls.append((action, payload))
        if action == "add":
            return {"ok": True, "item": meeting}
        if action == "list":
            return {"ok": True, "items": [meeting]}
        return {"ok": True}
    monkeypatch.setattr(hub_chat, "visit_api", api)
    out = hub_chat.respond("내일 오후 2시 주간 회의 90분")
    assert calls[0] == ("add", {"text": calls[0][1]["text"]}) and calls[0][1]["text"].startswith("회의: ") and calls[0][1]["text"].endswith("주간 회의 (90분)")
    assert "회의 녹음" in out["text"] and "14:00~15:30" in out["text"] and out["cards"] == []
    assert "[회의] 주간 회의" in hub_chat.respond("방문 일정")["text"]
    res = hub_chat.run_tool("add_visit", {"date": "2026-12-16", "time": "10:00", "place": "설계 리뷰", "kind": "meeting", "minutes": 90})
    assert calls[-1] == ("add", {"text": "회의: 12/16 10:00 설계 리뷰 (90분)"}) and res["cards"] == []
    assert "회의 녹음" in hub_chat.HELP


DEV = {"projects": [{"name": "EOL 튜닝 간이 프로그램 제작", "repo": "SUBEOL", "now": "SW 설계문서", "epic": "APPL-1061",
                     "steps": ["요구사항 분석서: 완료", "프로그램 계획서: 승인 대기"], "jira": [],
                     "plan_pending": {"status": "승인 대기", "title": "EOL 튜닝 간이 프로그램 제작 프로그램 계획서 (2판)", "epic": "APPL-1061",
                                      "tasks": [{"작업": "컨셉 협의", "기간": "2026-12-17~2026-12-17", "완료로 등록": True,
                                                 "부작업": [{"이름": "공정 흐름·화면 구성 협의", "기간": "2026-12-17~2026-12-17", "완료로 등록": True}]},
                                                {"작업": "SW설계서 작성", "기간": "2026-12-17~2026-12-18", "완료로 등록": False,
                                                 "부작업": [{"이름": "현행 소스 구조 분석", "기간": "2026-12-17~2026-12-17", "완료로 등록": False}]}],
                                      "note": "승인하면 이대로 Jira 에 만든다"}}]}


def test_jira_plan_questions_answer_from_dev_projects(chat_env, monkeypatch):
    monkeypatch.setattr(hub_chat, "tool_dev", lambda name="": DEV)
    for text in ("지라에 올라갈 서브eol 작업이랑 서브작업이뭐니", "EOL 부작업 뭐야", "지라에 어떻게 만들어질지 보여줘", "개발 현황"):
        out = hub_chat.respond(text)
        assert out["via"] == "rule" and "큰틀 APPL-1061 아래 작업 2개, 부작업 2개" in out["text"], text
        assert "1. 컨셉 협의 (12-17~12-17) · 완료로 등록" in out["text"] and "   - 현행 소스 구조 분석" in out["text"]
    phone = hub_chat.phone_reply("지라에 등록될 작업이랑 서브작업 알려줘")
    assert "SW설계서 작성" in phone["text"] and phone["via"] == "phone"
    assert hub_chat.respond("지연된 작업")["text"].startswith("지연")


def test_phone_falls_back_to_gemini_with_read_only_tools(monkeypatch):
    monkeypatch.setattr(hub_chat, "rule_reply", lambda text: None)
    monkeypatch.setattr(hub_chat, "gemini_config", lambda: {"model": "m", "api_key": "k"})
    monkeypatch.setattr(hub_chat, "_log", lambda entry: None)
    desc, params, _ = hub_chat.TOOLS["get_dev"]
    monkeypatch.setitem(hub_chat.TOOLS, "get_dev", (desc, params, lambda name="": DEV))
    seen = {"n": 0, "decls": [], "responses": []}

    def post(cfg, body):
        seen["n"] += 1
        seen["decls"] = [d["name"] for d in body["tools"][0]["functionDeclarations"]]
        part = body["contents"][-1]["parts"][0]
        if "functionResponse" in part:
            seen["responses"].append(part["functionResponse"])
        if seen["n"] == 1:
            return {"candidates": [{"content": {"parts": [{"functionCall": {"name": "groupware", "args": {"request": "메일 보내"}}}]}}]}
        if seen["n"] == 2:
            return {"candidates": [{"content": {"parts": [{"functionCall": {"name": "get_dev", "args": {}}}]}}]}
        return {"candidates": [{"content": {"parts": [{"text": "EOL은 작업 2개가 올라갑니다."}]}}]}
    monkeypatch.setattr(hub_chat, "_post_gemini", post)
    out = hub_chat.phone_reply("그 개발 건 어떻게 돼 가")
    assert out == {"text": "EOL은 작업 2개가 올라갑니다.", "via": "phone-gemini"}
    assert "groupware" not in seen["decls"] and "search_all" not in seen["decls"] and "get_dev" in seen["decls"]
    assert seen["responses"][0]["response"] == {"error": "폰에서는 쓸 수 없는 도구"}
    assert seen["responses"][1]["response"]["projects"][0]["epic"] == "APPL-1061"
