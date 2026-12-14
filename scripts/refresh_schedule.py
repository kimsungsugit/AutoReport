"""Refresh the Jira schedule snapshot without any LLM call.

Reads the current user's Epics/Tasks (start/end custom fields) from Jira, writes
reports/schedule/tasks.json, derives rule-based alerts (overdue, due soon, missing
dates, overload) and pushes an ntfy notification for newly overdue work.

The hub page, the Google Calendar sync in the browser extension and the phone
portal all read tasks.json, so this script is the single source of schedule data.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
import traceback
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote
try:
    import quiet_subprocess  # Windows: git·cmd 실행 때 검은 창이 뜨지 않게
except ImportError:
    from scripts import quiet_subprocess
quiet_subprocess.install()

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

SCHEDULE_DIR = REPO_ROOT / "reports" / "schedule"
TASKS_JSON = SCHEDULE_DIR / "tasks.json"
STATUS_JSON = SCHEDULE_DIR / "refresh_status.json"
START_FIELD = "customfield_10230"
END_FIELD = "customfield_10900"
REPORT_FIELD = "customfield_11100"
DONE_STATUS_NAMES = {"완료", "종료 요청", "Done", "Closed", "Resolved"}


def load_env() -> None:
    env_path = REPO_ROOT / ".env"
    if not env_path.exists():
        return
    try:
        from dotenv import load_dotenv

        load_dotenv(env_path)
    except ImportError:
        for raw in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def default_jql(project_key: str) -> str:
    return (
        f"project = {project_key} AND assignee = currentUser() "
        "AND issuetype not in subTaskIssueTypes() "
        "AND (statusCategory != Done OR resolved >= -30d) ORDER BY updated DESC"
    )


def load_project_epics() -> dict[str, str]:
    """Map configured epic keys to AutoReport project names."""
    config_path = SCRIPTS_DIR / "startup_projects.json"
    mapping: dict[str, str] = {}
    try:
        projects = json.loads(config_path.read_text(encoding="utf-8")).get("projects", [])
    except (OSError, json.JSONDecodeError):
        return mapping
    for project in projects:
        jira = project.get("jira") if isinstance(project, dict) else None
        if isinstance(jira, dict) and jira.get("epic_key"):
            mapping[str(jira["epic_key"])] = str(project.get("name") or "")
    return mapping


def _status_bucket(fields: dict[str, Any]) -> str:
    status = fields.get("status") or {}
    category = str(((status.get("statusCategory") or {}).get("key")) or "")
    name = str(status.get("name") or "")
    if category == "done" or name in DONE_STATUS_NAMES:
        return "done"
    if category == "indeterminate" or name == "진행 중":
        return "in_progress"
    return "pending"


def _is_epic(fields: dict[str, Any]) -> bool:
    name = str(((fields.get("issuetype") or {}).get("name")) or "").lower()
    return name in {"epic", "에픽", "큰틀"}


def item_rev(item: dict[str, Any]) -> str:
    raw = "|".join(str(item.get(k) or "") for k in ("summary", "type", "status", "start", "end", "epic_key"))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def _report_flag(value: Any) -> bool:
    """주간보고 사항(customfield_11100)은 Yes/No 선택 필드다. 옵션 id 11100=Yes, 11101=No."""
    if isinstance(value, dict):
        return str(value.get("id") or "") == "11100" or str(value.get("value") or "").strip().lower() in ("yes", "예")
    return False


def normalize_issues(
    issues: list[dict[str, Any]],
    *,
    epic_link_field: str,
    epic_summaries: dict[str, str],
    project_epics: dict[str, str],
    jira_base: str,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for issue in issues:
        key = str(issue.get("key") or "")
        fields = issue.get("fields") or {}
        if not key:
            continue
        epic = _is_epic(fields)
        epic_key = key if epic else str(fields.get(epic_link_field) or "")
        summary = str(fields.get("summary") or "")
        item = {
            "key": key,
            "summary": summary,
            "type": "epic" if epic else "task",
            "status": _status_bucket(fields),
            "status_name": str(((fields.get("status") or {}).get("name")) or ""),
            "start": str(fields.get(START_FIELD) or "")[:10],
            "end": str(fields.get(END_FIELD) or "")[:10],
            "epic_key": epic_key,
            "epic_summary": summary if epic else epic_summaries.get(epic_key, ""),
            "project": project_epics.get(epic_key, ""),
            "url": f"{jira_base.rstrip('/')}/browse/{quote(key)}" if jira_base else "",
            "updated": str(fields.get("updated") or "")[:19],
            "weekly_report": _report_flag(fields.get(REPORT_FIELD)),
        }
        item["rev"] = item_rev(item)
        items.append(item)
    items.sort(key=lambda it: (it["end"] or "9999-12-31", it["key"]))
    return items


def _parse(value: str) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def compute_alerts(items: list[dict[str, Any]], today: date, *, overload_threshold: int = 4,
                   horizon_days: int = 14) -> dict[str, Any]:
    overdue, due_soon, missing = [], [], []
    active_tasks = [it for it in items if it["type"] == "task" and it["status"] != "done"]
    for item in active_tasks:
        end = _parse(item["end"])
        if not item["start"] or not item["end"]:
            missing.append(item["key"])
        if end and end < today:
            overdue.append(item["key"])
        elif end and end <= today + timedelta(days=2):
            due_soon.append(item["key"])
    overload: list[dict[str, Any]] = []
    for offset in range(horizon_days):
        day = today + timedelta(days=offset)
        if day.weekday() >= 5:
            continue
        keys = [
            it["key"] for it in active_tasks
            if (_parse(it["start"]) or day) <= day <= (_parse(it["end"]) or date.min)
        ]
        if len(keys) > overload_threshold:
            overload.append({"date": day.isoformat(), "count": len(keys), "keys": keys})
    return {"overdue": overdue, "due_soon": due_soon, "missing_dates": missing, "overload": overload}


def build_snapshot(items: list[dict[str, Any]], today: date, *, source: str, jira_base: str,
                   overload_threshold: int) -> dict[str, Any]:
    alerts = compute_alerts(items, today, overload_threshold=overload_threshold)
    tasks = [it for it in items if it["type"] == "task"]
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "today": today.isoformat(),
        "source": source,
        "jira_base": jira_base,
        "items": items,
        "alerts": alerts,
        "stats": {
            "epics": sum(1 for it in items if it["type"] == "epic"),
            "tasks": len(tasks),
            "open_tasks": sum(1 for it in tasks if it["status"] != "done"),
            "done_tasks": sum(1 for it in tasks if it["status"] == "done"),
            "overdue": len(alerts["overdue"]),
            "due_today": sum(1 for it in tasks if it["status"] != "done" and it["end"] == today.isoformat()),
        },
    }


def write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name, suffix=".tmp", dir=str(path.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def read_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def fetch_from_jira(jql: str) -> tuple[list[dict[str, Any]], str]:
    from workflow.task_provider import JiraApiTaskProvider, get_task_provider

    provider = get_task_provider()
    if not isinstance(provider, JiraApiTaskProvider):
        raise RuntimeError("JIRA_URL / JIRA_TOKEN 이 .env 에 없습니다")
    epic_link_field = provider._detect_epic_link_field() or "customfield_10008"
    fields = ",".join(["summary", "status", "issuetype", "updated", START_FIELD, END_FIELD, REPORT_FIELD, epic_link_field])
    data = provider._request_all_issues(f"/rest/api/2/search?jql={quote(jql)}&fields={fields}")
    issues = data.get("issues") or []
    epic_keys = sorted({
        str((issue.get("fields") or {}).get(epic_link_field) or "")
        for issue in issues
        if (issue.get("fields") or {}).get(epic_link_field)
    })
    epic_summaries = provider._fetch_epic_summaries(epic_keys) if epic_keys else {}
    items = normalize_issues(
        issues,
        epic_link_field=epic_link_field,
        epic_summaries=epic_summaries,
        project_epics=load_project_epics(),
        jira_base=provider.base_url,
    )
    return items, provider.base_url


def notify_new_overdue(previous: dict[str, Any], current: dict[str, Any]) -> list[str]:
    old = set((previous.get("alerts") or {}).get("overdue") or [])
    if previous.get("today") != current.get("today"):
        old = set()
    new_keys = [k for k in current["alerts"]["overdue"] if k not in old]
    if not new_keys:
        return []
    by_key = {it["key"]: it for it in current["items"]}
    lines = [f"{k} {by_key[k]['summary']} (마감 {by_key[k]['end']})" for k in new_keys[:5]]
    if len(new_keys) > 5:
        lines.append(f"외 {len(new_keys) - 5}건")
    try:
        from notify import send_notification

        send_notification(
            title=f"마감 지난 Jira 작업 {len(new_keys)}건",
            message="\n".join(lines),
            priority=4,
            tags=["warning"],
            click="http://localhost:18923/hub",
        )
    except Exception:
        pass
    return new_keys


def network_diagnosis(base_url: str) -> dict[str, Any]:
    """연결 실패 때 원인을 좁히기 위한 정보: DNS 결과, 포트별 TCP 연결, 시스템 프록시."""
    import socket
    import urllib.request
    from urllib.parse import urlparse

    parsed = urlparse(base_url or "")
    host = parsed.hostname or ""
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    result: dict[str, Any] = {"host": host, "port": port}
    if not host:
        return result
    try:
        result["dns"] = sorted({info[4][0] for info in socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)})
    except OSError as exc:
        result["dns_error"] = str(exc)
    tcp: dict[str, str] = {}
    for candidate in dict.fromkeys([port, 443, 80, 8080, 8443, 5001]):
        try:
            with socket.create_connection((host, candidate), timeout=3):
                tcp[str(candidate)] = "open"
        except OSError as exc:
            tcp[str(candidate)] = type(exc).__name__
    result["tcp"] = tcp
    try:
        import re as _re

        result["proxies"] = {k: _re.sub(r"//[^/@]*@", "//", v) for k, v in urllib.request.getproxies().items() if k in ("http", "https")}
    except Exception:
        pass
    return result


def describe_error(exc: BaseException) -> str:
    text = f"{type(exc).__name__}: {exc}"
    reason = getattr(exc, "reason", None)
    if isinstance(exc, ConnectionError) or isinstance(reason, (ConnectionError, TimeoutError)) or "10061" in text or "10060" in text:
        return "Jira 서버에 연결할 수 없습니다. 회사망/VPN 연결을 확인하세요 (기존 일정은 그대로 둡니다)"
    if isinstance(reason, OSError) and "getaddrinfo" in str(reason):
        return "Jira 주소를 찾을 수 없습니다. 네트워크 연결을 확인하세요 (기존 일정은 그대로 둡니다)"
    code = getattr(exc, "code", None)
    if code in (401, 403):
        return f"Jira 인증에 실패했습니다({code}). .env 의 JIRA_TOKEN 을 확인하세요"
    if "JIRA_URL" in text or "JIRA_TOKEN" in text:
        return "Jira 설정이 없습니다. .env 의 JIRA_URL 과 JIRA_TOKEN 을 확인하세요"
    return text[:160]


def run(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Jira 일정 스냅샷 갱신 (LLM 호출 없음)")
    parser.add_argument("--jql", default=None, help="기본: 내 Epic/Task (SCHEDULE_JQL 로도 지정 가능)")
    parser.add_argument("--from-json", default=None, help="Jira 대신 저장된 검색 결과 JSON 사용 (테스트용)")
    parser.add_argument("--today", default=None)
    parser.add_argument("--no-notify", action="store_true")
    args = parser.parse_args(argv)

    load_env()
    today = date.fromisoformat(args.today) if args.today else date.today()
    threshold = int(os.environ.get("SCHEDULE_OVERLOAD_THRESHOLD", "4") or 4)
    previous = read_json(TASKS_JSON)
    started = datetime.now().isoformat(timespec="seconds")
    try:
        if args.from_json:
            raw = json.loads(Path(args.from_json).read_text(encoding="utf-8"))
            jira_base = str(raw.get("jira_base") or "")
            items = normalize_issues(
                raw.get("issues") or [],
                epic_link_field=str(raw.get("epic_link_field") or "customfield_10008"),
                epic_summaries=raw.get("epic_summaries") or {},
                project_epics=load_project_epics(),
                jira_base=jira_base,
            )
            source = "json"
        else:
            project_key = os.environ.get("JIRA_PROJECT_KEY", "APPL").strip() or "APPL"
            jql = args.jql or os.environ.get("SCHEDULE_JQL", "").strip() or default_jql(project_key)
            items, jira_base = fetch_from_jira(jql)
            source = "jira"
        snapshot = build_snapshot(items, today, source=source, jira_base=jira_base, overload_threshold=threshold)
        write_json_atomic(TASKS_JSON, snapshot)
        new_overdue = [] if args.no_notify else notify_new_overdue(previous, snapshot)
        write_json_atomic(STATUS_JSON, {
            "ok": True, "started_at": started, "finished_at": datetime.now().isoformat(timespec="seconds"),
            "items": len(items), "new_overdue": new_overdue, "error": "",
        })
        print(f"schedule refreshed: {len(items)} items, overdue {snapshot['stats']['overdue']}")
        return 0
    except Exception as exc:
        prev_status = read_json(STATUS_JSON)
        failures = int(prev_status.get("consecutive_failures") or 0) + 1
        last_success = prev_status.get("finished_at") if prev_status.get("ok") else prev_status.get("last_success_at")
        status = {
            "ok": False, "started_at": started, "finished_at": datetime.now().isoformat(timespec="seconds"),
            "error": describe_error(exc), "error_detail": f"{type(exc).__name__}: {exc}",
            "consecutive_failures": failures, "last_success_at": last_success or "",
        }
        if isinstance(getattr(exc, "reason", None), OSError) or isinstance(exc, OSError):
            try:
                load_env()
                status["diagnosis"] = network_diagnosis(os.environ.get("JIRA_URL", ""))
            except Exception as diag_exc:
                status["diagnosis"] = {"error": str(diag_exc)}
        write_json_atomic(STATUS_JSON, status)
        traceback.print_exc()
        if failures in (3, 12) and not args.no_notify:
            try:
                from notify import send_notification

                send_notification("Jira 일정 갱신 실패", f"{failures}회 연속 실패: {exc}", priority=4, tags=["x"])
            except Exception:
                pass
        return 1


if __name__ == "__main__":
    raise SystemExit(run())
