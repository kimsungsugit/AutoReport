from scripts import portal_sync


def test_answer_questions_posts_and_logs(tmp_path, monkeypatch):
    monkeypatch.setattr(portal_sync, "QUESTION_LOG", tmp_path / "q.jsonl")
    posts = []
    n = portal_sync.answer_questions({"url": "x"}, [{"id": "abc123abc123", "q": "오늘 할 일"}, {"id": "", "q": "skip"}],
                                     lambda cfg, path, body: posts.append((path, body)) or {"ok": True},
                                     reply=lambda text: {"text": f"답: {text}"})
    assert n == 1 and posts == [("/api/pc/answers", {"answers": [{"id": "abc123abc123", "text": "답: 오늘 할 일"}]})]
    assert "오늘 할 일" in (tmp_path / "q.jsonl").read_text(encoding="utf-8")
    assert portal_sync.answer_questions({}, [], lambda *a: None) == 0
