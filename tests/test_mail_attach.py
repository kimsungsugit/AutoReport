import base64
import json
import sys

import pytest

from scripts import mail_attach

MAILS = {
    "191:9": {"subject": "GCPAS 통합 EOL 컨셉 자료", "from_name": "조승민", "from_email": "smjo@x.com", "date": "2026-12-16 10:00:00"},
}


class FakeLog:
    @staticmethod
    def load():
        return {"mails": MAILS}


class FakeSearch:
    rows = []

    @staticmethod
    def search(q, limit=20, sources=None, for_llm=False, build=True):
        terms = q.split()
        out = []
        for source, ref, title, body, day, url in FakeSearch.rows:
            if sources and source not in sources:
                continue
            if all(t.lower() in (title + body).lower() for t in terms):
                out.append({"source": source, "label": source, "ref": ref, "title": title, "date": day, "url": url, "snippet": ""})
        return {"query": q, "results": out[:limit]}

    @staticmethod
    def rebuild():
        FakeSearch.rows = mail_attach.search_rows()
        return len(FakeSearch.rows)


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("MAIL_ATTACH_DIR", str(tmp_path / "메일첨부"))
    monkeypatch.setattr(mail_attach, "INDEX_JSON", tmp_path / "attachments.json")
    monkeypatch.setattr(mail_attach, "TEXT_DIR", tmp_path / "attach_text")
    monkeypatch.setattr(mail_attach, "LAST_RESULTS", tmp_path / "last_found.json")
    monkeypatch.setitem(sys.modules, "scripts.mail_log", FakeLog)
    monkeypatch.setitem(sys.modules, "scripts.hub_search", FakeSearch)
    monkeypatch.setattr(mail_attach.threading, "Thread", lambda target, **kw: type("T", (), {"start": staticmethod(target)})())
    sent = []
    monkeypatch.setattr(mail_attach, "send_to_telegram", lambda path: sent.append(path) or {"ok": True})
    FakeSearch.rows = []
    return tmp_path, sent


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def test_save_dedupes_and_links_mail(env):
    tmp, _ = env
    body = {"subject": "GCPAS 통합 EOL 컨셉 자료", "sender": "조승민 <smjo@x.com>", "date": "2026-12-16 10:00", "name": "EOL/컨셉:v1.pdf",
            "dom_name": "EOL/컨셉:v1.pdf", "b64": _b64(b"%PDF-1 hello"), "text": "통합 EOL 일정 2027년 3월"}
    first = mail_attach.save(body)
    assert first["ok"] and first["text"]
    path = tmp / "메일첨부" / "2026-12" / "조승민_EOL 컨셉 v1.pdf"
    assert path.read_bytes() == b"%PDF-1 hello"
    again = mail_attach.save(body)
    assert again.get("dup") and again["id"] == first["id"]
    rec = mail_attach.get(first["id"])
    assert rec["mail_key"] == "191:9" and len(rec["mail_id"]) == 12
    assert [f["name"] for f in mail_attach.for_mail(rec["mail_id"])] == ["EOL 컨셉 v1.pdf"]
    assert mail_attach.known("GCPAS 통합 EOL 컨셉 자료", "조승민 <smjo@x.com>", ["EOL/컨셉:v1.pdf", "other.xlsx"])["saved"] == ["EOL/컨셉:v1.pdf"]
    assert "2027년 3월" in mail_attach.text_of(first["id"])


def test_same_name_different_content_gets_suffix(env):
    tmp, _ = env
    base = {"subject": "A", "sender": "kim@x.com", "date": "2026-12-01", "name": "list.xlsx"}
    mail_attach.save({**base, "b64": _b64(b"one")})
    mail_attach.save({**base, "subject": "B", "b64": _b64(b"two")})
    names = sorted(p.name for p in (tmp / "메일첨부" / "2026-12").iterdir())
    assert names == ["kim_list (2).xlsx", "kim_list.xlsx"]


def test_rejects_empty_and_large(env, monkeypatch):
    assert not mail_attach.save({"name": "x.bin", "b64": ""})["ok"]
    monkeypatch.setattr(mail_attach, "MAX_BYTES", 3)
    assert not mail_attach.save({"name": "x.bin", "b64": _b64(b"1234")})["ok"]


