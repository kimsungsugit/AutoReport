from datetime import date

import pytest

from scripts import gw_submit, hub_chat, hub_command, hub_routes, prep_work, trip_route

PLACE = {"lat": 37.2, "lon": 127.09, "label": "경기 화성시 동탄대로 123 (그린코어)", "via": "kakao"}


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(prep_work, "PREP_DIR", tmp_path / "prep")
    monkeypatch.setattr(prep_work, "QUEUE_JSON", tmp_path / "prep" / "queue.json")
    monkeypatch.setattr(hub_routes, "COMMANDS_QUEUE", tmp_path / "commands.json")
    sent, looked = [], []
    monkeypatch.setattr(prep_work, "notify", lambda title, msg, **kw: sent.append((title, msg, kw)))
    monkeypatch.setattr(gw_submit, "portal_link", lambda: "https://portal/login?x")
    monkeypatch.setattr(gw_submit, "_find_place", lambda q: looked.append(q) or ((PLACE, [PLACE], q) if q else (None, [], "")))
    monkeypatch.setattr(hub_routes, "_sibling", lambda name: {"gw_submit": gw_submit, "kr_holidays": type("K", (), {"filing_time": staticmethod(lambda: __import__("datetime").datetime(2026, 12, 16, 9))})}.get(name) or __import__(f"scripts.{name}", fromlist=["x"]))
    return {"sent": sent, "looked": looked}


def intent(text="12월 18일 그린코어로 출장 직퇴, 사유 시료 전달"):
    return hub_command.parse_command(text, date(2026, 12, 16))


def test_request_makes_review_item_and_notifies(env):
    res = gw_submit.request(intent(), "phone")
    item = res["item"]
    assert res["ok"] and item["kind"] == "gw_submit" and item["status"] == "review" and "그린코어" in item["title"] and "직퇴" in item["title"]
    md = (prep_work.item_dir(item) / "신청서.md").read_text(encoding="utf-8")
    assert "퇴근(직퇴)" in md and "동탄대로 123" in md and "그린코어 시료 전달" in md and "남주영" in md
    assert env["sent"][-1][0] == "상신 승인 요청 · 근태" and "https://portal/login?x" in env["sent"][-1][1]
    assert [b["data"] for b in env["sent"][-1][2]["buttons"]] == [f"p:{item['id']}:a", f"p:{item['id']}:d"]
    assert "같은 근태 상신 요청" in gw_submit.request(intent(), "phone")["error"]
    assert prep_work.listing()[0]["files"][0]["name"] == "신청서.md"


def test_approve_queues_fill_and_submit(env):
    item = gw_submit.request(intent())["item"]
    res = prep_work.decide(item["id"], "approve", via="phone")
    assert res["ok"] and res["item"]["status"] == "approved" and "상신" in res["item"]["note"]
    cmd = hub_routes.load_commands()[-1]
    assert cmd["intent"]["submit"] is True and cmd["intent"]["prep_id"] == item["id"] and cmd["intent"]["direct_in"] is True and cmd["intent"]["place"] == "그린코어"
    assert env["sent"][-1][0] == "승인 · 근태 상신"


def test_redo_with_address_relooks_without_claude(env, monkeypatch):
    from scripts import claude_jobs
    jobs = []
    monkeypatch.setattr(claude_jobs, "enqueue", lambda *a, **k: jobs.append(a))
    item = gw_submit.request(intent())["item"]
    res = prep_work.decide(item["id"], "redo", comment="경기 화성시 동탄대로 125")
    assert res["item"]["status"] == "review" and env["looked"][-1] == "경기 화성시 동탄대로 125" and not jobs
    assert gw_submit._source(res["item"])["address_query"] == "경기 화성시 동탄대로 125"


