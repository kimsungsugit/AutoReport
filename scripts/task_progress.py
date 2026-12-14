"""일정 대비 구현 진척 (LLM 없이).

Jira 작업마다 (1) 일정이 얼마나 지났는지, (2) 커밋 메시지에 이슈 키가 나온 횟수와 마지막 날짜를 모아
'일정 60% 지남, 커밋 3건' 같은 표시와 뒤처짐(behind) 판단을 만든다. 결과는 10분 캐시.
"""
from __future__ import annotations

import json
import re
import subprocess
import time
from datetime import date
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent
TASKS_JSON = REPO_ROOT / "reports" / "schedule" / "tasks.json"
PROGRESS_JSON = REPO_ROOT / "reports" / "schedule" / "progress.json"
PROJECTS_JSON = SCRIPTS_DIR / "startup_projects.json"
KEY_RE = re.compile(r"\b([A-Z][A-Z0-9]+-\d+)\b")
CACHE_SECONDS = 600


def load_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def commit_evidence(since: str, projects: list[dict[str, Any]] | None = None,
                    project_days: dict[str, list[str]] | None = None) -> dict[str, dict[str, Any]]:
    projects = projects if projects is not None else load_json(PROJECTS_JSON, {}).get("projects", [])
    evidence: dict[str, dict[str, Any]] = {}
    for project in projects:
        path = Path(str(project.get("path") or ""))
        if not project.get("enabled", True) or not (path / ".git").exists():
            continue
        try:
            out = subprocess.run(["git", "-C", str(path), "log", "--all", f"--since={since}", "--no-merges",
                                  "--date=short", "--pretty=format:%ad\t%s"], capture_output=True, text=True,
                                 encoding="utf-8", errors="replace", timeout=30).stdout
        except (OSError, subprocess.SubprocessError):
            continue
        name = str(project.get("name") or path.name)
        for line in out.splitlines():
            day, _, subject = line.partition("\t")
            if project_days is not None and day:
                project_days.setdefault(name.lower(), []).append(day)
            for key in set(KEY_RE.findall(subject)):
                entry = evidence.setdefault(key, {"commits": 0, "last": "", "projects": []})
                entry["commits"] += 1
                entry["last"] = max(entry["last"], day)
                if name not in entry["projects"]:
                    entry["projects"].append(name)
    return evidence


def window_commits(item: dict[str, Any], project_days: dict[str, list[str]], today: date) -> int:
    days = project_days.get(str(item.get("project") or "").lower(), [])
    start, end = item.get("start") or "", min(item.get("end") or today.isoformat(), today.isoformat())
    return sum(1 for d in days if (not start or d >= start) and d <= end)


def judge(item: dict[str, Any], ev: dict[str, Any], today: date, project_commits: int = 0) -> dict[str, Any]:
    start, end = item.get("start") or "", item.get("end") or ""
    elapsed = None
    if start and end:
        s, e = date.fromisoformat(start), date.fromisoformat(end)
        span = max(1, (e - s).days + 1)
        elapsed = max(0, min(100, round(((today - s).days + 1) * 100 / span)))
    commits = int(ev.get("commits") or 0)
    if item.get("status") == "done":
        state = "done"
    elif end and end < today.isoformat():
        state = "late"
    elif elapsed is not None and elapsed >= 50 and commits == 0:
        state = "behind"
    elif elapsed is None:
        state = "unknown"
    else:
        state = "ok"
    parts = []
    if elapsed is not None:
        parts.append(f"일정 {elapsed}% 지남")
    if commits:
        parts.append(f"커밋 {commits}건")
    elif project_commits:
        parts.append(f"같은 기간 {item.get('project')} 커밋 {project_commits}건")
    else:
        parts.append("커밋 근거 없음")
    return {"elapsed": elapsed, "commits": commits, "project_commits": project_commits, "last_commit": ev.get("last", ""),
            "projects": ev.get("projects", []), "state": state, "text": ", ".join(parts)}


def compute(snapshot: dict[str, Any], today: date | None = None, evidence: dict[str, dict[str, Any]] | None = None,
            project_days: dict[str, list[str]] | None = None) -> dict[str, Any]:
    today = today or date.today()
    tasks = [it for it in snapshot.get("items") or [] if it.get("type") == "task"]
    starts = [it["start"] for it in tasks if it.get("start")]
    since = min(starts) if starts else today.replace(day=1).isoformat()
    if evidence is None:
        project_days = {}
        evidence = commit_evidence(since, project_days=project_days)
    project_days = project_days or {}
    result = {}
    for it in tasks:
        if not it.get("key"):
            continue
        ev = evidence.get(it["key"], {})
        extra = 0 if ev.get("commits") else window_commits(it, project_days, today)
        result[it["key"]] = judge(it, ev, today, extra)
    behind = [k for k, v in result.items() if v["state"] in ("behind", "late")]
    return {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "today": today.isoformat(), "tasks": result, "behind": behind}


def cached(force: bool = False) -> dict[str, Any]:
    current = load_json(PROGRESS_JSON, {})
    fresh = PROGRESS_JSON.exists() and time.time() - PROGRESS_JSON.stat().st_mtime < CACHE_SECONDS
    tasks_newer = TASKS_JSON.exists() and PROGRESS_JSON.exists() and TASKS_JSON.stat().st_mtime > PROGRESS_JSON.stat().st_mtime
    if current and fresh and not tasks_newer and not force and current.get("today") == date.today().isoformat():
        return current
    snapshot = load_json(TASKS_JSON, {})
    if not snapshot:
        return {"tasks": {}, "behind": []}
    data = compute(snapshot)
    PROGRESS_JSON.parent.mkdir(parents=True, exist_ok=True)
    PROGRESS_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return data


if __name__ == "__main__":
    print(json.dumps(cached(force=True), ensure_ascii=False)[:2000])
