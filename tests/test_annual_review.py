from collections import Counter
from datetime import date

from scripts import annual_review


def test_markdown_has_monthly_table_and_placeholders():
    done = [{"key": "APPL-1", "summary": "배포", "resolved": "2026-03-04", "type": "작업"},
            {"key": "APPL-2", "summary": "시험", "resolved": "2026-03-20", "type": "작업"}]
    commits = {"AutoReport": Counter({"2026-03": 5, "2026-12": 2}), "CyberSecurity": Counter({"2026-10": 30})}
    text = annual_review.build_markdown(2026, done, "", commits, {"used_days": 10.5, "total_days": 16.5, "remaining_days": 6, "trip_count": 3}, 4, date(2026, 12, 11))
    assert text.startswith("# 2026년 업무 성과 정리") and "## 요약\n\n(작성)" in text
    assert "| 3월 | 2 | 5 | 0 |" in text and "| 12월 | 0 | 2 | 0 |" in text
    assert "합계: 끝낸 Jira 작업 2건, 커밋 AutoReport 7건, CyberSecurity 30건" in text
    assert "- 2026-03-20 APPL-2 시험" in text and "가장 많은 달 10월(30건)" in text
    assert "연차 10.5일 사용 (총 16.5일, 남은 6일), 출장 3회" in text


def test_build_writes_file_registers_and_queues(tmp_path, monkeypatch):
    monkeypatch.setattr(annual_review, "REVIEW_DIR", tmp_path)
    monkeypatch.setattr(annual_review, "WEEKLY_DIR", tmp_path / "weekly")
    monkeypatch.setattr(annual_review, "jira_done", lambda year: ([], "Jira 조회 실패: URLError"))
    monkeypatch.setattr(annual_review, "monthly_commits", lambda year: {"AutoReport": Counter({"2026-12": 1})})
    calls = {}

    class Reg:
        @staticmethod
        def register(path, **kw):
            calls["reg"] = (str(path), kw)
            return {"id": "doc1"}

    class Jobs:
        @staticmethod
        def enqueue(kind, key, payload, **kw):
            calls["job"] = (kind, key, payload)
            return {"id": "job1"}

    class Leave:
        @staticmethod
        def summary(year):
            return {"used_days": 1}

    mods = {"doc_registry": Reg, "claude_jobs": Jobs, "leave_ledger": Leave}
    monkeypatch.setattr(annual_review, "_sib", lambda name: mods[name])
    res = annual_review.build(2026, date(2026, 12, 11))
    assert res["doc_id"] == "doc1" and res["job"] == "job1" and res["jira_note"].startswith("Jira 조회 실패")
    assert calls["job"][0] == "polish_draft" and calls["job"][1] == "review-2026"
    assert (tmp_path / "2026-성과정리.md").read_text(encoding="utf-8").count("(작성)") == 1
