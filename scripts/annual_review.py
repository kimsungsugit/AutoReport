"""연말 성과 정리 초안 (계획서 확장 아이디어). LLM 없이 사실을 모으고, 글 다듬기는 Claude 대기열(polish_draft)에 맡긴다.

모으는 것: 올해 끝낸 Jira 작업(읽기 조회), 프로젝트별 월별 커밋 수, 주간보고 초안 수, 근태 사용 현황.
결과: reports/review/<연도>-성과정리.md (문서 기록부에 등록). 요약 절의 "(작성)"은 Claude 가 채운다.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import quote
try:
    import quiet_subprocess  # Windows: git·cmd 실행 때 검은 창이 뜨지 않게
except ImportError:
    from scripts import quiet_subprocess
quiet_subprocess.install()

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent
REVIEW_DIR = REPO_ROOT / "reports" / "review"
PROJECTS_JSON = SCRIPTS_DIR / "startup_projects.json"
WEEKLY_DIR = REPO_ROOT / "reports" / "weekly"


def _sib(name: str):
    import importlib

    for full in (f"scripts.{name}", name):
        if full in sys.modules:
            return sys.modules[full]
    try:
        return importlib.import_module(f"scripts.{name}")
    except ImportError:
        return importlib.import_module(name)


def jira_done(year: int) -> tuple[list[dict[str, Any]], str]:
    """올해 내가 끝낸 작업. 읽기 조회만 한다. 회사망이 아니면 빈 목록과 이유."""
    try:
        if str(REPO_ROOT) not in sys.path:
            sys.path.insert(0, str(REPO_ROOT))
        from workflow.task_provider import JiraApiTaskProvider, get_task_provider  # type: ignore

        provider = get_task_provider()
        if not isinstance(provider, JiraApiTaskProvider):
            return [], "Jira 설정 없음"
        project = os.environ.get("JIRA_PROJECT_KEY", "").strip() or "APPL"
        queries = [
            f"project = {project} AND assignee = currentUser() AND resolved >= {year}-01-01 AND resolved <= {year}-12-31 ORDER BY resolved ASC",
            # 해결일을 안 쓰는 흐름: 완료 상태이면서 올해 갱신된 작업 (날짜는 마지막 갱신일)
            f"project = {project} AND assignee = currentUser() AND statusCategory = Done AND updated >= {year}-01-01 ORDER BY updated ASC",
        ]
        issues: list[dict[str, Any]] = []
        for jql in queries:
            data = provider._request_all_issues(f"/rest/api/2/search?jql={quote(jql)}&fields=summary,resolutiondate,updated,issuetype")
            issues = data.get("issues") or []
            if issues:
                break
        out = []
        for issue in issues:
            f = issue.get("fields") or {}
            day = str(f.get("resolutiondate") or f.get("updated") or "")[:10]
            if not day.startswith(str(year)):
                continue
            out.append({"key": issue.get("key"), "summary": str(f.get("summary") or ""), "resolved": day,
                        "type": str((f.get("issuetype") or {}).get("name") or "")})
        return out, ""
    except Exception as exc:
        return [], f"Jira 조회 실패: {type(exc).__name__}"


def monthly_commits(year: int, projects: list[dict[str, Any]] | None = None) -> dict[str, Counter]:
    projects = projects if projects is not None else (json.loads(PROJECTS_JSON.read_text(encoding="utf-8")).get("projects") or [])
    result: dict[str, Counter] = {}
    for p in projects:
        path = Path(str(p.get("path") or ""))
        if not p.get("enabled", True) or p.get("report") is False or not (path / ".git").exists():
            continue
        try:
            out = subprocess.run(["git", "--no-optional-locks", "-C", str(path), "log", f"--since={year}-01-01", f"--until={year}-12-31 23:59",
                                  "--no-merges", "--date=short", "--pretty=format:%ad"], capture_output=True, text=True,
                                 encoding="utf-8", errors="replace", timeout=60).stdout
        except (OSError, subprocess.SubprocessError):
            continue
        result[str(p.get("name"))] = Counter(line[:7] for line in out.splitlines() if line.strip())
    return result


def build_markdown(year: int, done: list[dict[str, Any]], jira_note: str, commits: dict[str, Counter],
                   leave: dict[str, Any], weekly_count: int, today: date) -> str:
    months = [f"{year}-{m:02d}" for m in range(1, 13)]
    done_by_month: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for d in done:
        done_by_month[d["resolved"][:7]].append(d)
    projects = sorted(commits)
    lines = [f"# {year}년 업무 성과 정리", "", f"초안 작성 {today.isoformat()}, 자동 작성이므로 내용을 확인하고 고쳐 쓰세요.", "",
             "## 요약", "", "(작성)", "", "## 월별 성과표", "",
             "| 월 | 끝낸 Jira 작업 | " + " | ".join(f"{p} 커밋" for p in projects) + " |",
             "|---|---|" + "---|" * len(projects)]
    for m in months:
        if m > today.isoformat()[:7]:
            break
        lines.append(f"| {int(m[5:])}월 | {len(done_by_month.get(m, []))} | " + " | ".join(str(commits[p].get(m, 0)) for p in projects) + " |")
    total_commits = {p: sum(c.values()) for p, c in commits.items()}
    lines += ["", f"합계: 끝낸 Jira 작업 {len(done)}건, 커밋 " + ", ".join(f"{p} {n}건" for p, n in total_commits.items()), ""]
    lines += ["## 끝낸 Jira 작업", ""]
    if jira_note:
        lines.append(f"- {jira_note}. 회사망에서 다시 만들면 채워집니다.")
    for m in months:
        for d in done_by_month.get(m, []):
            lines.append(f"- {d['resolved']} {d['key']} {d['summary']}")
    lines += ["", "## 프로젝트별 활동", ""]
    for p, c in commits.items():
        active = [m for m in months if c.get(m)]
        peak = max(c.items(), key=lambda kv: kv[1]) if c else None
        lines.append(f"- {p}: 커밋 {sum(c.values())}건, 활동한 달 {len(active)}개" + (f", 가장 많은 달 {int(peak[0][5:])}월({peak[1]}건)" if peak else ""))
    lines += ["", "## 근태", ""]
    used, total, remaining = leave.get("used_days"), leave.get("total_days"), leave.get("remaining_days")
    lines.append(f"- 연차 {used}일 사용" + (f", 예정 {leave.get('scheduled_days')}일" if leave.get("scheduled_days") else "") + (f" (총 {total}일, 남은 {remaining}일)" if total else "") + (f", 출장 {leave.get('trip_count')}회" if leave.get("trip_count") else ""))
    lines += ["", "## 참고", "", f"- 주간보고 초안 {weekly_count}건 (reports/weekly)",
              "- 이 문서의 숫자는 git 기록, Jira 조회, 근태 기록에서 자동으로 셌다.", ""]
    return "\n".join(lines)


def build(year: int | None = None, today: date | None = None, *, enqueue: bool = True) -> dict[str, Any]:
    today = today or date.today()
    year = year or today.year
    done, note = jira_done(year)
    commits = monthly_commits(year)
    try:
        leave = _sib("leave_ledger").summary(year) or {}
    except Exception:
        leave = {}
    weekly_count = len(list(WEEKLY_DIR.glob(f"{year}-W*.md"))) if WEEKLY_DIR.exists() else 0
    text = build_markdown(year, done, note, commits, leave, weekly_count, today)
    REVIEW_DIR.mkdir(parents=True, exist_ok=True)
    path = REVIEW_DIR / f"{year}-성과정리.md"
    path.write_text(text, encoding="utf-8")
    entry = None
    try:
        entry = _sib("doc_registry").register(path, by="claude", title=f"{year}년 업무 성과 정리", kind="review", note="자동 초안")
    except Exception:
        entry = None
    job = None
    if enqueue:
        try:
            job = _sib("claude_jobs").enqueue("polish_draft", f"review-{year}", {"path": str(path), "summary": f"{year}년 업무 성과 정리"},
                                              fallback_hours=24)
        except Exception:
            job = None
    return {"path": str(path), "doc_id": (entry or {}).get("id"), "done": len(done), "jira_note": note,
            "commits": {p: sum(c.values()) for p, c in commits.items()}, "job": (job or {}).get("id")}


if __name__ == "__main__":
    print(json.dumps(build(), ensure_ascii=False))
