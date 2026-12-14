import json
from datetime import datetime, timedelta

from scripts import claude_jobs, llm_models, mail_requests


def test_models_split_basic_and_reasoning(monkeypatch):
    monkeypatch.delenv("LLM_GEMINI_BASIC_MODEL", raising=False)
    monkeypatch.delenv("LLM_GEMINI_REASONING_MODEL", raising=False)
    monkeypatch.delenv("LLM_GEMINI_PREFERRED_SUBSTRING", raising=False)
    assert llm_models.model_for("basic") == "gemini-3.5-flash-lite"
    assert llm_models.model_for("reasoning") == "gemini-4-hydrogen"
    monkeypatch.setenv("LLM_GEMINI_PREFERRED_SUBSTRING", "gemini-3")
    assert llm_models.model_for("basic") == "gemini-3.5-flash-lite"
    monkeypatch.setenv("LLM_GEMINI_PREFERRED_SUBSTRING", "gemini-3.5-flash")
    assert llm_models.model_for("basic") == "gemini-3.5-flash"
    monkeypatch.delenv("LLM_GEMINI_PREFERRED_SUBSTRING", raising=False)
    monkeypatch.setenv("LLM_GEMINI_REASONING_MODEL", "x-model")
    assert llm_models.model_for("reasoning") == "x-model"
    monkeypatch.setattr(llm_models, "REPO_ROOT", llm_models.REPO_ROOT)
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    cfg = llm_models.gemini_config("reasoning")
    assert cfg is None or cfg["model"] == "x-model"


def _jobs_env(tmp_path, monkeypatch):
    monkeypatch.setattr(claude_jobs, "JOBS_DIR", tmp_path)
    monkeypatch.setattr(claude_jobs, "QUEUE_JSON", tmp_path / "queue.json")
    monkeypatch.setattr(claude_jobs, "SEEN_JSON", tmp_path / "claude_seen.json")
    monkeypatch.setenv("AUTOREPORT_AI_MODE", "summary")
    monkeypatch.setattr(claude_jobs, "_register", lambda path, note: None)


def _due(job):
    jobs = claude_jobs.load()
    for j in jobs:
        if j["id"] == job["id"]:
            j["fallback_at"] = (datetime.now() - timedelta(minutes=1)).isoformat()
    claude_jobs._save(jobs)


def test_fallback_uses_reasoning_model_only_for_overdue_jobs(tmp_path, monkeypatch):
    _jobs_env(tmp_path, monkeypatch)
    calls = []

    def fake_generate(kind, prompt, **kw):
        calls.append((kind, prompt))
        if "회신" in prompt:
            return "# 회신\n완료했습니다."
        if "JSON" in prompt:
            return '{"request": true, "summary": "자산 조사 회신", "due": "2026-12-20"}'
        return "# 결과\n정리했습니다."

    monkeypatch.setattr(llm_models, "generate", fake_generate)
    triaged = {}
    monkeypatch.setattr(mail_requests, "triage", lambda key, req, summary="", due="": triaged.update(key=key, req=req, summary=summary, due=due))
    reply = tmp_path / "APPL-1.md"
    reply.write_text("# 회신 초안\n(작성)\n", encoding="utf-8")
    out = tmp_path / "res" / "chat.md"
    j1 = claude_jobs.enqueue("reply_draft", "APPL-1", {"path": str(reply)})
    j2 = claude_jobs.enqueue("mail_triage", "req1", {"subject": "협조 요청", "sender": "총무팀", "excerpt": "본문 비밀"})
    j3 = claude_jobs.enqueue("chat_request", "chat-1", {"request": "이번 주 정리", "path": str(out)})
    claude_jobs.enqueue("polish_draft", "APPL-2", {"path": str(tmp_path / "none.md")})  # 아직 기한 전
    for j in (j1, j2, j3):
        _due(j)
    done = claude_jobs.run_fallback()
    assert sorted(done) == sorted([j1["id"], j2["id"], j3["id"]])
    assert all(kind == "reasoning" for kind, _ in calls) and len(calls) == 3
    assert not any("본문 비밀" in p for _, p in calls)  # 메일 발췌는 보내지 않는다
    assert reply.read_text(encoding="utf-8").startswith("# 회신") and out.read_text(encoding="utf-8").startswith("# 결과")
    assert triaged == {"key": "req1", "req": True, "summary": "자산 조사 회신", "due": "2026-12-20"}
    statuses = {j["kind"]: (j["status"], j.get("done_by")) for j in claude_jobs.load()}
    assert statuses["reply_draft"] == ("done", "gemini") and statuses["polish_draft"][0] == "pending"


def test_fallback_off_mode_calls_nothing(tmp_path, monkeypatch):
    _jobs_env(tmp_path, monkeypatch)
    monkeypatch.setenv("AUTOREPORT_AI_MODE", "off")
    monkeypatch.setattr(llm_models, "generate", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no call")))
    _due(claude_jobs.enqueue("chat_request", "c", {"request": "x", "path": str(tmp_path / "o.md")}))
    assert claude_jobs.run_fallback() == []


def test_fallback_waits_for_claude_when_claude_ran_recently(tmp_path, monkeypatch):
    _jobs_env(tmp_path, monkeypatch)
    monkeypatch.setattr(llm_models, "generate", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no Gemini while Claude is active")))
    claude_jobs.mark_seen()
    job = claude_jobs.enqueue("chat_request", "c2", {"request": "x", "path": str(tmp_path / "o.md")})
    _due(job)
    assert claude_jobs.claude_active() and claude_jobs.run_fallback() == []
    saved = next(j for j in claude_jobs.load() if j["id"] == job["id"])
    assert saved["status"] == "pending" and saved["fallback_at"] > datetime.now().isoformat()
    claude_jobs.mark_seen(datetime.now() - timedelta(hours=40))
    assert not claude_jobs.claude_active()

