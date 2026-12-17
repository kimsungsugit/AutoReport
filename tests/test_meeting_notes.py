import json

from scripts import meeting_notes


def _setup(tmp_path, monkeypatch):
    meetings = tmp_path / "meetings"
    inbox = meetings / "inbox"
    inbox.mkdir(parents=True)
    monkeypatch.setattr(meeting_notes, "MEETINGS_DIR", meetings)
    monkeypatch.setenv("MEETING_INBOX", str(inbox))
    calls = {"reg": [], "job": [], "req": []}

    class Reg:
        @staticmethod
        def register(path, **kw):
            calls["reg"].append(str(path))
            return {"id": "doc9"}

    class Jobs:
        @staticmethod
        def enqueue(kind, key, payload, **kw):
            calls["job"].append((kind, key, payload, kw))
            return {"id": "job9"}

    class Req:
        @staticmethod
        def add(body):
            calls["req"].append(body)
            return {"id": "r1", "summary": body["subject"], "due": body["due"]}

    mods = {"doc_registry": Reg, "claude_jobs": Jobs, "mail_requests": Req}
    monkeypatch.setattr(meeting_notes, "_sib", lambda name: mods[name])
    return meetings, inbox, calls


def fake_transcriber(path, model):
    return ([{"start": 0.0, "end": 3.2, "text": "다음 주까지 시험 성적서 정리"}, {"start": 65.0, "end": 70.0, "text": "배포는 금요일"}],
            {"duration": 72.0})


def test_run_writes_note_moves_audio_and_queues(tmp_path, monkeypatch):
    meetings, inbox, calls = _setup(tmp_path, monkeypatch)
    (inbox / "주간 회의.m4a").write_bytes(b"x")
    (inbox / "메모.txt").write_text("skip", encoding="utf-8")
    res = meeting_notes.run(transcriber=fake_transcriber)
    assert len(res["processed"]) == 1 and not res["errors"]
    note = res["processed"][0]["note"]
    text = open(note, encoding="utf-8").read()
    assert text.count("(작성)") == 9 and "- 회의명: 주간 회의" in text and "## 미결·확인 필요" in text and "[01:05] 배포는 금요일" in text and "길이 01:12" in text
    for heading in ("## 회의 개요", "## 요약", "## 안건별 논의", "## 결정 사항", "## 액션 아이템", "## 다음 일정", "## 전사"):
        assert heading in text
    assert text.index("## 다음 일정") < text.index("## 전사")
    assert (inbox / "done" / "주간 회의.m4a").exists() and not (inbox / "주간 회의.m4a").exists()
    assert calls["job"][0][0] == "meeting_notes" and calls["job"][0][3]["fallback_hours"] == 24 * 14
    assert json.loads((meetings / "last_run.json").read_text(encoding="utf-8"))["processed"][0]["doc_id"] == "doc9"
    assert not (meetings / ".running").exists()


def test_failed_audio_moves_aside(tmp_path, monkeypatch):
    meetings, inbox, calls = _setup(tmp_path, monkeypatch)
    (inbox / "broken.mp3").write_bytes(b"x")

    def boom(path, model):
        raise RuntimeError("decode error")

    res = meeting_notes.run(transcriber=boom)
    assert res["errors"][0]["audio"] == "broken.mp3" and (inbox / "failed" / "broken.mp3").exists()


def test_missing_whisper_keeps_audio(tmp_path, monkeypatch):
    meetings, inbox, calls = _setup(tmp_path, monkeypatch)
    (inbox / "a.wav").write_bytes(b"x")

    def missing(path, model):
        raise ImportError("No module named faster_whisper")

    meeting_notes.run(transcriber=missing)
    assert (inbox / "a.wav").exists()


def test_actions_only_mine_go_to_requests(tmp_path, monkeypatch):
    meetings, inbox, calls = _setup(tmp_path, monkeypatch)
    note = meetings / "2026-12-11-주간_회의.md"
    note.write_text("# 회의록 2026-12-11 주간 회의\n\n## 요약\n\n- 배포 일정 합의\n\n## 액션 아이템\n\n"
                    "- [김성수] 시험 성적서 정리 (마감 2026-12-18)\n- [박팀장] 고객 회신\n- [확인 필요] 장비 반납\n\n## 전사\n\n[00:00] ...\n",
                    encoding="utf-8")
    added = meeting_notes.add_actions(note)
    assert added == [{"id": "r1", "summary": "시험 성적서 정리", "due": "2026-12-18"}]
    body = calls["req"][0]
    assert body["source"] == "meeting" and body["mail_key"].startswith("meeting|") and body["sender"].startswith("회의록")
    assert meeting_notes.notes()[0]["actions"] == 3


def test_parse_actions_formats():
    text = "## 액션 아이템\n\n- 김성수: 보고서 작성 마감 2026-12-20\n- [ ] [나] 메일 확인\n- 없음\n\n## 전사\n"
    acts = meeting_notes.parse_actions(text)
    assert acts[0] == {"owner": "김성수", "text": "보고서 작성", "due": "2026-12-20"}
    assert acts[1]["owner"] == "나" and meeting_notes.is_mine(acts[1]["owner"]) and len(acts) == 2


def test_run_tells_phone_title_only(tmp_path, monkeypatch):
    meetings, inbox, calls = _setup(tmp_path, monkeypatch)
    sent = []

    class Portal:
        @staticmethod
        def portal_config():
            return {"enabled": True}

        @staticmethod
        def _post(cfg, path, payload):
            sent.append((path, payload["text"]))
            return {"ok": True}

    mods = {"doc_registry": type("R", (), {"register": staticmethod(lambda p, **kw: {"id": "d"})}),
            "claude_jobs": type("J", (), {"enqueue": staticmethod(lambda *a, **kw: {"id": "j"})}),
            "portal_sync": Portal}
    monkeypatch.setattr(meeting_notes, "_sib", lambda name: mods[name])
    (inbox / "회의_주간 회의_261214_1400.m4a").write_bytes(b"x")
    meeting_notes.run(transcriber=fake_transcriber)
    assert sent and sent[0][0] == "/api/pc/telegram/send" and "회의록을 만들었습니다" in sent[0][1] and "(1분 녹음)" in sent[0][1]
    assert "성적서" not in sent[0][1] and "배포는" not in sent[0][1]