def test_command_done_notifies_and_runs_trip_follow_up(env, monkeypatch):
    item = gw_submit.request(intent())["item"]
    prep_work.decide(item["id"], "approve")
    cmd = hub_routes.load_commands()[-1]
    calls = []

    class Chat:
        @staticmethod
        def visit_api(action, **kw):
            calls.append((action, kw))
            return {"ok": True, "item": {"id": "abcd1234", "rev": 1, "confirmed": False}} if action == "add" else {"ok": True}
    real = gw_submit._sib
    monkeypatch.setattr(gw_submit, "_sib", lambda name: Chat if name == "hub_chat" else real(name))
    monkeypatch.setattr(trip_route, "settings", lambda: {"origin": "회사 주소", "home": "집 주소", "km_per_l": 7, "price_per_l": 1650, "places": {}})
    made = []
    monkeypatch.setattr(trip_route, "make", lambda *a, **k: made.append((a, k)) or {"ok": True, "trip": {"km_total": 62.8, "cost": 14803}})
    hub_routes.finish_command(cmd["id"], "filled", "상신했습니다", {"form": "출장(외근)"}, None, {"submitted": True, "dialogs": ["상신하시겠습니까?"]})
    done = prep_work.get(item["id"])
    assert done["submitted"] and done["note"].startswith("상신했습니다") and "유류비 14,803원" in done["note"]
    assert calls[0][0] == "add" and calls[0][1]["text"] == "일정: 12/18 08:30 그린코어 출장, 경기 화성시 동탄대로 123 (그린코어) (550분)"
    assert calls[1] == ("pick", {"id": "abcd1234", "rev": 1, "index": 0})
    assert made[0][1]["confirmed"][1] == PLACE and made[0][0][4] == "2026-12-18" and made[0][0][6] is True
    assert env["sent"][-1][0] == "상신 완료 · 근태"


def test_command_failure_is_reported(env):
    item = gw_submit.request(intent("12월 22일 연차"))["item"]
    prep_work.decide(item["id"], "approve")
    cmd = hub_routes.load_commands()[-1]
    hub_routes.finish_command(cmd["id"], "failed", "상신 못 함", {}, None, {"submitted": False, "error": "채운 내용이 요청과 달라 상신하지 않았습니다 (title)"})
    assert "상신하지 못했습니다: 채운 내용이 요청과 달라" in prep_work.get(item["id"])["note"] and env["sent"][-1][0] == "상신 실패 · 근태"



def test_logged_out_returns_item_to_review(env):
    item = gw_submit.request(intent("12월 22일 연차"))["item"]
    prep_work.decide(item["id"], "approve")
    cmd = hub_routes.load_commands()[-1]
    hub_routes.finish_command(cmd["id"], "failed", "상신 못 함", {}, None, {"submitted": False, "login": True, "error": "그룹웨어 로그인이 풀려 있음"})
    again = prep_work.get(item["id"])
    assert again["status"] == "review" and "로그인" in again["note"] and env["sent"][-1][0] == "상신 못 함 · 그룹웨어 로그인 필요"
    assert prep_work.decide(item["id"], "approve")["ok"]


def test_stopped_before_click_can_be_approved_again(env):
    item = gw_submit.request(intent("12월 22일 연차"))["item"]
    prep_work.decide(item["id"], "approve")
    cmd = hub_routes.load_commands()[-1]
    hub_routes.finish_command(cmd["id"], "failed", "상신 못 함", {}, None, {"submitted": False, "clicked": False, "error": "채운 내용이 요청과 달라 상신하지 않았습니다 (dates)"})
    again = prep_work.get(item["id"])
    assert again["status"] == "review" and "누르기 전에 멈췄습니다" in again["note"] and env["sent"][-1][0] == "상신 못 함 · 다시 승인할 수 있음"
    assert hub_routes.load_commands()[-1]["submit"]["clicked"] is False


