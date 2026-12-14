"""아침 브리핑·저녁 마무리 알림 (계획서 D1/D2). LLM 을 쓰지 않는다.

- 아침(평일 08시 이후 첫 실행 1회): 지연 작업, 오늘 마감, 승인 대기, 오늘 할 일 3개.
- 저녁(평일 18시 이후 첫 실행 1회): 프로젝트별 커밋 안 한 변경, 오늘 커밋 수, 내일 마감, 승인 대기.
- 매시 갱신 스크립트(run_schedule_refresh.ps1)가 --auto 로 부른다. 보낸 날짜는
  reports/schedule/brief_state.json 에 남겨 하루 한 번만 보낸다.
- 폰 알림(ntfy)으로만 보내고, 작업 키·제목·날짜·숫자만 담는다.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
try:
    import quiet_subprocess  # Windows: git·cmd 실행 때 검은 창이 뜨지 않게
except ImportError:
    from scripts import quiet_subprocess
quiet_subprocess.install()

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

SCHEDULE_DIR = REPO_ROOT / "reports" / "schedule"
TASKS_JSON = SCHEDULE_DIR / "tasks.json"
REFRESH_STATUS_JSON = SCHEDULE_DIR / "refresh_status.json"
STATE_JSON = SCHEDULE_DIR / "brief_state.json"
PROJECTS_JSON = SCRIPTS_DIR / "startup_projects.json"
HUB_URL = "http://localhost:18923/hub"
MORNING_HOUR = 8
EVENING_HOUR = 18


def load_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def _hub():
    module = sys.modules.get("scripts.hub_routes")
    if module is not None:
        return module
    import hub_routes

    return hub_routes


def open_tasks(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    return [it for it in snapshot.get("items") or [] if it.get("type") == "task" and it.get("status") != "done"]


def top_today(tasks: list[dict[str, Any]], today: date, limit: int = 3) -> list[dict[str, Any]]:
    iso = today.isoformat()

    def rank(item: dict[str, Any]) -> tuple:
        end = item.get("end") or ""
        if end and end < iso:
            group = 0
        elif end == iso:
            group = 1
        elif item.get("status") == "in_progress":
            group = 2
        elif end:
            group = 3
        else:
            group = 4
        return (group, end or "9999-12-31", item.get("key", ""))

    return sorted(tasks, key=rank)[:limit]


def _line(item: dict[str, Any], suffix: str = "") -> str:
    text = f"{item.get('key', '')} {item.get('summary', '')}".strip()
    return text[:70] + (f" ({suffix})" if suffix else "")


def pending_changes() -> int:
    try:
        return sum(1 for c in _hub().load_changes() if c.get("status") in ("pending", "failed"))
    except Exception:
        return 0


def freshness_note(snapshot: dict[str, Any], refresh: dict[str, Any], today: date) -> str:
    if not snapshot:
        return "Jira 일정을 아직 가져오지 못했습니다. 회사망에서 갱신되면 채워집니다."
    if refresh and not refresh.get("ok"):
        last = str(refresh.get("last_success_at") or snapshot.get("generated_at") or "")[:16].replace("T", " ")
        return f"Jira 갱신 실패 중이라 {last} 기준 일정입니다." if last else "Jira 갱신 실패 중입니다."
    return ""


def morning_brief(snapshot: dict[str, Any], today: date, pending: int, refresh: dict[str, Any] | None = None) -> tuple[str, str]:
    tasks = open_tasks(snapshot)
    iso = today.isoformat()
    overdue = [t for t in tasks if t.get("end") and t["end"] < iso]
    due_today = [t for t in tasks if t.get("end") == iso]
    title = f"오늘 마감 {len(due_today)}건, 지연 {len(overdue)}건"
    lines = []
    note = freshness_note(snapshot, refresh or {}, today)
    if note:
        lines.append(note)
    top = top_today(tasks, today)
    if top:
        lines.append("오늘 할 일")
        for item in top:
            end = item.get("end") or ""
            suffix = "지연" if end and end < iso else ("오늘 마감" if end == iso else (f"마감 {end[5:]}" if end else "마감 없음"))
            lines.append("- " + _line(item, suffix))
    elif snapshot:
        lines.append("진행 중인 작업이 없습니다.")
    if pending:
        lines.append(f"승인 대기 {pending}건")
    return title, "\n".join(lines) or "오늘 예정된 항목이 없습니다."


def git_counts(path: Path, today: date) -> tuple[int, int]:
    try:
        status = subprocess.run(["git", "-C", str(path), "status", "--porcelain"], capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=30).stdout
        log = subprocess.run(["git", "-C", str(path), "log", f"--since={today.isoformat()} 00:00", "--no-merges",
                              "--pretty=format:%h"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return 0, 0
    return sum(1 for line in status.splitlines() if line.strip()), sum(1 for line in log.splitlines() if line.strip())


def project_states(today: date, projects: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    projects = projects if projects is not None else load_json(PROJECTS_JSON, {}).get("projects", [])
    states = []
    for project in projects:
        path = Path(str(project.get("path") or ""))
        if not project.get("enabled", True) or project.get("report") is False or not (path / ".git").exists():
            continue
        dirty, commits = git_counts(path, today)
        states.append({"name": str(project.get("name") or path.name), "dirty": dirty, "commits": commits})
    return states


def evening_wrap(snapshot: dict[str, Any], today: date, pending: int, projects: list[dict[str, Any]]) -> tuple[str, str]:
    tomorrow = today + timedelta(days=1)
    while tomorrow.weekday() >= 5:
        tomorrow += timedelta(days=1)
    tasks = open_tasks(snapshot)
    due_next = [t for t in tasks if t.get("end") == tomorrow.isoformat()]
    dirty = [p for p in projects if p["dirty"]]
    commits = sum(p["commits"] for p in projects)
    day_name = "내일" if tomorrow == today + timedelta(days=1) else "다음 근무일"
    title = f"오늘 커밋 {commits}건, {day_name} 마감 {len(due_next)}건"
    lines = []
    if dirty:
        lines.append("커밋 안 한 변경")
        lines += [f"- {p['name']} 파일 {p['dirty']}개" for p in dirty[:6]]
    else:
        lines.append("커밋 안 한 변경이 없습니다.")
    if due_next:
        lines.append(f"{day_name}({tomorrow.month}/{tomorrow.day}) 마감")
        lines += ["- " + _line(t) for t in due_next[:5]]
        if len(due_next) > 5:
            lines.append(f"외 {len(due_next) - 5}건")
    if pending:
        lines.append(f"승인 대기 {pending}건")
    return title, "\n".join(lines)


def due_kind(now: datetime, state: dict[str, Any]) -> str:
    if now.weekday() >= 5:
        return ""
    today = now.date().isoformat()
    if now.hour >= EVENING_HOUR and state.get("evening") != today:
        return "evening"
    if MORNING_HOUR <= now.hour < EVENING_HOUR and state.get("morning") != today:
        return "morning"
    return ""


def _open_url() -> str:
    try:
        from portal_sync import portal_config

        url = portal_config()["url"]
        if url:
            return url + "/"
    except Exception:
        pass
    return HUB_URL


def send(kind: str, title: str, message: str) -> bool:
    try:
        from notify import send_notification, view_action
    except Exception:
        return False
    url = _open_url()
    icon = url.rstrip("/") + "/icon-192.png" if url.startswith("https://") else ""
    prefix = "아침 브리핑" if kind == "morning" else "저녁 마무리"
    return send_notification(f"{prefix}: {title}", message, priority=3,
                             tags=["sunrise"] if kind == "morning" else ["city_sunset"],
                             actions=[view_action("열기", url)], icon=icon)


def build(kind: str, today: date) -> tuple[str, str]:
    snapshot = load_json(TASKS_JSON, {})
    pending = pending_changes()
    if kind == "morning":
        return morning_brief(snapshot, today, pending, load_json(REFRESH_STATUS_JSON, {}))
    return evening_wrap(snapshot, today, pending, project_states(today))


def run(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="아침 브리핑·저녁 마무리 알림")
    parser.add_argument("--kind", choices=["morning", "evening"])
    parser.add_argument("--auto", action="store_true", help="평일 08시/18시 이후 첫 실행에 하루 한 번씩만 보냄")
    parser.add_argument("--dry-run", action="store_true", help="보내지 않고 내용만 출력")
    args = parser.parse_args(argv)
    now = datetime.now()
    state = load_json(STATE_JSON, {})
    kind = args.kind or (due_kind(now, state) if args.auto else "morning")
    if not kind:
        return 0
    title, message = build(kind, now.date())
    if args.dry_run:
        print(title)
        print(message)
        return 0
    sent = send(kind, title, message)
    state[kind] = now.date().isoformat()
    state[f"{kind}_sent"] = bool(sent)
    STATE_JSON.parent.mkdir(parents=True, exist_ok=True)
    STATE_JSON.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{kind} brief sent={sent}")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
