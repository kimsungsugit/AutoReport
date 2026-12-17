from __future__ import annotations

import json
from datetime import date

from scripts import doc_drafts, doc_registry, hub_chat, hub_command, hub_routes, leave_ledger, task_progress

TODAY = date(2026, 12, 10)


def test_parse_leave_commands_use_company_times():
    r = hub_command.parse_command("다음 주 화요일 오후 반차, 사유 병원", TODAY)
    assert (r["action"], r["kind"], r["start"], r["start_time"], r["end_time"], r["reason"]) == ("leave", "half_pm", "2026-12-15", "13:30", "17:40", "병원")
    assert r["form_label"] == "반차(오후)" and r["title_tag"] == "반차"
    t = hub_command.parse_command("12/15~17 부산 출장, 고객사 점검", TODAY)
    assert (t["action"], t["start"], t["end"], t["place"], t["reason"], t["form_label"]) == ("trip", "2026-12-15", "2026-12-17", "부산", "고객사 점검", "출장(외근)")
    q = hub_command.parse_command("내일 반반차", TODAY)
    assert (q["kind"], q["start_time"], q["end_time"]) == ("quarter_am", "08:30", "10:30")
    assert hub_command.parse_command("1/2 연차", TODAY)["warnings"] == ["주말이 들어 있습니다"]
    assert hub_command.parse_command("연차 몇 개 남았어", TODAY)["action"] == "query_leave"
    assert hub_command.parse_command("회의 잡아줘", TODAY)["action"] == "unknown"


def test_leave_ledger_summary(tmp_path, monkeypatch):
    monkeypatch.setattr(leave_ledger, "LEAVE_DIR", tmp_path)
    monkeypatch.setattr(leave_ledger, "LEAVE_JSON", tmp_path / "records.json")
    monkeypatch.setenv("LEAVE_ANNUAL_DAYS", "15")
    res = leave_ledger.upsert([
        {"docId": "1", "kind": "annual", "date": "2026-12-21", "end": "2026-12-23", "status": "approved"},
        {"docId": "2", "kind": "half_pm", "date": "2026-12-03", "status": "approved"},
        {"docId": "3", "kind": "quarter_am", "date": "2026-11-20", "status": "approved"},
        {"docId": "4", "kind": "trip", "date": "2026-09-16", "end": "2026-09-18", "status": "approved"},
        {"docId": "5", "kind": "annual", "date": "2026-12-30", "status": "pending"},
        {"docId": "6", "kind": "annual", "date": "2026-12-29", "status": "rejected"},
        {"docId": "bad id!", "kind": "annual", "date": "2026-12-01", "status": "approved"},
    ])
    assert res == {"ok": True, "accepted": 6, "rejected": 1}
    s = leave_ledger.summary(2026, TODAY)
    assert s["used_days"] == 0.75 and s["scheduled_days"] == 3.0 and s["pending_days"] == 1.0 and s["remaining_days"] == 11.25
    assert s["trip_count"] == 1 and s["trip_days"] == 3
    assert s["months"][11]["days"] == 3.5 and s["months"][8]["trips"] == 1
    assert "6" not in [r["doc_id"] for r in s["items"]]
    assert leave_ledger.classify("반반차(오후)") == "quarter_pm"


def test_task_progress_judgement():
    snap = {"items": [
        {"key": "A-1", "type": "task", "status": "in_progress", "start": "2026-12-01", "end": "2026-12-20"},
        {"key": "A-2", "type": "task", "status": "todo", "start": "2026-12-01", "end": "2026-12-12"},
        {"key": "A-3", "type": "task", "status": "todo", "start": "2026-11-01", "end": "2026-12-05"},
        {"key": "A-4", "type": "task", "status": "done", "start": "2026-11-01", "end": "2026-11-05"},
    ]}
    res = task_progress.compute(snap, TODAY, {"A-1": {"commits": 3, "last": "2026-12-09", "projects": ["AutoReport"]}})
    t = res["tasks"]
    assert t["A-1"]["state"] == "ok" and t["A-1"]["elapsed"] == 50 and t["A-1"]["text"] == "일정 50% 지남, 커밋 3건"
    assert t["A-2"]["state"] == "behind" and t["A-2"]["text"].endswith("커밋 근거 없음")
    assert t["A-3"]["state"] == "late" and t["A-4"]["state"] == "done"
    assert sorted(res["behind"]) == ["A-2", "A-3"]
    snap["items"][2]["project"] = "CyberSecurity"
    days = {"cybersecurity": ["2026-10-20", "2026-11-03", "2026-11-20", "2026-12-08"]}
    t3 = task_progress.compute(snap, TODAY, {}, days)["tasks"]["A-3"]
    assert t3["project_commits"] == 2 and t3["text"] == "일정 100% 지남, 같은 기간 CyberSecurity 커밋 2건" and t3["state"] == "late"


