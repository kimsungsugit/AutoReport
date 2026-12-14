"""Gemini 모델 나누기 (사용자 결정, 2026-12-11).

- 기본 일(허브 챗, 요약, 도구 호출): gemini-3.5-flash-lite
- 추론이 필요하면서 꼭 API 를 써야 할 때만 gemini-4-hydrogen.
  추론 일은 Claude 예약 작업이 먼저 하고, 시간 안에 못 한 일을 대신할 때(claude_jobs.run_fallback)만 부른다.
- 규칙으로 되는 일과 Claude 가 하는 일에는 API 를 쓰지 않는다.
- 바깥으로는 제목·키·날짜·숫자와 PC 에서 만든 초안만 보낸다. 메일 본문 발췌는 보내지 않는다.
.env 로 바꿀 수 있다: LLM_GEMINI_BASIC_MODEL, LLM_GEMINI_REASONING_MODEL
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
BASIC_DEFAULT = "gemini-3.5-flash-lite"
REASONING_DEFAULT = "gemini-4-hydrogen"


def model_for(kind: str = "basic") -> str:
    if kind == "reasoning":
        return os.environ.get("LLM_GEMINI_REASONING_MODEL", "").strip() or REASONING_DEFAULT
    preferred = os.environ.get("LLM_GEMINI_PREFERRED_SUBSTRING", "").strip()
    if not re.fullmatch(r"gemini-\d+(?:\.\d+)?-[a-z][\w.\-]*", preferred):
        preferred = ""
    return os.environ.get("LLM_GEMINI_BASIC_MODEL", "").strip() or preferred or BASIC_DEFAULT


def gemini_config(kind: str = "basic") -> dict[str, Any] | None:
    """OAI_CONFIG_LIST 의 Gemini 항목에서 API 키를 가져오고 모델만 kind 에 맞게 바꾼다."""
    items: list[dict[str, Any]] = []
    try:
        if str(REPO_ROOT) not in sys.path:
            sys.path.insert(0, str(REPO_ROOT))
        import config as oai_config  # type: ignore

        items = [dict(i) for i in oai_config.load_oai_config_list()
                 if "gemini" in str(i.get("model") or "").lower() or str(i.get("api_type") or "").lower() == "google"]
    except Exception:
        items = []
    env_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
    keyed = [i for i in items if i.get("api_key")]
    if keyed:
        item = keyed[0]
    elif env_key:
        item = {"api_type": "google", "api_key": env_key}
    else:
        return None
    return {**item, "model": model_for(kind)}


def generate(kind: str, prompt: str, *, max_tokens: int = 2000, timeout: float = 180.0) -> str:
    """한 번 부르고 글만 돌려준다. 키가 없거나 실패하면 빈 문자열. 사용량·예산은 어댑터가 기록한다."""
    cfg = gemini_config(kind)
    if not cfg:
        return ""
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    from workflow.llm_adapters import get_adapter  # type: ignore

    result = get_adapter(cfg).generate([{"role": "user", "content": prompt}], temperature=1.0, max_tokens=max_tokens, timeout=timeout)
    text = result.get("output", "") if isinstance(result, dict) else result
    return str(text or "").strip()
