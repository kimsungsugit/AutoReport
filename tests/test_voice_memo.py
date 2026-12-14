import json
from types import SimpleNamespace

from scripts import hub_chat, portal_sync, voice_memo


def test_normalize_spoken_times_and_dates():
    n = voice_memo.normalize_spoken
    assert n("내일 오후 두 시에 그린코어 방문.") == "내일 오후 2시에 그린코어 방문"
    assert n("일정 십이월 십오일 열한 시 삼십 분 본사 미팅") == "12월 15일 11시 30분 본사 미팅"
    assert n("모레 아홉 시 반 서울역 약속 잡아 줘!") == "모레 9시 반 서울역 약속 잡아 줘"
    assert n("오늘 회의 끝났고 다음 주에 다시 보기로 함.") == "오늘 회의 끝났고 다음 주에 다시 보기로 함"


def test_classify_voice_text():
    assert voice_memo.classify("내일 오후 두 시에 그린코어 방문.")["visit"].endswith("14:00 그린코어")
    assert voice_memo.classify("일정 십이월 십오일 열한 시 삼십 분 본사 미팅")["visit"].startswith("일정: 12/15 11:30 본사")
    assert voice_memo.classify("할 일, 견적서 보내기.") == {"kind": "todo", "text": "견적서 보내기"}
    assert voice_memo.classify("고객이 다음 주에 연락 준다고 함")["kind"] == "memo"
    assert voice_memo.classify("  ")["kind"] == "empty"


def _run(monkeypatch, tmp_path, transcript, fail=None):
    monkeypatch.setattr(voice_memo, "VOICE_DIR", tmp_path / "voice")
    monkeypatch.setattr(voice_memo, "VOICE_LOG", tmp_path / "voice" / "voice.jsonl")
    posts, visits, todos, memos = [], [], [], []
    monkeypatch.setattr(hub_chat, "visit_api", lambda action, **p: visits.append((action, p)) or {"ok": True})
    monkeypatch.setattr(voice_memo, "_sib", lambda name: {
        "hub_chat": hub_chat,
        "mail_requests": SimpleNamespace(add=lambda rec: todos.append(rec)),
        "hub_routes": SimpleNamespace(record_activity=lambda rec: memos.append(rec)),
    }[name])
    seen = {}

    def transcriber(path):
        seen["exists"] = path.exists() and path.read_bytes() == b"OggS"
        if fail:
            raise RuntimeError(fail)
        return transcript

    res = voice_memo.process({"url": "u", "pc_secret": "p"}, {"id": "abc123", "file_id": "F", "at": "2026-12-13T03:00:00Z"},
                             lambda cfg, path, payload: posts.append((path, payload["text"])) or {"ok": True},
                             download=lambda cfg, fid: b"OggS", transcriber=transcriber)
    return res, posts, visits, todos, memos, seen


def test_voice_visit_goes_to_portal_with_buttons(monkeypatch, tmp_path):
    res, posts, visits, todos, memos, seen = _run(monkeypatch, tmp_path, "내일 오후 두 시에 그린코어 방문.")
    assert res["ok"] and res["kind"] == "visit" and seen["exists"]
    assert visits[0][0] == "add" and visits[0][1]["notify"] is True and visits[0][1]["text"].endswith("14:00 그린코어")
    assert posts[0][1].startswith("받아 적음: 내일 오후 두 시에") and len(posts) == 1
    assert not (tmp_path / "voice" / "abc123.oga").exists()
    log = [json.loads(line) for line in (tmp_path / "voice" / "voice.jsonl").read_text(encoding="utf-8").splitlines()]
    assert log[0]["kind"] == "visit" and "file_id" not in log[0]


def test_voice_todo_and_memo(monkeypatch, tmp_path):
    _, posts, _, todos, _, _ = _run(monkeypatch, tmp_path, "할 일 견적서 보내기")
    assert todos[0]["subject"] == "견적서 보내기" and todos[0]["mail_key"] == "tgv|abc123" and "승인 대기" in posts[-1][1]
    _, posts, _, _, memos, _ = _run(monkeypatch, tmp_path, "고객이 다음 주에 연락 준다고 함")
    assert memos[0]["summary"] == "텔레그램 음성 메모" and memos[0]["dedup"] == "voice|abc123" and "메모로" in posts[-1][1]


def test_voice_transcribe_failure_reported(monkeypatch, tmp_path):
    res, posts, visits, *_ = _run(monkeypatch, tmp_path, "", fail="faster-whisper 없음")
    assert res["ok"] is False and visits == [] and "받아 적지 못했습니다" in posts[0][1]
    assert not (tmp_path / "voice" / "abc123.oga").exists()


def test_transcribe_file_parses_last_json_line(monkeypatch, tmp_path):
    monkeypatch.setattr(voice_memo, "_sib", lambda name: SimpleNamespace(win_python=lambda: "py.exe"))
    out = SimpleNamespace(returncode=0, stdout="loading\n{\"text\": \"안녕하세요\", \"duration\": 2}\n", stderr="")
    seen = {}
    assert voice_memo.transcribe_file(tmp_path / "a.oga", runner=lambda cmd, **kw: seen.update(cmd=cmd, env=kw["env"]) or out) == "안녕하세요"
    assert seen["cmd"][0] == "py.exe" and seen["cmd"][2:] == ["transcribe", str(tmp_path / "a.oga")] and seen["env"]["PYTHONUTF8"] == "1"


def test_take_phone_items_starts_voice(monkeypatch):
    started = []
    monkeypatch.setattr(portal_sync, "_sib", lambda name: SimpleNamespace(start=lambda cfg, item, post: started.append(item["file_id"])) if name == "voice_memo" else None)
    monkeypatch.setattr(portal_sync, "_hub", lambda: SimpleNamespace(record_activity=lambda rec: None, start_refresh=lambda: None))
    taken = []
    counts = portal_sync.take_phone_items({}, {"inbox": [{"id": "v1", "kind": "voice", "text": "", "file_id": "F1"}]},
                                          lambda cfg, path, payload: taken.extend(payload["ids"]) or {})
    assert started == ["F1"] and counts["voices"] == 1 and taken == ["v1"]
