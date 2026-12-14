"""마감 위험 경보 (계획서 확장 아이디어, LLM 없음).

마감이 2근무일 안에 오는 열린 작업 중, 최근 7일 동안 이슈 키가 달린 커밋도 없고 메일·일정 활동 기록도 없는 것을 찾는다.
- 위험(high): 관련 근거가 전혀 없음
- 주의(medium): 키 근거는 없지만 같은 프로젝트에 최근 3일 안 커밋이 있음
근무일 09시 이후 첫 갱신 때 하루 한 번 ntfy 로 알리고, 허브 오늘 할 일에 "마감 위험"으로 보여 준다.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent
TASKS_JSON = REPO_ROOT / "reports" / "schedule" / "tasks.json"
STATE_JSON = REPO_ROOT / "reports" / "schedule" / "deadline_risk_state.json"
LOOKAHEAD_WORKDAYS = 2
QUIET_DAYS = 7


def _sib(name: str):
    import importlib

    for full in (f"scripts.{name}", name):
        if full in sys.modules:
            return sys.modules[full]
    try:
        return importlib.import_module(f"scripts.{name}")
    except ImportError:
        return importlib.import_module(name)


def load_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def horizon(today: date, workdays: int = LOOKAHEAD_WORKDAYS) -> date:
    hol = _sib("kr_holidays")
    day, left = today, workdays
    while left > 0:
        day += timedelta(days=1)
        if hol.is_business_day(day):
            left -= 1
    return day


def compute(today: date | None = None, snapshot: dict[str, Any] | None = None, progress: dict[str, Any] | None = None,
            activity: Any = None) -> dict[str, Any]:
    today = today or date.today()
    snapshot = snapshot if snapshot is not None else load_json(TASKS_JSON, {})
    progress = progress if progress is not None else (_sib("task_progress").cached() or {}).get("tasks", {})
    activity = activity or (lambda key: _sib("doc_drafts").related_activity(key, QUIET_DAYS, today))
    until = horizon(today)
    since = (today - timedelta(days=QUIET_DAYS)).isoformat()
    risks = []
    for item in snapshot.get("items") or []:
        end = item.get("end") or ""
        if item.get("type") != "task" or item.get("status") == "done" or not end:
            continue
        if not (today.isoformat() <= end <= until.isoformat()):
            continue
        p = progress.get(item.get("key")) or {}
        if p.get("last_commit", "") >= since:
            continue
        if activity(item["key"]):
            continue
        level = "medium" if int(p.get("project_commits") or 0) else "high"
        risks.append({"key": item["key"], "summary": str(item.get("summary") or "")[:90], "end": end,
                      "project": item.get("project") or "", "url": item.get("url") or "", "level": level,
                      "reason": ("키 커밋·활동 없음, 같은 프로젝트 커밋은 있음" if level == "medium" else f"최근 {QUIET_DAYS}일 관련 커밋·메일·일정 활동 없음")})
    risks.sort(key=lambda r: (r["end"], r["level"] != "high"))
    return {"today": today.isoformat(), "until": until.isoformat(), "items": risks}


def notify_once(result: dict[str, Any], now: datetime | None = None) -> bool:
    now = now or datetime.now()
    if not result["items"] or now.hour < 9 or not _sib("kr_holidays").is_business_day(now.date()):
        return False
    state = load_json(STATE_JSON, {})
    if state.get("date") == now.date().isoformat():
        return False
    lines = [f"{r['key']} {r['summary']} ({int(r['end'][5:7])}/{int(r['end'][8:10])} 마감, {r['reason']})" for r in result["items"][:6]]
    ok = _sib("notify").send_notification(f"마감 위험 {len(result['items'])}건", "\n".join(lines),
                                          priority=4 if any(r["level"] == "high" for r in result["items"]) else 3, tags=["hourglass"])
    STATE_JSON.parent.mkdir(parents=True, exist_ok=True)
    STATE_JSON.write_text(json.dumps({"date": now.date().isoformat(), "keys": [r["key"] for r in result["items"]], "sent": bool(ok)},
                                     ensure_ascii=False), encoding="utf-8")
    return bool(ok)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="마감 위험 경보")
    parser.add_argument("--auto", action="store_true", help="근무일 09시 이후 하루 한 번 알림")
    args = parser.parse_args(argv)
    result = compute()
    if args.auto:
        if notify_once(result):
            print(f"deadline risk sent: {len(result['items'])}")
    else:
        print(json.dumps(result, ensure_ascii=False)[:2000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
