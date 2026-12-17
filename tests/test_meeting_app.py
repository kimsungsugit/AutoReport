import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from scripts import file_view, meeting_notes  # noqa: E402

NOTE = """# 회의록 2026-12-18 EOL 설계 검토

녹음 2026-12-18 14:02, 길이 00:41:10, 자동 전사(faster-whisper small). 이름·숫자는 녹음을 듣고 확인하세요.

## 회의 개요

- 일시: 2026-12-18 14:02 (00:41:10)
- 회의명: EOL 설계 검토
- 장소: 2층 회의실
- 참석자: 김성수, 민동을
- 목적: 설계서 검토

## 요약

- 체크섬은 정상품 값으로 비교한다.

## 안건별 논의

(작성)

## 결정 사항

- 생산 카운트 시작 번호 10000

## 액션 아이템

- [김성수] 작업파일 정리 (마감 2026-12-21)

## 다음 일정

(작성)

## 전사

[00:00] 시작합니다
"""


def test_listing_reads_sections_and_audio(tmp_path, monkeypatch):
    monkeypatch.setattr(meeting_notes, "MEETINGS_DIR", tmp_path)
    monkeypatch.setenv("MEETING_INBOX", str(tmp_path / "inbox"))
    (tmp_path / "2026-12-18-EOL_설계_검토.md").write_text(NOTE, encoding="utf-8")
    (tmp_path / "inbox" / "done").mkdir(parents=True)
    (tmp_path / "inbox" / "done" / "EOL 설계 검토.m4a").write_bytes(b"\0" * 10)
    rows = meeting_notes.listing()
    assert len(rows) == 1
    m = rows[0]
    assert m["title"] == "EOL 설계 검토" and m["place"] == "2층 회의실" and m["attendees"] == "김성수, 민동을"
    assert m["recorded"] == "2026-12-18 14:02" and m["length"] == "00:41:10" and m["filled"]
    assert "정상품" in m["summary"] and "10000" in m["decisions"] and m["next"] == ""
    assert m["actions"][0]["owner"] == "김성수" and m["audio"] == {"name": "EOL 설계 검토.m4a", "size": 10}
    assert "시작합니다" not in json.dumps(m, ensure_ascii=False)
    note, audio = meeting_notes.find(m["id"])
    assert note.name.endswith(".md") and audio.name == "EOL 설계 검토.m4a"
    assert meeting_notes.find("zzz") == (None, None)


def test_file_view_meeting_ids(tmp_path, monkeypatch):
    monkeypatch.setattr(meeting_notes, "MEETINGS_DIR", tmp_path)
    monkeypatch.setenv("MEETING_INBOX", str(tmp_path / "inbox"))
    (tmp_path / "2026-12-18-x.md").write_text(NOTE, encoding="utf-8")
    mid = meeting_notes.listing()[0]["id"]
    monkeypatch.setattr(file_view, "_sib", lambda name: meeting_notes if name == "meeting_notes" else __import__("scripts." + name, fromlist=["x"]))
    info = file_view.resolve("m-" + mid)
    assert info["where"] == "회의록" and info["path"].endswith(".md") and info["audio"] == ""
    page = file_view.render_page(info, None, NOTE)
    assert "회의록 2026-12-18 EOL 설계 검토" in page and "글자만" not in page and "체크섬" in page
    sent = []

    class W:
        @staticmethod
        def notify(title, message, buttons=None):
            sent.append(title)
    monkeypatch.setattr(file_view, "_sib", lambda name: {"meeting_notes": meeting_notes, "prep_work": W}.get(name) or __import__("scripts." + name, fromlist=["x"]))
    res = file_view.handle_phone({"id": "m-" + mid, "act": "audio"}, {}, lambda *a, **k: {"ok": True})
    assert not res["ok"] and sent == ["녹음 파일이 없습니다"]


def test_clean_title_and_start_time(tmp_path):
    assert meeting_notes.clean_title("회의_주간 회의_261217_1430") == "주간 회의"
    assert meeting_notes.clean_title("회의_녹음 시험_261214_1017-1765") == "녹음 시험"
    assert meeting_notes.clean_title("테스트 회의") == "테스트 회의"
    f = tmp_path / "회의_설계 검토_261217_0905.m4a"
    f.write_bytes(b"x")
    assert meeting_notes.started_at(f).strftime("%Y-%m-%d %H:%M") == "2026-12-17 09:05"
    text = meeting_notes.note_text("2026-12-17 설계 검토", "2026-12-17 09:05", [], {"duration": 60}, "small", "설계 검토")
    assert "- 회의명: 설계 검토" in text and meeting_notes.note_text("t", "r", [], {}, "small", "회의").count("- 회의명: (작성)") == 1


