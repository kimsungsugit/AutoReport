from __future__ import annotations

import json
from datetime import date

import pytest

from workflow import llm_adapters
from workflow.llm_adapters import LLMAdapter, LLMBudgetExceeded, tokens_used_on


class FakeAdapter(LLMAdapter):
    calls = 0

    def generate(self, messages, *, temperature=0.3, max_tokens=100, timeout=10.0):
        FakeAdapter.calls += 1
        return {"output": "{}", "usage": {"prompt_tokens": 120, "completion_tokens": 30}}


class FailingAdapter(LLMAdapter):
    def generate(self, messages, *, temperature=0.3, max_tokens=100, timeout=10.0):
        raise ValueError("boom")


@pytest.fixture
def usage_log(tmp_path, monkeypatch):
    path = tmp_path / "llm_calls.jsonl"
    monkeypatch.setenv("LLM_USAGE_LOG", str(path))
    monkeypatch.setenv("NTFY_TOPIC", "")
    FakeAdapter.calls = 0
    return path


def test_successful_call_is_recorded(usage_log, monkeypatch):
    monkeypatch.setenv("LLM_DAILY_TOKEN_BUDGET", "0")
    FakeAdapter({"model": "fake-model"}).generate([{"role": "user", "content": "hello"}])
    records = [json.loads(line) for line in usage_log.read_text(encoding="utf-8").splitlines()]
    assert len(records) == 1
    assert records[0]["ok"] is True
    assert records[0]["model"] == "fake-model"
    assert records[0]["prompt_tokens"] == 120
    assert records[0]["completion_tokens"] == 30
    assert records[0]["input_chars"] == 5
    assert tokens_used_on(date.today(), usage_log) == 150


def test_failed_call_is_recorded_and_reraised(usage_log, monkeypatch):
    monkeypatch.setenv("LLM_DAILY_TOKEN_BUDGET", "0")
    with pytest.raises(ValueError):
        FailingAdapter({"model": "x"}).generate([{"role": "user", "content": "hi"}])
    record = json.loads(usage_log.read_text(encoding="utf-8").strip())
    assert record["ok"] is False
    assert "boom" in record["error"]


def test_budget_blocks_call_before_request(usage_log, monkeypatch):
    monkeypatch.setenv("LLM_DAILY_TOKEN_BUDGET", "200")
    adapter = FakeAdapter({"model": "x"})
    adapter.generate([{"role": "user", "content": "a"}])
    adapter.generate([{"role": "user", "content": "b"}])
    assert FakeAdapter.calls == 2
    with pytest.raises(LLMBudgetExceeded):
        adapter.generate([{"role": "user", "content": "c"}])
    assert FakeAdapter.calls == 2


def test_other_days_do_not_count(usage_log):
    usage_log.write_text(
        json.dumps({"date": "2000-01-01", "prompt_tokens": 999999, "completion_tokens": 1}) + "\n",
        encoding="utf-8",
    )
    assert tokens_used_on(date.today(), usage_log) == 0


def test_budget_default_and_invalid_values(monkeypatch):
    monkeypatch.delenv("LLM_DAILY_TOKEN_BUDGET", raising=False)
    assert llm_adapters.daily_token_budget() == llm_adapters.DEFAULT_DAILY_TOKEN_BUDGET
    monkeypatch.setenv("LLM_DAILY_TOKEN_BUDGET", "abc")
    assert llm_adapters.daily_token_budget() == llm_adapters.DEFAULT_DAILY_TOKEN_BUDGET
    monkeypatch.setenv("LLM_DAILY_TOKEN_BUDGET", "0")
    assert llm_adapters.daily_token_budget() == 0


def test_real_adapters_are_metered():
    for cls in (llm_adapters.GeminiAdapter, llm_adapters.OpenAIAdapter, llm_adapters.AnthropicAdapter):
        assert getattr(cls.generate, "_metered", False)
