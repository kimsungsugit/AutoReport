from __future__ import annotations

import pytest

from scripts import generate_periodic_reports as gpr


@pytest.fixture(autouse=True)
def reset_mode(monkeypatch):
    monkeypatch.delenv("AUTOREPORT_AI_MODE", raising=False)
    gpr._TEAM_ANALYSIS_CACHE.clear()
    yield
    gpr.set_ai_mode("summary")
    gpr._TEAM_ANALYSIS_CACHE.clear()


def test_default_mode_is_summary():
    assert gpr.set_ai_mode(None) == "summary"


def test_env_mode_and_invalid_value(monkeypatch):
    monkeypatch.setenv("AUTOREPORT_AI_MODE", "off")
    assert gpr.set_ai_mode(None) == "off"
    assert gpr.set_ai_mode("weird") == "summary"


def test_off_mode_never_calls_llm():
    gpr.set_ai_mode("off")
    assert gpr.llm_policy("daily", {"commit_count": 5}) == (False, False, "AI off 모드")


def test_summary_skips_without_commits():
    gpr.set_ai_mode("summary")
    use_sections, use_team, reason = gpr.llm_policy("daily", {"commit_count": 0})
    assert (use_sections, use_team) == (False, False)
    assert reason == "새 커밋 없음"


def test_summary_jira_uses_rules_for_sections():
    gpr.set_ai_mode("summary")
    use_sections, use_team, _ = gpr.llm_policy("jira", {"commit_count": 3})
    assert use_sections is False
    assert use_team is True


def test_full_mode_always_calls():
    gpr.set_ai_mode("full")
    assert gpr.llm_policy("daily", {"commit_count": 0})[:2] == (True, True)


def test_generate_document_without_commits_makes_no_llm_call(monkeypatch):
    gpr.set_ai_mode("summary")

    def explode(*args, **kwargs):
        raise AssertionError("LLM must not be called")

    monkeypatch.setattr(gpr, "ask_gemini_for_sections", explode)
    monkeypatch.setattr(gpr, "ask_gemini_for_team_analysis", explode)
    monkeypatch.setattr(gpr, "build_fallback_sections", lambda rt, p: {"title": "규칙 기반", "summary": []})
    monkeypatch.setattr(gpr, "build_fallback_ai_team_analysis", lambda p: {"structure": []})
    monkeypatch.setattr(gpr, "render_report_markdown", lambda rt, sections, p, mode: f"{mode}|{sections['_ai_skip_reason']}")
    text, mode, sections = gpr.generate_document("daily", {"commit_count": 0})
    assert mode == "rules"
    assert text == "rules|새 커밋 없음"
    assert sections["_ai_team_mode"] == "rules"


def test_team_analysis_is_reused_within_one_window(monkeypatch):
    gpr.set_ai_mode("summary")
    calls = {"team": 0}

    def fake_team(payload):
        calls["team"] += 1
        return {"structure": ["x"]}

    monkeypatch.setattr(gpr, "ask_gemini_for_sections", lambda rt, p: {"title": "t"})
    monkeypatch.setattr(gpr, "ask_gemini_for_team_analysis", fake_team)
    monkeypatch.setattr(gpr, "render_report_markdown", lambda *a: "md")
    payload = {"commit_count": 2, "repository": "r", "window_start": "2026-12-09", "window_end": "2026-12-09"}
    gpr.generate_document("daily", dict(payload))
    gpr.generate_document("plan", dict(payload))
    assert calls["team"] == 1


def test_compact_json_has_no_indentation():
    assert gpr.compact_json({"a": [1, 2], "b": "한글"}) == '{"a":[1,2],"b":"한글"}'