def test_set_title_updates_note_list_and_keeps_audio(tmp_path, monkeypatch):
    monkeypatch.setattr(meeting_notes, "MEETINGS_DIR", tmp_path)
    monkeypatch.setenv("MEETING_INBOX", str(tmp_path / "inbox"))
    note = tmp_path / "2026-12-18-EOL_설계_검토.md"
    note.write_text(NOTE.replace("- 회의명: EOL 설계 검토", "- 회의명: (작성)"), encoding="utf-8")
    (tmp_path / "inbox" / "done").mkdir(parents=True)
    (tmp_path / "inbox" / "done" / "EOL 설계 검토.m4a").write_bytes(b"\0" * 10)
    registered = []
    monkeypatch.setattr(meeting_notes, "_sib", lambda name: type("R", (), {"register": staticmethod(lambda *a, **k: registered.append(k))}))
    mid = meeting_notes.listing()[0]["id"]
    assert not meeting_notes.set_title(mid, "  ")["ok"]
    res = meeting_notes.set_title(mid, " 협력사\n긴급   회의 ")
    assert res == {"ok": True, "id": mid, "title": "협력사 긴급 회의"}
    text = note.read_text(encoding="utf-8")
    assert text.startswith("# 회의록 2026-12-18 협력사 긴급 회의\n") and "- 회의명: 협력사 긴급 회의" in text
    m = meeting_notes.listing()[0]
    assert m["title"] == "협력사 긴급 회의" and m["audio"]["name"] == "EOL 설계 검토.m4a"
    assert registered and registered[0]["title"] == "회의록 2026-12-18 협력사 긴급 회의"
    assert not meeting_notes.set_title("ffffffffffff", "x")["ok"]


def test_pc_recording_chunks_to_inbox(tmp_path, monkeypatch):
    monkeypatch.setattr(meeting_notes, "MEETINGS_DIR", tmp_path)
    monkeypatch.setenv("MEETING_INBOX", str(tmp_path / "inbox"))
    start = meeting_notes.rec_start("협력사/긴급 회의")
    rid = start["id"]
    assert start["ok"] and len(rid) == 12
    assert meeting_notes.rec_chunk(rid, 0, b"a" * 3000) == {"ok": True, "seq": 1, "bytes": 3000}
    assert meeting_notes.rec_chunk(rid, 0, b"a" * 3000)["ok"]
    assert not meeting_notes.rec_chunk(rid, 5, b"b")["ok"]
    assert meeting_notes.rec_chunk(rid, 1, b"b" * 100)["seq"] == 2
    assert not meeting_notes.rec_chunk("../../x", 0, b"")["ok"]
    done = meeting_notes.rec_finish(rid)
    assert done["ok"] and done["file"].startswith("회의_협력사 긴급 회의_") and done["file"].endswith(".webm")
    saved = tmp_path / "inbox" / done["file"]
    assert saved.read_bytes() == b"a" * 3000 + b"b" * 100
    assert meeting_notes.clean_title(saved.stem) == "협력사 긴급 회의"
    assert not meeting_notes.rec_finish(rid)["ok"]
    short = meeting_notes.rec_start("")["id"]
    meeting_notes.rec_chunk(short, 0, b"x" * 10)
    assert not meeting_notes.rec_finish(short)["ok"] and (tmp_path / "to_delete" / f"{short}.part").exists()


def test_stale_recording_is_recovered(tmp_path, monkeypatch):
    import os
    import time
    monkeypatch.setattr(meeting_notes, "MEETINGS_DIR", tmp_path)
    monkeypatch.setenv("MEETING_INBOX", str(tmp_path / "inbox"))
    rid = meeting_notes.rec_start("두고 간 녹음")["id"]
    meeting_notes.rec_chunk(rid, 0, b"z" * 4000)
    part = tmp_path / "recording" / f"{rid}.part"
    old = time.time() - 20 * 60
    os.utime(part, (old, old))
    assert [f for f in meeting_notes.rec_recover() if f.startswith("회의_두고 간 녹음_")]
    assert not part.exists()


def test_set_info_overview_lines_and_omit(tmp_path, monkeypatch):
    monkeypatch.setattr(meeting_notes, "MEETINGS_DIR", tmp_path)
    monkeypatch.setenv("MEETING_INBOX", str(tmp_path / "inbox"))
    monkeypatch.setattr(meeting_notes, "_sib", lambda name: type("R", (), {"register": staticmethod(lambda *a, **k: None)}))
    note = tmp_path / "2026-12-18-x.md"
    note.write_text(meeting_notes.note_text("2026-12-18 x", "2026-12-18 14:00", [], {"duration": 600}, "t", "x"), encoding="utf-8")
    mid = meeting_notes.listing()[0]["id"]
    assert not meeting_notes.set_info(mid, {})["ok"] and not meeting_notes.set_info(mid, {"title": ""})["ok"]
    res = meeting_notes.set_info(mid, {"place": " 2층 회의실 ", "attendees": "", "purpose": "납기 협의"})
    assert res["ok"] and res["place"] == "2층 회의실" and res["attendees"] == ""
    text = note.read_text(encoding="utf-8")
    assert "- 장소: 2층 회의실" in text and "- 참석자:" not in text and "- 목적: 납기 협의" in text and "- 일시: 2026-12-18 14:00 ~ 14:10" in text
    m = meeting_notes.listing()[0]
    assert (m["place"], m["attendees"], m["purpose"]) == ("2층 회의실", "", "납기 협의") and m["edited"] == ["attendees", "place", "purpose"]
    meeting_notes.set_info(mid, {"attendees": "김성수, 박 과장"})
    lines = note.read_text(encoding="utf-8").split("\n")
    order = [ln.split(":")[0] for ln in lines if ln.startswith("- ") and ":" in ln][:6]
    assert order == ["- 일시", "- 회의명", "- 장소", "- 참석자", "- 목적", "- 작성"]