def test_doc_drafts_and_registry(tmp_path, monkeypatch):
    monkeypatch.setattr(doc_registry, "DOCS_DIR", tmp_path / "docs")
    monkeypatch.setattr(doc_registry, "REGISTRY_JSON", tmp_path / "docs" / "registry.json")
    monkeypatch.setattr(doc_registry, "HISTORY_DIR", tmp_path / "docs" / "history")
    monkeypatch.setattr(doc_registry, "REPO_ROOT", tmp_path)
    item = {"key": "A-9", "type": "task", "status": "todo", "summary": "EOL 시험 결과 보고서 작성", "start": "2026-12-08", "end": "2026-12-14"}
    assert doc_drafts.is_doc_task(item) and doc_drafts.due_for_draft(item, TODAY)
    assert not doc_drafts.is_doc_task({**item, "summary": "센서 펌웨어 수정"})
    draft = doc_drafts.build_draft(item, ["2026-12-09 A-9 결과 정리 (AutoReport)"], [])
    assert "## 결과" in draft and "## 참고: 관련 커밋" in draft
    path = tmp_path / "A-9.md"
    path.write_text(draft, encoding="utf-8")
    entry = doc_registry.register(path, by="claude", title="EOL 시험 결과 보고서", kind="draft")
    assert entry["author"] == "claude" and len(entry["history"]) == 1
    assert doc_registry.register(path, by="claude")["history"][-1]["action"] == "생성"
    path.write_text(draft + "\n## 추가\n- 사람이 쓴 줄\n", encoding="utf-8")
    assert doc_registry.scan() == [entry["id"]]
    after = doc_registry.history(entry["id"])
    assert after["author"] == "together" and after["history"][-1]["by"] == "me" and after["history"][-1]["added"] >= 2
    assert doc_registry.snapshot_text(entry["id"], 0) == draft
    assert doc_registry.listing()[0]["versions"] == 2


def test_command_queue_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(hub_routes, "COMMANDS_DIR", tmp_path)
    monkeypatch.setattr(hub_routes, "COMMANDS_QUEUE", tmp_path / "queue.json")
    intent = hub_command.parse_command("12월 22일 연차", TODAY)
    cmd = hub_routes.queue_command(intent)
    assert cmd["status"] == "pending" and cmd["intent"]["form_label"] == "연차"
    assert [c["id"] for c in hub_routes.load_commands() if c["status"] == "pending"] == [cmd["id"]]
    done = hub_routes.finish_command(cmd["id"], "filled", "ok", {"title": "[연차]R&D본부_김성수_261222", "form": "연차", "x": "drop"})
    assert done["status"] == "filled" and done["filled"] == {"title": "[연차]R&D본부_김성수_261222", "form": "연차"}
    try:
        hub_routes.queue_command({"action": "query_leave"})
    except ValueError:
        pass
    else:
        raise AssertionError("query must not be queued")


def test_hub_html_has_new_sections():
    html = hub_routes.render_hub_html()
    for marker in ('id="cmdForm"', 'id="leaveDlg"', 'id="docsDlg"', "progressChip", "문서 초안", "hub-progress"):
        assert marker in html
    assert " · " not in hub_routes.HUB_BODY


