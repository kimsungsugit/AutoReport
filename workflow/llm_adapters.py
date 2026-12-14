from __future__ import annotations

import functools
import inspect
import json
import os
import time
from datetime import date, datetime
from pathlib import Path
from socket import timeout as socket_timeout
from abc import ABC, abstractmethod
from typing import Any
from urllib.error import HTTPError, URLError


DEFAULT_DAILY_TOKEN_BUDGET = 400_000


class LLMBudgetExceeded(RuntimeError):
    """Raised before a call when today's metered tokens already reached the budget."""


def usage_log_path() -> Path:
    override = os.environ.get("LLM_USAGE_LOG", "").strip()
    if override:
        return Path(override)
    return Path(__file__).resolve().parents[1] / "reports" / "usage" / "llm_calls.jsonl"


def daily_token_budget() -> int:
    raw = os.environ.get("LLM_DAILY_TOKEN_BUDGET", "").strip()
    if not raw:
        return DEFAULT_DAILY_TOKEN_BUDGET
    try:
        return max(0, int(raw))
    except ValueError:
        return DEFAULT_DAILY_TOKEN_BUDGET


def tokens_used_on(day: date | None = None, path: Path | None = None) -> int:
    day_key = (day or date.today()).isoformat()
    log_path = path or usage_log_path()
    if not log_path.exists():
        return 0
    total = 0
    with log_path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if record.get("date") != day_key:
                continue
            total += int(record.get("prompt_tokens") or 0) + int(record.get("completion_tokens") or 0)
    return total


def budget_remaining(day: date | None = None) -> int | None:
    budget = daily_token_budget()
    if budget <= 0:
        return None
    return budget - tokens_used_on(day)


def _caller_name() -> str:
    explicit = os.environ.get("AUTOREPORT_LLM_CALLER", "").strip()
    if explicit:
        return explicit
    for frame in inspect.stack()[2:8]:
        module = Path(frame.filename).stem
        if module not in {"llm_adapters", "functools"}:
            return f"{module}.{frame.function}"
    return "unknown"


def record_llm_call(record: dict[str, Any]) -> None:
    log_path = usage_log_path()
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _notify_budget_exceeded(used: int, budget: int) -> None:
    marker = usage_log_path().parent / f".budget-alert-{date.today().isoformat()}"
    if marker.exists():
        return
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(str(used), encoding="utf-8")
    except OSError:
        return
    try:
        import sys

        scripts_dir = Path(__file__).resolve().parents[1] / "scripts"
        if str(scripts_dir) not in sys.path:
            sys.path.insert(0, str(scripts_dir))
        from notify import send_notification

        send_notification(
            title="AutoReport LLM 예산 초과",
            message=f"오늘 사용 {used:,} / 예산 {budget:,} 토큰. AI 단계는 규칙 기반으로 대체됩니다.",
            priority=4,
            tags=["warning"],
        )
    except Exception:
        pass