def test_failure_after_click_stays_for_manual_check(env):
    item = gw_submit.request(intent("12월 23일 연차"))["item"]
    prep_work.decide(item["id"], "approve")
    cmd = hub_routes.load_commands()[-1]
    hub_routes.finish_command(cmd["id"], "failed", "상신 못 함", {}, None, {"submitted": False, "clicked": True, "error": "결재라인을 지정해 주세요"})
    again = prep_work.get(item["id"])
    assert again["status"] == "approved" and "상신하지 못했습니다: 결재라인" in again["note"] and env["sent"][-1][0] == "상신 실패 · 근태"


def test_login_needed_notifies_once_per_half_hour(env, monkeypatch):
    monkeypatch.setitem(hub_routes.GW_LOGIN_NOTICE, "at", 0.0)
    monkeypatch.setattr(hub_routes, "_sibling", lambda name: prep_work)
    assert hub_routes.gw_login_needed(True, now=10_000)["notified"]
    assert not hub_routes.gw_login_needed(True, now=10_000 + 600)["notified"]
    assert hub_routes.gw_login_needed(False, now=10_000 + 1900)["notified"]
    assert env["sent"][-2][0] == "그룹웨어 로그인 필요" and "아이디는 채워" in env["sent"][-2][1] and "아이디는 채워" not in env["sent"][-1][1]
    assert len(hub_routes.read_json(hub_routes.COMMANDS_QUEUE.parent / "gw_login_events.json", {})["events"]) == 3


def test_missing_fields_are_told_and_filled_from_chat(env):
    reply = hub_chat.submit_request_reply(intent("12월 18일 그린코어로 출장"), "phone")
    assert "비어 있는 칸: 출장 목적(사유)" in reply and "직출·직퇴: 말씀이 없어 둘 다 체크 안 함" in reply
    item = prep_work.listing()[0]
    assert "출장 목적(사유)" in (prep_work.item_dir(item) / "신청서.md").read_text(encoding="utf-8")
    assert "비어 있는 칸" in env["sent"][-1][1]
    out = hub_chat.phone_reply("사유 시료 전달")["text"]
    assert out.startswith("신청서를 고쳤습니다") and "빈 칸 없음. 승인하면 상신합니다." in out and "직출·직퇴: 말씀이 없어" in out
    out = hub_chat.rule_reply("직퇴", "hub")["text"]
    assert "(직퇴)" in out and "빈 칸 없음. 승인하면 상신합니다." in out and "직출·직퇴: 말씀이 없어" not in out
    again = prep_work.get(item["id"])
    got = gw_submit._source(again)["intent"]
    assert again["status"] == "review" and got["reason"] == "시료 전달" and got["direct_in"] is True and got["direct_out"] is False
    assert "| 사유 | 그린코어 시료 전달 |" in (prep_work.item_dir(again) / "신청서.md").read_text(encoding="utf-8")


def test_fill_needs_a_fresh_open_request(env):
    assert gw_submit.fill_reply("사유 시료 전달") is None
    item = gw_submit.request(intent("12월 22일 연차"))["item"]
    prep_work.decide(item["id"], "approve")
    assert gw_submit.fill_reply("사유 개인 용무") is None
    gw_submit.request(intent("12월 29일 연차"))
    assert gw_submit.fill_reply("장소 그린코어") is None
    from datetime import datetime, timedelta
    assert gw_submit.fill_reply("사유 개인 용무", now=datetime.now() + timedelta(hours=13)) is None
    assert gw_submit.fill_reply("사유 개인 용무").startswith("신청서를 고쳤습니다")

def test_chat_and_phone_create_requests(env):
    out = hub_chat.rule_reply("12월 18일 그린코어로 출장 직퇴, 사유 시료 전달")
    assert "근태 상신 승인 요청을 만들었습니다" in out["text"] and "동탄대로" in out["text"]
    card = hub_chat.rule_reply("12월 23일 연차 채워만 줘")
    assert card.get("cards") and "상신은 직접" in card["text"]
    phone = hub_chat.phone_reply("12월 24일 연차")
    assert "근태 상신 승인 요청" in phone["text"]
    assert [i["status"] for i in prep_work.load() if i["kind"] == "gw_submit"] == ["review", "review"]
