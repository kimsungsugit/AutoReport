"""통합 주간보고 초안 (계획서 B2).

이번 주(월~일) 커밋, 메일 확장 활동 기록, Jira 일정 스냅샷을 묶어 주간보고 초안을 만든다.
- 기본은 LLM 없이 규칙으로 만든다. --ai 를 주면 Gemini 1회로 요약 문단만 다듬는다(계측·일일 예산 적용).
- 결과: reports/weekly/<YYYY>-W<ww>.md, .json
- Jira 의 '주간보고 사항=Yes' 작업 중 이번 주 근거(커밋·활동)가 있는 작업마다 진행 댓글을
  킴스 허브 승인 큐에 올린다. 사람이 승인해야 Jira 에 달린다.
- --auto: 금요일 15시 이후이고 이번 주 초안이 아직 없을 때만 실행한다 (매시 갱신 스크립트가 호출).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict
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
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

WEEKLY_DIR = REPO_ROOT / "reports" / "weekly"
ACTIVITY_DIR = REPO_ROOT / "reports" / "activity"
TASKS_JSON = REPO_ROOT / "reports" / "schedule" / "tasks.json"
PROJECTS_JSON = SCRIPTS_DIR / "startup_projects.json"
KEY_RE = re.compile(r"\b([A-Z][A-Z0-9]+-\d+)\b")
ACTIVITY_LABELS = {
    "mail": "메일 확인", "mail_summary": "메일 요약", "pdf_summary": "첨부 요약", "attachment": "첨부 요약",
    "schedule_created": "일정 등록", "schedule_completed": "일정 완료", "schedule_updated": "일정 변경",
    "schedule_deleted": "일정 삭제", "jira_created": "Jira 생성", "chat": "챗 질문", "draft": "메일 작성",
}
PHONE_TYPES = ("place", "memo")


def week_range(day: date) -> tuple[date, date]:
    monday = day - timedelta(days=day.weekday())
    return monday, monday + timedelta(days=6)


def week_label(day: date) -> str:
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02d}"


def load_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def collect_commits(monday: date, sunday: date, projects: list[dict[str, Any]] | None = None) -> dict[str, list[dict[str, str]]]:
    projects = projects if projects is not None else load_json(PROJECTS_JSON, {}).get("projects", [])
    result: dict[str, list[dict[str, str]]] = {}
    for project in projects:
        path = Path(str(project.get("path") or ""))
        if not project.get("enabled", True) or project.get("report") is False or not (path / ".git").exists():
            continue
        try:
            out = subprocess.run(
                ["git", "-C", str(path), "log", f"--since={monday.isoformat()} 00:00", f"--until={sunday.isoformat()} 23:59:59",
                 "--no-merges", "--date=short", "--pretty=format:%h\t%ad\t%s", "-n", "60"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
            ).stdout
        except (OSError, subprocess.SubprocessError):
            continue
        commits = []
        for line in out.splitlines():
            parts = line.split("\t", 2)
            if len(parts) == 3 and not parts[2].startswith("chore(auto)"):
                commits.append({"sha": parts[0], "date": parts[1], "subject": parts[2][:160]})
        if commits:
            result[str(project.get("name") or path.name)] = commits
    return result


def collect_activity(monday: date, sunday: date) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    day = monday
    while day <= sunday:
        path = ACTIVITY_DIR / f"{day.isoformat()}.jsonl"
        if path.exists():
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                try:
                    events.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        day += timedelta(days=1)
    return events


def build_digest(today: date, commits: dict[str, list[dict[str, str]]], activity: list[dict[str, Any]],
                 snapshot: dict[str, Any]) -> dict[str, Any]:
    monday, sunday = week_range(today)
    next_monday = monday + timedelta(days=7)
    next_friday = next_monday + timedelta(days=4)
    tasks = [it for it in snapshot.get("items") or [] if it.get("type") == "task"]
    by_key = {it["key"]: it for it in tasks if it.get("key")}

    evidence: dict[str, dict[str, list[str]]] = defaultdict(lambda: {"commits": [], "activity": []})
    for project, items in commits.items():
        for commit in items:
            for key in set(KEY_RE.findall(commit["subject"])):
                evidence[key]["commits"].append(f"{commit['subject']} ({project} {commit['sha']})")
    for event in activity:
        meta = event.get("metadata") or {}
        keys = set(KEY_RE.findall(" ".join([str(meta.get("jiraKey") or ""), str(event.get("title") or "")])))
        for key in keys:
            label = ACTIVITY_LABELS.get(event.get("type"), event.get("type"))
            evidence[key]["activity"].append(f"{label}: {event.get('title') or ''}".strip())

    flagged = [it for it in tasks if it.get("weekly_report")]
    report_items = []
    for task in sorted(flagged, key=lambda it: (it.get("status") == "done", it.get("end") or "9999")):
        ev = evidence.get(task["key"], {"commits": [], "activity": []})
        report_items.append({
            "key": task["key"], "summary": task.get("summary", ""), "status": task.get("status_name") or task.get("status"),
            "end": task.get("end", ""), "project": task.get("project", ""), "url": task.get("url", ""),
            "commits": ev["commits"][:8], "activity": ev["activity"][:8],
            "done": task.get("status") == "done",
        })
    upcoming = sorted((it for it in tasks if it.get("status") != "done" and it.get("end")
                       and next_monday.isoformat() <= it["end"] <= next_friday.isoformat()), key=lambda it: it["end"])
    overdue = sorted((it for it in tasks if it.get("status") != "done" and it.get("end") and it["end"] < today.isoformat()),
                     key=lambda it: it["end"])
    activity_counts = Counter(ACTIVITY_LABELS.get(e.get("type"), e.get("type")) for e in activity if e.get("type") not in PHONE_TYPES)
    places = [{"at": (e.get("metadata") or {}).get("at") or e.get("ts", ""), "title": e.get("title", "")} for e in activity if e.get("type") == "place"]
    memos = [{"at": e.get("ts", ""), "title": e.get("title", "")} for e in activity if e.get("type") == "memo"]
    return {
        "week": week_label(today), "from": monday.isoformat(), "to": sunday.isoformat(),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "commit_counts": {project: len(items) for project, items in commits.items()},
        "commits": commits,
        "activity_counts": dict(activity_counts.most_common()),
        "report_items": report_items,
        "upcoming": [{"key": it["key"], "summary": it.get("summary", ""), "end": it["end"]} for it in upcoming],
        "overdue": [{"key": it["key"], "summary": it.get("summary", ""), "end": it["end"]} for it in overdue],
        "schedule_generated_at": snapshot.get("generated_at", ""),
        "summary_text": "",
        "places": places, "memos": memos,
    }


def render_markdown(digest: dict[str, Any]) -> str:
    lines = [f"# 주간보고 초안 {digest['week']} ({digest['from']} ~ {digest['to']})", ""]
    if digest.get("summary_text"):
        lines += [digest["summary_text"], ""]
    total_commits = sum(digest["commit_counts"].values())
    lines.append("## 이번 주 한 눈에")
    lines.append(f"- 커밋 {total_commits}건" + (": " + ", ".join(f"{p} {n}" for p, n in digest["commit_counts"].items()) if total_commits else ""))
    if digest["activity_counts"]:
        lines.append("- 메일 확장 활동: " + ", ".join(f"{k} {v}" for k, v in digest["activity_counts"].items()))
    lines.append(f"- 지연 작업 {len(digest['overdue'])}건, 다음 주 마감 {len(digest['upcoming'])}건")
    if not digest.get("schedule_generated_at"):
        lines.append("- Jira 일정 스냅샷이 없어 작업 목록은 비어 있습니다 (회사망에서 일정 갱신 후 다시 생성)")
    lines.append("")
    lines.append("## 주간보고 대상 작업")
    if not digest["report_items"]:
        lines += ["- 주간보고 사항이 Yes 인 작업이 없습니다.", ""]
    for item in digest["report_items"]:
        state = "완료" if item["done"] else f"{item['status']}, 마감 {item['end'] or '미정'}"
        lines.append(f"### {item['key']} {item['summary']} ({state})")
        for commit in item["commits"]:
            lines.append(f"- 커밋: {commit}")
        for act in item["activity"]:
            lines.append(f"- {act}")
        if not item["commits"] and not item["activity"]:
            lines.append("- 이번 주 기록된 근거 없음")
        lines.append("")
    if digest.get("places"):
        lines.append("## 현장·출장 기록 (폰 위치)")
        lines += [f"- {str(p['at'])[:16].replace('T', ' ')} {p['title']}" for p in digest["places"]]
        lines.append("")
    if digest.get("memos"):
        lines.append("## 퇴근 메모")
        lines += [f"- {str(m['at'])[:10]} {m['title']}" for m in digest["memos"]]
        lines.append("")
    lines.append("## 다음 주 마감")
    lines += [f"- {it['key']} {it['summary']} ({it['end']})" for it in digest["upcoming"]] or ["- 없음"]
    lines.append("")
    lines.append("## 이슈")
    lines += [f"- 지연: {it['key']} {it['summary']} (마감 {it['end']})" for it in digest["overdue"]] or ["- 없음"]
    other = [(p, c) for p, items in digest["commits"].items() for c in items if not KEY_RE.search(c["subject"])]
    if other:
        lines += ["", "## 작업 키 없는 커밋"]
        lines += [f"- {p}: {c['subject']} ({c['sha']})" for p, c in other[:20]]
    return "\n".join(lines).rstrip() + "\n"


def comment_text(digest: dict[str, Any], item: dict[str, Any]) -> str:
    lines = [f"[주간보고 {digest['week']}] 이번 주 진행"]
    lines += [f"- {c}" for c in item["commits"][:6]]
    lines += [f"- {a}" for a in item["activity"][:4]]
    lines.append(f"상태: {'완료' if item['done'] else item['status']}" + (f", 마감 {item['end']}" if item["end"] and not item["done"] else ""))
    return "\n".join(lines)


def _hub():
    module = sys.modules.get("scripts.hub_routes")
    if module is not None:
        return module
    import hub_routes

    return hub_routes


def propose_comments(digest: dict[str, Any]) -> list[str]:
    hub_routes = _hub()
    created = []
    for item in digest["report_items"]:
        if not item["commits"] and not item["activity"]:
            continue
        change = hub_routes.create_change({"key": item["key"], "type": "comment", "text": comment_text(digest, item),
                                           "summary": item["summary"], "source": "weekly"})
        created.append(change["id"])
    return created


def polish_with_ai(digest: dict[str, Any]) -> str:
    import importlib

    try:
        llm_models = importlib.import_module("scripts.llm_models")
    except ImportError:
        llm_models = importlib.import_module("llm_models")
    if not llm_models.gemini_config("reasoning"):
        return ""
    facts = {k: digest[k] for k in ("week", "commit_counts", "activity_counts", "upcoming", "overdue")}
    facts["items"] = [{k: it[k] for k in ("key", "summary", "status", "done", "commits", "activity")} for it in digest["report_items"]]
    prompt = ("다음 사실만 근거로 한국어 주간보고 요약 문단을 3~5문장으로 써라. 없는 내용은 만들지 마라. "
              "문장은 '~했다'체로 끝낸다.\n" + json.dumps(facts, ensure_ascii=False))
    return llm_models.generate("reasoning", prompt, max_tokens=1500)


def should_run_auto(now: datetime) -> bool:
    if now.weekday() != 4 or now.hour < 15:
        return False
    return not (WEEKLY_DIR / f"{week_label(now.date())}.md").exists()


def run(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="통합 주간보고 초안")
    parser.add_argument("--date", help="기준일 YYYY-MM-DD (기본 오늘)")
    parser.add_argument("--ai", action="store_true", help="Gemini 1회로 요약 문단 작성")
    parser.add_argument("--no-comments", action="store_true", help="Jira 댓글 승인 요청을 만들지 않음")
    parser.add_argument("--auto", action="store_true", help="금요일 15시 이후 이번 주 초안이 없을 때만 실행")
    args = parser.parse_args(argv)
    now = datetime.now()
    if args.auto and not should_run_auto(now):
        return 0
    today = date.fromisoformat(args.date) if args.date else now.date()
    monday, sunday = week_range(today)
    digest = build_digest(today, collect_commits(monday, sunday), collect_activity(monday, sunday), load_json(TASKS_JSON, {}))
    use_ai = args.ai or (args.auto and os.environ.get("AUTOREPORT_AI_MODE", "summary") != "off")
    queue_claude = False
    if use_ai and not args.ai:
        try:
            import claude_jobs

            queue_claude = claude_jobs.preference() == "claude"
        except Exception:
            queue_claude = False
    if use_ai and not queue_claude:
        try:
            digest["summary_text"] = polish_with_ai(digest)
        except Exception as exc:
            digest["summary_text"] = ""
            digest["ai_error"] = str(exc)[:200]
    if not args.no_comments and digest["report_items"]:
        digest["comment_change_ids"] = propose_comments(digest)
    WEEKLY_DIR.mkdir(parents=True, exist_ok=True)
    base = WEEKLY_DIR / digest["week"]
    base.with_suffix(".json").write_text(json.dumps(digest, ensure_ascii=False, indent=1), encoding="utf-8")
    base.with_suffix(".md").write_text(render_markdown(digest), encoding="utf-8")
    try:
        from doc_registry import register

        register(base.with_suffix(".md"), by="claude", title=f"주간보고 {digest['week']}", kind="weekly", note="주간보고 초안")
    except Exception:
        pass
    try:
        from notify import send_notification, view_action

        send_notification(f"주간보고 초안 {digest['week']}", f"대상 작업 {len(digest['report_items'])}건, "
                          f"댓글 승인 요청 {len(digest.get('comment_change_ids') or [])}건",
                          priority=3, tags=["clipboard"], actions=[view_action("허브에서 보기", "http://localhost:18923/hub")])
    except Exception:
        pass
    if queue_claude:
        try:
            import claude_jobs

            claude_jobs.enqueue("weekly_summary", digest["week"], {"path": str(base.with_suffix(".md")), "json": str(base.with_suffix(".json"))})
        except Exception:
            pass
    print(f"weekly digest: {base.with_suffix('.md')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