def test_note_text_template_with_meta():
    text = meeting_notes.note_text("2026-12-18 주간 회의", "2026-12-18 09:00", [], {"duration": 3600}, "large-v3-turbo", "주간 회의",
                                   {"place": "", "attendees": "김성수"})
    assert "- 장소:" not in text and "- 참석자: 김성수" in text and "- 목적: (작성)" in text and "- 일시: 2026-12-18 09:00 ~ 10:00 (1:00:00)" in text
    for sec in ("요약", "안건별 논의", "결정 사항", "액션 아이템", "미결·확인 필요", "다음 일정", "전사"):
        assert f"## {sec}\n" in text


def test_pending_info_and_sidecar(tmp_path, monkeypatch):
    monkeypatch.setattr(meeting_notes, "MEETINGS_DIR", tmp_path)
    monkeypatch.setenv("MEETING_INBOX", str(tmp_path / "inbox"))
    meeting_notes.add_pending({"title": "긴급 회의", "place": "화상", "attendees": "김성수, 박 과장"}, "2026-12-18")
    audio = tmp_path / "회의_긴급 회의_261218_1500.m4a"
    audio.write_bytes(b"x")
    assert meeting_notes.take_info(audio, "다른 회의", "2026-12-18") == {}
    assert meeting_notes.take_info(audio, "긴급  회의", "2026-12-18") == {"title": "긴급 회의", "place": "화상", "attendees": "김성수, 박 과장"}
    assert meeting_notes.take_info(audio, "긴급 회의", "2026-12-18") == {}
    rid = meeting_notes.rec_start("현장 점검", {"place": "2공장", "purpose": ""})["id"]
    meeting_notes.rec_chunk(rid, 0, b"q" * 5000)
    done = meeting_notes.rec_finish(rid)
    saved = tmp_path / "inbox" / done["file"]
    side = json.loads(saved.with_name(saved.name + ".json").read_text(encoding="utf-8"))
    assert side == {"place": "2공장", "purpose": "", "title": "현장 점검"}
    assert meeting_notes.take_info(saved, "현장 점검", "2026-12-18") == side
    assert meeting_notes.pending_audio() == [saved]


def test_process_file_uses_info_and_prompt(tmp_path, monkeypatch):
    monkeypatch.setattr(meeting_notes, "MEETINGS_DIR", tmp_path)
    monkeypatch.setenv("MEETING_INBOX", str(tmp_path / "inbox"))
    monkeypatch.setattr(meeting_notes, "_sib", lambda name: (_ for _ in ()).throw(ImportError(name)))
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    audio = inbox / "회의_현장 점검_261218_1000.webm"
    audio.write_bytes(b"x")
    audio.with_name(audio.name + ".json").write_text(json.dumps({"title": "2공장 현장 점검", "place": "2공장", "attendees": ""}), encoding="utf-8")
    seen = {}

    def fake(path, model, prompt="", hotwords=""):
        seen["prompt"], seen["hot"] = prompt, hotwords
        return [{"start": 1.0, "end": 2.0, "text": "점검을 시작합니다"}], {"duration": 120}
    monkeypatch.setattr(meeting_notes, "transcribe", fake)
    res = meeting_notes.process_file(audio, transcriber=meeting_notes.transcribe, enqueue=False)
    text = open(res["note"], encoding="utf-8").read()
    assert "회의명: 2공장 현장 점검" in seen["prompt"] and "체크섬" in seen["hot"] and len(seen["hot"]) <= meeting_notes.PROMPT_MAX
    assert text.startswith("# 회의록 2026-12-18 2공장 현장 점검") and "- 장소: 2공장" in text and "- 참석자:" not in text
    assert (inbox / "done" / (audio.name + ".json")).exists() and not audio.with_name(audio.name + ".json").exists()
    m = meeting_notes.listing()[0]
    assert m["title"] == "2공장 현장 점검" and m["place"] == "2공장" and m["recorded"] == "2026-12-18 10:00"


def test_clean_segments_drops_hallucinations_and_repeats():
    segs = [{"start": i, "end": i + 1, "text": t} for i, t in enumerate(
        ["회의를 시작합니다", "시청해주셔서 감사합니다.", "네", "네", "네", "네", "다음 안건입니다", "구독과 좋아요 부탁드립니다"])]
    out = [s["text"] for s in meeting_notes.clean_segments(segs)]
    assert out == ["회의를 시작합니다", "네", "네", "다음 안건입니다"]
    p = meeting_notes.whisper_prompt("EOL 설계 검토", {"attendees": "김성수"})
    assert p == "회의 녹음입니다. 회의명: EOL 설계 검토. 참석자: 김성수."
    assert meeting_notes.whisper_prompt("회의") == "회의 녹음입니다."