def test_find_then_send_and_open(env, monkeypatch):
    tmp, sent = env
    mail_attach.save({"subject": "GCPAS 통합 EOL 컨셉 자료", "sender": "조승민 <smjo@x.com>", "date": "2026-12-16", "name": "EOL 사양서.pdf",
                      "b64": _b64(b"pdf"), "text": "그린코어 견적 포함"})
    assert mail_attach.find_reply("지난주 회의 메일 찾아줘", "phone") is None
    reply = mail_attach.find_reply("그린코어 견적 파일 찾아줘", "phone")
    assert "1. EOL 사양서.pdf" in reply and "1번 보내줘" in reply
    assert mail_attach.pick_reply("1번 보내줘", "phone") == "텔레그램으로 보냈습니다: 조승민_EOL 사양서.pdf"
    assert sent and sent[0].name == "조승민_EOL 사양서.pdf"
    assert "보내줘" in mail_attach.pick_reply("1번 열어줘", "phone")
    assert "1~1번" in mail_attach.pick_reply("5번 보내줘", "phone")
    assert mail_attach.pick_reply("1번 보내줘", "hub") is None
    opened = []
    monkeypatch.setattr(mail_attach, "_open_path", lambda p: opened.append(p) or True)
    assert "1번 열어줘" in mail_attach.find_reply("EOL 사양서 어디 있어?", "hub")
    assert mail_attach.pick_reply("1번 열어줘", "hub").startswith("PC에서 열었습니다")
    assert opened


def test_send_refuses_big_file(env, monkeypatch):
    _, sent = env
    mail_attach.save({"subject": "A", "sender": "kim@x.com", "name": "도면.zip", "b64": _b64(b"x" * 50)})
    monkeypatch.setattr(mail_attach, "SEND_MAX_BYTES", 10)
    mail_attach.find_reply("도면 파일 찾아줘", "phone")
    assert "20MB까지" in mail_attach.pick_reply("1번 보내줘", "phone") and not sent


def test_keywords_and_patterns():
    assert mail_attach._keywords("그린코어에서 온 견적서") == "그린코어 견적서"
    assert mail_attach.FIND_RE.match("견적서 찾아줘") and mail_attach.FILE_HINT.search("견적서 찾아줘")
    assert not mail_attach.PICK_RE.match("2번요")
    assert mail_attach._sender_short("smjo@hyunbo.com") == "smjo"


def test_empty_sender_filled_from_mail_record(env):
    tmp, _ = env
    res = mail_attach.save({"subject": "GCPAS 통합 EOL 컨셉 자료", "sender": "", "date": "", "name": "컨셉.pptx", "dom_name": "컨셉", "b64": _b64(b"ppt")})
    rec = mail_attach.get(res["id"])
    assert rec["sender"] == "조승민 <smjo@x.com>" and rec["path"].endswith("조승민_컨셉.pptx") and "2026-12" in rec["path"]
    assert mail_attach.known("GCPAS 통합 EOL 컨셉 자료", "", ["컨셉"])["saved"] == ["컨셉"]


def test_repair_renames_old_sender_placeholder(env):
    tmp, _ = env
    folder = tmp / "메일첨부" / "2026-12"
    folder.mkdir(parents=True)
    old = folder / "보낸사람_컨셉.pptx"
    old.write_bytes(b"ppt")
    mail_attach.INDEX_JSON.write_text(json.dumps([{"id": "abc123abc123", "name": "컨셉.pptx", "dom_name": "컨셉", "path": str(old), "size": 3,
                                                    "sha1": "x", "subject": "GCPAS 통합 EOL 컨셉 자료", "sender": "", "date": "", "mail_key": "191:9",
                                                    "mail_id": "m", "text": False}], ensure_ascii=False), encoding="utf-8")
    assert mail_attach.known("GCPAS 통합 EOL 컨셉 자료", "", ["컨셉"])["saved"] == ["컨셉"]
    rec = mail_attach.get("abc123abc123")
    assert rec["sender"] == "조승민 <smjo@x.com>" and rec["path"].endswith("조승민_컨셉.pptx") and not old.exists()


def test_pick_summary_goes_to_file_view(monkeypatch, tmp_path):
    f = tmp_path / "사양서.pdf"
    f.write_bytes(b"%PDF-1.4")
    monkeypatch.setattr(mail_attach, "_recall", lambda via: [{"path": str(f), "name": f.name}])
    monkeypatch.setattr(mail_attach, "_file_id", lambda path: "0123456789ab")
    asked = {}

    class FV:
        @staticmethod
        def request_summary(fid, via="hub"):
            asked.update(fid=fid, via=via)
            return {"ok": True, "message": "Claude에게 맡겼습니다. 오늘 17:40 Claude 작업 때 요약합니다."}
    real = mail_attach._sib
    monkeypatch.setattr(mail_attach, "_sib", lambda name: FV if name == "file_view" else real(name))
    assert "Claude에게 맡겼습니다" in mail_attach.pick_reply("1번 요약해줘", via="telegram")
    assert asked == {"fid": "0123456789ab", "via": "telegram"}
    monkeypatch.setattr(mail_attach, "_file_id", lambda path: "")
    assert "허브 파일 목록에 없어" in mail_attach.pick_reply("1번 요약해줘")