def _metered(generate):
    @functools.wraps(generate)
    def wrapper(self, messages, *args, **kwargs):
        budget = daily_token_budget()
        if budget > 0:
            used = tokens_used_on()
            if used >= budget:
                _notify_budget_exceeded(used, budget)
                raise LLMBudgetExceeded(f"daily LLM token budget reached ({used}/{budget})")
        started = time.monotonic()
        base = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "date": date.today().isoformat(),
            "provider": type(self).__name__,
            "model": self.model,
            "caller": _caller_name(),
            "input_chars": sum(len(str(m.get("content", ""))) for m in messages or []),
        }
        try:
            result = generate(self, messages, *args, **kwargs)
        except Exception as exc:
            record_llm_call({**base, "ok": False, "prompt_tokens": 0, "completion_tokens": 0,
                             "duration_ms": int((time.monotonic() - started) * 1000),
                             "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
            raise
        usage = (result or {}).get("usage") or {}
        record_llm_call({**base, "ok": True,
                         "prompt_tokens": int(usage.get("prompt_tokens") or 0),
                         "completion_tokens": int(usage.get("completion_tokens") or 0),
                         "duration_ms": int((time.monotonic() - started) * 1000)})
        return result

    wrapper._metered = True
    return wrapper


class LLMAdapter(ABC):
    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        generate = cls.__dict__.get("generate")
        if generate is not None and not getattr(generate, "__isabstractmethod__", False) \
                and not getattr(generate, "_metered", False):
            cls.generate = _metered(generate)

    def __init__(self, config: dict[str, Any]):
        self.config = config
        self.model = str(config.get("model") or "")
        self.api_key = str(config.get("api_key") or "")
        self.retries = max(1, int(config.get("retries") or 1))
        self.retry_base_delay = float(config.get("retry_base_delay_sec") or 2.0)
        self.retry_max_delay = float(config.get("retry_max_delay_sec") or 20.0)

    @abstractmethod
    def generate(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.3,
        max_tokens: int = 65536,
        timeout: float = 300.0,
    ) -> dict[str, Any]:
        raise NotImplementedError

    def _should_retry(self, exc: Exception) -> bool:
        if isinstance(exc, (TimeoutError, socket_timeout, ConnectionError, URLError)):
            return True
        if isinstance(exc, HTTPError):
            return exc.code == 429 or exc.code >= 500
        status_code = getattr(exc, "status_code", None)
        if isinstance(status_code, int):
            return status_code == 429 or status_code >= 500
        response = getattr(exc, "response", None)
        if response is not None:
            resp_status = getattr(response, "status_code", None)
            if isinstance(resp_status, int):
                return resp_status == 429 or resp_status >= 500
        text = str(exc).lower()
        retry_markers = ("timeout", "temporar", "rate limit", "429", "connection reset", "service unavailable", "internal error", "bad gateway", "gateway timeout")
        return any(marker in text for marker in retry_markers)

    def _retry_delay(self, attempt_index: int) -> float:
        return min(self.retry_max_delay, self.retry_base_delay * (2 ** attempt_index))

    def _run_with_retries(self, func):
        last_exc: Exception | None = None
        for attempt in range(self.retries):
            try:
                return func()
            except Exception as exc:
                last_exc = exc
                if attempt >= self.retries - 1 or not self._should_retry(exc):
                    raise
                time.sleep(self._retry_delay(attempt))
        if last_exc is not None:
            raise last_exc
        raise RuntimeError("LLM request failed without exception")


class GeminiAdapter(LLMAdapter):
    def generate(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.3,
        max_tokens: int = 65536,
        timeout: float = 300.0,
    ) -> dict[str, Any]:
        from google import genai as genai_new
        from google.genai import types as genai_types

        api_key = self.api_key or os.environ.get("GOOGLE_API_KEY", "")
        if not api_key:
            raise ValueError("Google API key not configured")

        contents = []
        system_instruction = None
        for msg in messages:
            role = msg.get("role", "user")
            text = msg.get("content", "")
            if role == "system":
                system_instruction = text
            else:
                contents.append({"role": role, "parts": [{"text": text}]})

        # Wire the caller's timeout into the client. google-genai's HttpOptions.timeout
        # is int in milliseconds; we receive seconds → multiply. Without this the SDK
        # default applies and `timeout=180.0` from generate_periodic_reports.py was
        # silently dropped.
        client = genai_new.Client(
            api_key=api_key,
            http_options=genai_types.HttpOptions(timeout=int(timeout * 1000)),
        )
        config: dict[str, Any] = {"temperature": temperature, "max_output_tokens": int(max_tokens)}
        if system_instruction:
            config["system_instruction"] = system_instruction

        def run_request():
            return client.models.generate_content(
                model=self.model,
                contents=contents,
                config=config,
            )

        response = self._run_with_retries(run_request)
        text = response.text if hasattr(response, "text") else str(response)
        usage = {}
        if hasattr(response, "usage_metadata"):
            metadata = response.usage_metadata
            usage = {
                "prompt_tokens": getattr(metadata, "prompt_token_count", 0),
                "completion_tokens": getattr(metadata, "candidates_token_count", 0),
            }
        return {"output": text, "usage": usage}


class OpenAIAdapter(LLMAdapter):
    def generate(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.3,
        max_tokens: int = 65536,
        timeout: float = 300.0,
    ) -> dict[str, Any]:
        import openai

        api_key = self.api_key or os.environ.get("OPENAI_API_KEY", "")
        if not api_key:
            raise ValueError("OpenAI API key not configured")

        client_kwargs: dict[str, Any] = {"api_key": api_key, "timeout": timeout}
        base_url = self.config.get("base_url")
        if base_url:
            client_kwargs["base_url"] = base_url
        client = openai.OpenAI(**client_kwargs)
        def run_request():
            return client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )

        response = self._run_with_retries(run_request)
        text = response.choices[0].message.content if response.choices else ""
        usage = {}
        if response.usage:
            usage = {
                "prompt_tokens": response.usage.prompt_tokens,
                "completion_tokens": response.usage.completion_tokens,
            }
        return {"output": text, "usage": usage}


class AnthropicAdapter(LLMAdapter):
    def generate(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.3,
        max_tokens: int = 65536,
        timeout: float = 300.0,
    ) -> dict[str, Any]:
        import anthropic

        api_key = self.api_key or os.environ.get("ANTHROPIC_API_KEY", "")
        if not api_key:
            raise ValueError("Anthropic API key not configured")

        client = anthropic.Anthropic(api_key=api_key, timeout=timeout)
        system = ""
        payload: list[dict[str, str]] = []
        for msg in messages:
            if msg.get("role") == "system":
                system = msg.get("content", "")
            else:
                payload.append(msg)

        def run_request():
            return client.messages.create(
                model=self.model,
                messages=payload,
                system=system or None,
                temperature=temperature,
                max_tokens=max_tokens,
            )

        response = self._run_with_retries(run_request)
        text = ""
        if response.content:
            first = response.content[0]
            text = first.text if hasattr(first, "text") else str(first)
        usage = {
            "prompt_tokens": getattr(response.usage, "input_tokens", 0),
            "completion_tokens": getattr(response.usage, "output_tokens", 0),
        }
        return {"output": text, "usage": usage}


def get_adapter(config: dict[str, Any]) -> LLMAdapter:
    provider = (
        os.environ.get("LLM_PROVIDER", "")
        or str(config.get("api_type") or "")
        or str(config.get("provider") or "")
    ).lower().strip()
    model = str(config.get("model") or "").lower()
    if not provider:
        if "gpt" in model or model.startswith("o1"):
            provider = "openai"
        elif "claude" in model:
            provider = "anthropic"
        else:
            provider = "google"

    if provider in {"openai", "gpt"}:
        return OpenAIAdapter(config)
    if provider in {"anthropic", "claude"}:
        return AnthropicAdapter(config)
    return GeminiAdapter(config)
