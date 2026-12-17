import json
from datetime import date, datetime

import pytest

from scripts import mail_actions, prep_work

MAILS = {
    "191:1": {"subject": "[회의] 12/18(목) 오후 2시 그린코어 EOL 설계 검토", "from_name": "민동욱", "from_email": "dongeul@x.com", "box": "INBOX",
              "date": "2026-12-16 10:00:00", "first_seen": "2026-12-17T09:02:50", "preview": "장소: 그린코어 화성공장 2층 회의실\n참석 부탁드립니다.", "body": "b1"},
    "191:2": {"subject": "(광고) 레이저 용어 사전", "from_email": "x@keyence.co.kr", "box": "INBOX", "date": "2026-12-17 09:12:00",
              "first_seen": "2026-12-17T09:12:00", "preview": "검토 부탁드립니다"},
    "191:3": {"subject": "Master sample 선정 결과 송부의 건", "from_name": "조승민", "from_email": "smjo@x.com", "box": "INBOX",
              "date": "2026-12-10 09:00:00", "first_seen": "2026-12-10T09:00:00", "preview": "12월 19일까지 회신 바랍니다."},
    "191:4": {"subject": "근태 알림(20261217)", "from_name": "현보 MES", "from_email": "no-reply@x.com", "box": "INBOX",
              "date": "2026-12-17 09:10:00", "first_seen": "2026-12-17T09:10:00", "preview": "확인 부탁드립니다"},
}


class FakeLog:
    BODIES_DIR = None

    @staticmethod
    def load():
        return {"mails": MAILS}

    @staticmethod
    def body_text(key):
        return "제목: x\n\n12월 18일 14시 그린코어 화성공장 2층 회의실에서 설계 검토 회의를 합니다. 장소: 그린코어 화성공장 2층 회의실" if key == "b1" else ""


@pytest.fixture()
def env(tmp_path, monkeypatch):
    FakeLog.BODIES_DIR = tmp_path / "bodies"
    monkeypatch.setattr(mail_actions, "OFFERS_JSON", tmp_path / "offers.json")
    monkeypatch.setattr(prep_work, "PREP_DIR", tmp_path / "prep")
    monkeypatch.setattr(prep_work, "QUEUE_JSON", tmp_path / "prep" / "queue.json")
    sent, jobs, visits, devs = [], [], [], []
    monkeypatch.setattr(prep_work, "notify", lambda title, msg, **kw: sent.append((title, msg, kw)))
    monkeypatch.setattr(prep_work, "_enqueue", lambda item, comment="": jobs.append(item["kind"]))

    class Chat:
        @staticmethod
        def visit_api(action, **payload):
            visits.append(payload["text"])
            return {"ok": True, "item": {"code": "ab12"}}

    class Dev:
        @staticmethod
        def create(name, requirements, **kw):
            devs.append((name, requirements, kw))
            return {"id": "d1"}

    real = mail_actions._sib
    monkeypatch.setattr(mail_actions, "_sib", lambda name: {"mail_log": FakeLog, "hub_chat": Chat, "dev_flow": Dev}.get(name) or real(name))
    return {"sent": sent, "jobs": jobs, "visits": visits, "devs": devs}


def mid(key):
    return mail_actions.app_id(key)


def test_reply_reasons_and_event_guess():
    assert "요청" in mail_actions.reply_reasons(MAILS["191:1"]) and mail_actions.reply_reasons(MAILS["191:2"]) == []
    assert mail_actions.reply_reasons(MAILS["191:4"]) == [] and "기한 12월 19일까지" in mail_actions.reply_reasons(MAILS["191:3"])
    g = mail_actions.guess_event(MAILS["191:1"])
    assert g == {"date": "2026-12-18", "time": "14:00", "place": "그린코어 화성공장 2층 회의실", "title": "그린코어 EOL 설계 검토", "minutes": 60}
    assert mail_actions.guess_event({"subject": "주간 회의 안내", "date": "2026-12-15", "preview": "일시: 2026.12.22 10:30\n위치: 본사 3층"})["time"] == "10:30"
    assert mail_actions.guess_event({"subject": "자료 공유", "date": "2026-12-15", "preview": "첨부 확인 바랍니다"}) is None
    assert mail_actions.event_text("2026-12-18", "14:00", "설계, 검토", "화성, 2층", 90) == "회의: 12/18 14:00 설계 검토, 화성 2층 (90분)"


def test_view_keeps_body_out_unless_local(env):
    assert mail_actions.view(MAILS["191:1"])["has_body"] is True
    assert mail_actions.view({**MAILS["191:1"], "subject": "설계 검토", "preview": ""})["guess"] is None
    assert mail_actions.view({**MAILS["191:1"], "subject": "설계 검토", "preview": ""}, use_body=True)["guess"]["date"] == "2026-12-18"


def test_offer_new_asks_once_with_buttons(env):
    now = datetime(2026, 12, 17, 9, 30)
    assert mail_actions.offer_new(now) == [mid("191:1")]
    title, msg, kw = env["sent"][-1]
    assert title == "회신 초안을 만들까요? · 메일" and "민동욱" in msg and [b["data"] for b in kw["buttons"]] == [f"m:{mid('191:1')}:r0", f"m:{mid('191:1')}:r1", f"m:{mid('191:1')}:x"]
    assert mail_actions.offer_new(now) == [] and len(env["sent"]) == 1


def test_apply_reply_dev_event_skip(env):
    res = mail_actions.apply({"id": mid("191:1"), "action": "reply", "docs": True, "style": 2, "note": "다음 주로"}, via="telegram")
    assert res["ok"] and env["jobs"] == ["mail_reply"] and "자료 초안" in res["message"]
    item = prep_work.get(res["prep_id"])
    src = json.loads((prep_work.item_dir(item) / "source.json").read_text(encoding="utf-8"))
    assert src["with_docs"] is True and src["style"] == "일정 조율" and src["note"] == "다음 주로" and src["body_file"].endswith("b1.txt")
    assert mail_actions.apply({"id": mid("191:1"), "action": "reply"})["ok"] is False
    assert mail_actions.answered(mid("191:1")) == "reply_docs"
    res = mail_actions.apply({"id": mid("191:3"), "action": "reply"})
    assert res["ok"] and "앞 300자" in res["message"]
    res = mail_actions.apply({"id": mid("191:1"), "action": "dev", "name": "EOL/설계"})
    assert res["ok"] and env["devs"][0][0] == "EOL 설계" and "설계 검토 회의" in env["devs"][0][1]
    res = mail_actions.apply({"id": mid("191:1"), "action": "event", "date": "2026-12-18", "time": "14:00", "title": "설계 검토", "place": "그린코어"})
    assert res["ok"] and env["visits"] == ["회의: 12/18 14:00 설계 검토, 그린코어 (60분)"]
    assert mail_actions.apply({"id": mid("191:1"), "action": "event", "date": "2026-12-18"})["ok"] is False
    assert mail_actions.apply({"id": mid("191:3"), "action": "skip"})["ok"] and mail_actions.answered(mid("191:3")) == "skip"
    assert mail_actions.apply({"id": "zz", "action": "reply"})["ok"] is False
    assert mail_actions.apply({"id": "0" * 12, "action": "reply"})["error"].startswith("메일 기록에서")