def test_claude_jobs_queue_and_fallback(tmp_path, monkeypatch):
    from datetime import datetime, timedelta

    from scripts import claude_jobs

    monkeypatch.setattr(claude_jobs, "JOBS_DIR", tmp_path)
    monkeypatch.setattr(claude_jobs, "QUEUE_JSON", tmp_path / "queue.json")
    monkeypatch.delenv("AUTOREPORT_LLM_PREFERENCE", raising=False)
    assert claude_jobs.preference() == "claude"
    job = claude_jobs.enqueue("polish_draft", "A-9", {"path": "x"}, fallback_hours=6)
    again = claude_jobs.enqueue("polish_draft", "A-9", {"path": "y"})
    assert again["id"] == job["id"] and len(claude_jobs.pending()) == 1
    assert claude_jobs.fallback_due() == []
    assert [j["id"] for j in claude_jobs.fallback_due(datetime.now() + timedelta(hours=7))] == [job["id"]]
    done = claude_jobs.complete(job["id"], note="Claude 가 다듬음")
    assert done["status"] == "done" and done["done_by"] == "claude" and claude_jobs.summary()["by_claude_today"] == 1


def test_mail_request_flow(tmp_path, monkeypatch):
    from scripts import claude_jobs, mail_requests

    monkeypatch.setattr(mail_requests, "REQ_DIR", tmp_path / "req")
    monkeypatch.setattr(mail_requests, "QUEUE_JSON", tmp_path / "req" / "queue.json")
    monkeypatch.setattr(mail_requests, "REPLIES_DIR", tmp_path / "replies")
    monkeypatch.setattr(mail_requests, "ACTIVITY_DIR", tmp_path / "activity")
    monkeypatch.setattr(claude_jobs, "JOBS_DIR", tmp_path / "jobs")
    monkeypatch.setattr(claude_jobs, "QUEUE_JSON", tmp_path / "jobs" / "queue.json")
    monkeypatch.setattr(doc_registry, "DOCS_DIR", tmp_path / "docs")
    monkeypatch.setattr(doc_registry, "REGISTRY_JSON", tmp_path / "docs" / "registry.json")
    monkeypatch.setattr(doc_registry, "HISTORY_DIR", tmp_path / "docs" / "history")
    monkeypatch.setattr(doc_registry, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(hub_routes, "ACTIVITY_DIR", tmp_path / "activity")
    item = mail_requests.add({"mail_key": "k1", "subject": "RE: [요청] 시험 결과 자료 송부", "sender": "홍길동 <hong@x>", "due": "2099-12-15", "score": 8, "mail_url": "https://gw/m/1"})
    assert item["status"] == "pending" and item["summary"] == "시험 결과 자료 송부"
    assert mail_requests.add({"mail_key": "k1", "subject": "중복"})["id"] == item["id"]
    vague = mail_requests.add({"mail_key": "k2", "subject": "회의록 공유", "ambiguous": True})
    assert vague["status"] == "review" and claude_jobs.pending()[0]["kind"] == "mail_triage"
    assert mail_requests.triage(vague["id"], False)["status"] == "dismissed"

    class Provider:
        def __init__(self):
            self.calls = []

        def create_issue(self, *args, **kwargs):
            self.calls.append((args, kwargs))
            return "APPL-77"

    provider = Provider()
    done = mail_requests.decide(item["id"], True, provider)
    assert done["status"] == "approved" and done["created_key"] == "APPL-77" and done["end"] == "2099-12-15"
    assert provider.calls[0][0][0] == "task" and provider.calls[0][0][1] == "시험 결과 자료 송부"
    assert mail_requests.decide(item["id"], True, provider)["created_key"] == "APPL-77" and len(provider.calls) == 1
    assert mail_requests.mail_links()["APPL-77"]["sender"] == "홍길동 <hong@x>"
    made = mail_requests.make_replies({"items": [{"key": "APPL-77", "status": "done", "summary": "자료 송부", "end": "2026-12-14"}]})
    assert made == ["APPL-77"]
    text = (tmp_path / "replies" / "APPL-77.md").read_text(encoding="utf-8")
    assert "홍길동님, 안녕하세요." in text and "시험 결과 자료 송부" in text
    assert mail_requests.make_replies({"items": [{"key": "APPL-77", "status": "done"}]}) == []
    assert any(j["kind"] == "reply_draft" for j in claude_jobs.pending())


def test_holidays_and_reserved_commands(tmp_path, monkeypatch):
    from datetime import datetime

    from scripts import kr_holidays, mail_log

    monkeypatch.setattr(kr_holidays, "OVERRIDE_JSON", tmp_path / "holidays.json")
    assert not kr_holidays.is_business_day(date(2026, 12, 25))
    assert kr_holidays.filing_time(datetime(2026, 12, 24, 20, 0)) == datetime(2026, 12, 28, 8, 40)
    assert kr_holidays.filing_time(datetime(2026, 12, 14, 10, 5)) == datetime(2026, 12, 14, 10, 5)
    (tmp_path / "holidays.json").write_text('{"2026-12-28": "회사 휴무", "2026-12-25": null}', encoding="utf-8")
    assert kr_holidays.is_business_day(date(2026, 12, 25)) and not kr_holidays.is_business_day(date(2026, 12, 28))

    monkeypatch.setattr(hub_routes, "COMMANDS_DIR", tmp_path)
    monkeypatch.setattr(hub_routes, "COMMANDS_QUEUE", tmp_path / "queue.json")
    monkeypatch.setattr(leave_ledger, "LEAVE_DIR", tmp_path)
    monkeypatch.setattr(leave_ledger, "LEAVE_JSON", tmp_path / "records.json")
    first = hub_routes.queue_command(hub_command.parse_command("12월 22일 연차", TODAY))
    second = hub_routes.queue_command(hub_command.parse_command("12월 23일 오후 반차", TODAY))
    leave_ledger.upsert([{"docId": "1", "kind": "annual", "date": "2026-12-22", "status": "pending"}])
    due = hub_routes.due_commands(datetime(2030, 1, 1))
    assert [c["id"] for c in due] == [second["id"]]
    assert next(c for c in hub_routes.load_commands() if c["id"] == first["id"])["status"] == "cancelled"
    assert hub_routes.due_commands(datetime(2000, 1, 1)) == []

    monkeypatch.setattr(mail_log, "MAIL_DIR", tmp_path / "mail")
    monkeypatch.setattr(mail_log, "INDEX_JSON", tmp_path / "mail" / "index.json")
    res = mail_log.upsert([{"muid": "10", "mbox": "191", "subject": "자료 요청", "fromName": "홍길동", "date": "2026-12-10 09:00:00", "seen": False, "preview": "12/15까지 부탁"},
                           {"muid": "", "subject": "무효"}], total=1453)
    assert res["added"] == 1 and mail_log.upsert([{"muid": "10", "mbox": "191", "subject": "자료 요청", "seen": True}])["updated"] == 1
    st = mail_log.stats(date(2026, 12, 10))
    assert st["count"] == 1 and st["box_total"] == 1453 and st["today"] == 0 or st["today"] == 1
    assert mail_log.search("홍길동", 3650)[0]["subject"] == "자료 요청"


def test_leave_balance_from_hr_mail(tmp_path, monkeypatch):
    monkeypatch.setattr(leave_ledger, "LEAVE_DIR", tmp_path)
    monkeypatch.setattr(leave_ledger, "LEAVE_JSON", tmp_path / "records.json")
    monkeypatch.setattr(leave_ledger, "BALANCE_JSON", tmp_path / "balance.json")
    monkeypatch.delenv("LEAVE_ANNUAL_DAYS", raising=False)
    leave_ledger.upsert([{"docId": "110015", "kind": "quarter_pm", "date": "2026-10-28", "status": "approved"},
                         {"docId": "111577", "kind": "annual", "date": "2026-12-22", "status": "approved"}])
    res = leave_ledger.set_balance({"basis": "2026-12-09", "carry": -0.5, "granted": 17, "total": 16.5, "used": 9.5, "remaining": 7,
                                    "history": [{"date": "2026-01-08", "label": "반차", "days": 0.5}, {"date": "2026-10-28", "label": "반반차", "days": 0.25}]})
    assert res["ok"] and res["history"] == 2
    s = leave_ledger.summary(2026, TODAY)
    assert s["official"]["remaining"] == 7 and s["official"]["after_basis"] == 1.0 and s["remaining_days"] == 6.0
    assert s["official"]["history_complete"] is False and s["official"]["data_until"] == "2026-10-28"
    assert s["total_days"] == 16.5 and s["used_days"] == 9.5 and s["scheduled_days"] == 1.0
    dates = [r["date"] for r in s["items"]]
    assert dates.count("2026-10-28") == 1 and "2026-01-08" in dates
    assert leave_ledger.set_balance({"basis": "2026-11-01", "total": 16.5, "remaining": 9})["kept"] == "2026-12-09"


def test_leave_balance_counts_approvals_missing_from_stale_hr_data(tmp_path, monkeypatch):
    monkeypatch.setattr(leave_ledger, "LEAVE_DIR", tmp_path)
    monkeypatch.setattr(leave_ledger, "LEAVE_JSON", tmp_path / "records.json")
    monkeypatch.setattr(leave_ledger, "BALANCE_JSON", tmp_path / "balance.json")
    monkeypatch.delenv("LEAVE_ANNUAL_DAYS", raising=False)
    leave_ledger.upsert([{"docId": "110015", "kind": "quarter_pm", "date": "2026-10-28", "status": "approved"},
                         {"docId": "110428", "kind": "annual", "date": "2026-11-16", "status": "approved"},
                         {"docId": "110853", "kind": "quarter_am", "date": "2026-11-20", "status": "approved"},
                         {"docId": "111182", "kind": "half_am", "date": "2026-12-03", "status": "approved"},
                         {"docId": "111577", "kind": "annual", "date": "2026-12-22", "status": "approved"},
                         {"docId": "111600", "kind": "annual", "date": "2026-12-29", "status": "pending"},
                         {"docId": "107673", "kind": "trip", "date": "2026-08-20", "status": "approved"}])
    leave_ledger.set_balance({"basis": "2026-12-09", "total": 16.5, "used": 2.75, "remaining": 13.75,
                              "history": [{"date": "2026-04-23", "label": "연차", "days": 1}, {"date": "2026-07-02", "label": "반차", "days": 0.5},
                                          {"date": "2026-07-03", "label": "연차", "days": 1}, {"date": "2026-10-28", "label": "반반차", "days": 0.25}]})
    s = leave_ledger.summary(2026, date(2026, 12, 14))
    o = s["official"]
    assert o["history_complete"] is True and o["data_until"] == "2026-10-28"
    assert [m["date"] for m in o["missing"]] == ["2026-11-16", "2026-11-20", "2026-12-03", "2026-12-22"]
    assert o["added_to_date"] == 1.75 and o["added_scheduled"] == 1.0 and o["estimated_remaining"] == 11.0
    assert s["used_days"] == 4.5 and s["scheduled_days"] == 1.0 and s["pending_days"] == 1.0 and s["remaining_days"] == 11.0
    assert s["used_days"] + s["scheduled_days"] + s["remaining_days"] == s["total_days"]


def test_leave_command_with_approvers(tmp_path, monkeypatch):
    cases = {
        "12월 22일 연차, 사유 개인 사정, 결재 이영우 이류환": (["이영우", "이류환"], "개인 사정"),
        "다음 주 화요일 오후 반차 1차 이류환 2차 이영우 상무": (["이류환", "이영우 상무"], ""),
        "12/22 연차 결재자는 이류환 책임, 이영우 상무로": (["이류환 책임", "이영우 상무"], ""),
        "12월 22일 연차 결재 김지은, 박하은": (["김지은", "박하은"], ""),
        "내일 오후 반차 결재 이수진님으로": (["이수진"], ""),
        "12월 22일 연차, 사유 병원": (["남주영"], "병원"),
    }
    for text, (names, reason) in cases.items():
        intent = hub_command.parse_command(text, TODAY)
        assert intent["action"] == "leave" and intent["approvers"] == names and intent["reason"] == reason, (text, intent)
    trip = hub_command.parse_command("12/15~17 부산 출장, 고객사 점검, 결재 이영우님 이류환님 순서로", TODAY)
    assert trip["place"] == "부산" and trip["reason"] == "고객사 점검" and trip["approvers"] == ["이영우", "이류환"]
    assert trip["message"].endswith("결재 이영우 → 이류환")
    monkeypatch.setattr(hub_routes, "COMMANDS_DIR", tmp_path)
    monkeypatch.setattr(hub_routes, "COMMANDS_QUEUE", tmp_path / "queue.json")
    cmd = hub_routes.queue_command({**trip, "approvers": ["이영우<script>", "이류환", "셋째"]})
    assert cmd["intent"]["approvers"] == ["이영우script", "이류환"]
    plain = hub_command.parse_command("12월 22일 연차", TODAY)
    assert plain["approvers"] == ["남주영"] and plain["approvers_default"] and plain["message"].endswith("결재 남주영 (기본)")
    assert hub_routes.queue_command(plain)["intent"]["approvers"] == ["남주영"]
    monkeypatch.setenv("LEAVE_DEFAULT_APPROVERS", "")
    assert "approvers" not in hub_routes.queue_command(hub_command.parse_command("12월 22일 연차", TODAY))["intent"]


def test_opened_mail_body_saved_linked_and_searchable(tmp_path, monkeypatch):
    from scripts import hub_search, mail_log
    monkeypatch.setattr(mail_log, "MAIL_DIR", tmp_path / "mail")
    monkeypatch.setattr(mail_log, "INDEX_JSON", tmp_path / "mail" / "index.json")
    monkeypatch.setattr(mail_log, "BODIES_DIR", tmp_path / "mail" / "bodies")
    mail_log.upsert([{"muid": "1724565", "mbox": "191", "subject": "통합 EOL 자료 공유", "fromName": "이영우", "date": "2026-12-14 16:33:00",
                      "preview": "금일 컨셉회의 진행했던"}])
    res = mail_log.save_body({"subject": "통합 EOL 자료 공유 ", "sender": "이영우", "date": "2026-12-14 16:33",
                              "body": "금일 컨셉회의 진행했던 통합 EOL 자료 공유드립니다. 납기는 1월 15일입니다."})
    assert res["ok"] and res["linked"] == "191:1724565"
    assert mail_log.load()["mails"]["191:1724565"]["body"] == res["key"]
    found = mail_log.find_body("통합 EOL")
    assert found and "1월 15일" in found[0]["text"] and found[0]["id"] == "191:1724565"
    rows = hub_search.collect_mails()
    assert any("1월 15일" in r[3] for r in rows)
    try:
        mail_log.save_body({"subject": "", "body": "x"})
    except ValueError:
        pass
    else:
        raise AssertionError("empty subject must fail")



def test_phone_can_hand_mail_summary_to_claude(monkeypatch):
    asked = []
    monkeypatch.setattr(hub_chat, "act_ask_claude", lambda req: asked.append(req) or {"queued": True})
    res = hub_chat.phone_reply("클로드에게: 메일 요약 — 12/15에 받은 메일 4통(2026-12-15 기준). 본문까지 읽고 정리.")
    assert asked and asked[0].startswith("메일 요약") and "Claude 에게 맡겼습니다" in res["text"]
    assert "PC 킴스 허브 챗에서" in hub_chat.phone_reply("안 읽은 메일 요약해줘")["text"]


def test_trip_detail_from_groupware_doc(tmp_path, monkeypatch):
    monkeypatch.setattr(leave_ledger, "LEAVE_DIR", tmp_path)
    monkeypatch.setattr(leave_ledger, "LEAVE_JSON", tmp_path / "records.json")
    trip = {"place": "", "reason": "현보 본사 마스터EOL 셋업", "direct_out": True, "direct_in": True, "start_time": "08:30", "end_time": "17:40",
            "fields": {"현지출퇴근·출근": "✓", "현지출퇴근·퇴근": "✓"}}
    assert leave_ledger.upsert([{"docId": "111860", "kind": "trip", "date": "2026-12-16", "status": "pending", "trip": trip}])["accepted"] == 1
    rec = leave_ledger.load()["records"]["111860"]
    assert rec["trip"]["direct_out"] and rec["trip"]["reason"] == "현보 본사 마스터EOL 셋업" and rec["trip"]["fields"]["현지출퇴근·퇴근"] == "✓"
    leave_ledger.upsert([{"docId": "111860", "kind": "trip", "date": "2026-12-16", "status": "approved"}])
    assert leave_ledger.load()["records"]["111860"]["trip"]["direct_in"]
    intent = hub_command.parse_command("12월 17일 그린코어로 출장 직출 직퇴", TODAY)
    assert intent["place"] == "그린코어" and intent["direct_out"] and intent["direct_in"] and "직출 · 직퇴" in intent["message"]
    kept = hub_routes.queue_command(intent)["intent"]
    assert kept["direct_out"] is True and kept["direct_in"] is True
