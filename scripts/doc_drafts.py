"""일정 기반 문서 초안 자동 작성.

Jira 일정 중 문서 산출물로 보이는 작업(보고서, 계획서, 설계서, 회의록 등)이 마감 7일 안으로 들어오거나
이미 진행 중이면 reports/drafts/<이슈키>.md 초안을 한 번 만든다. 사실(작업 정보, 관련 커밋, 메일 확장 활동)만
채운 규칙 템플릿이 기본이고, AI 모드가 켜져 있으면 Gemini 1회로 본문을 다듬는다. 어디에도 올리지 않는다.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent
for p in (SCRIPTS_DIR, REPO_ROOT):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

DRAFTS_DIR = REPO_ROOT / "reports" / "drafts"
TASKS_JSON = REPO_ROOT / "reports" / "schedule" / "tasks.json"
ACTIVITY_DIR = REPO_ROOT / "reports" / "activity"
PROJECTS_JSON = SCRIPTS_DIR / "startup_projects.json"
DOC_RE = re.compile(r"보고서|문서|계획서|설계서|매뉴얼|메뉴얼|제안서|결과서|회의록|명세|사양서|가이드|리포트|검토서|성적서|산출물|교육\s*자료|발표\s*자료|자료\s*정리")
TEMPLATES = [
    (re.compile(r"회의록"), ["일시와 참석자", "안건", "논의 내용", "결정 사항", "할 일"]),
    (re.compile(r"계획서|제안서"), ["목적", "범위", "추진 일정", "역할 분담", "위험과 대응"]),
    (re.compile(r"설계서|명세|사양서"), ["개요", "요구 사항", "구조", "인터페이스", "검증 방법"]),
    (re.compile(r"매뉴얼|메뉴얼|가이드|교육"), ["목적", "준비 사항", "절차", "자주 생기는 문제"]),
    (re.compile(r"보고서|결과서|리포트|성적서|검토서"), ["개요", "진행 내용", "결과", "이슈", "다음 계획"]),
]
DEFAULT_SECTIONS = ["개요", "내용", "일정", "참고"]


def load_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def is_doc_task(item: dict[str, Any]) -> bool:
    return item.get("type") == "task" and item.get("status") != "done" and bool(DOC_RE.search(str(item.get("summary") or "")))


def due_for_draft(item: dict[str, Any], today: date, horizon: int = 7) -> bool:
    end, start = item.get("end") or "", item.get("start") or ""
    if end and end <= (today + timedelta(days=horizon)).isoformat():
        return True
    return bool(start and start <= today.isoformat()) or item.get("status") == "in_progress"


def sections_for(summary: str) -> list[str]:
    for pattern, sections in TEMPLATES:
        if pattern.search(summary):
            return sections
    return DEFAULT_SECTIONS


def _git_log(path: Path, args: list[str]) -> list[str]:
    try:
        out = subprocess.run(["git", "-C", str(path), "log", "--all", "--no-merges", "--date=short", "--pretty=format:%ad %s", *args],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [line for line in out.splitlines() if line.strip() and " chore(auto)" not in line]


def related_commits(key: str, projects: list[dict[str, Any]] | None = None, limit: int = 15,
                    item: dict[str, Any] | None = None) -> list[str]:
    """이슈 키가 들어간 커밋. 없으면 그 작업의 프로젝트에서 작업 기간에 있었던 커밋을 참고로 쓴다."""
    projects = projects if projects is not None else load_json(PROJECTS_JSON, {}).get("projects", [])
    found: list[str] = []
    live = [p for p in projects if p.get("enabled", True) and (Path(str(p.get("path") or "")) / ".git").exists()]
    for project in live:
        found += [f"{line} ({project.get('name')})" for line in _git_log(Path(str(project["path"])), [f"--grep={key}", "-n", str(limit)])]
    if not found and item and item.get("project"):
        target = next((p for p in live if str(p.get("name") or "").lower() == str(item["project"]).lower()), None)
        if target:
            window = [f"--since={item['start']} 00:00"] if item.get("start") else []
            window += [f"--until={item['end']} 23:59"] if item.get("end") else []
            found = [f"{line} ({target.get('name')}, 작업 기간 커밋)" for line in _git_log(Path(str(target["path"])), [*window, "-n", str(limit)])]
    return sorted(found, reverse=True)[:limit]


def related_activity(key: str, days: int = 60, today: date | None = None) -> list[str]:
    today = today or date.today()
    out = []
    for offset in range(days):
        day = (today - timedelta(days=offset)).isoformat()
        path = ACTIVITY_DIR / f"{day}.jsonl"
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            blob = json.dumps(event.get("metadata") or {}, ensure_ascii=False) + str(event.get("title") or "")
            if key in blob:
                out.append(f"{day} {event.get('title', '')}")
    return out[:15]


def build_draft(item: dict[str, Any], commits: list[str], activity: list[str]) -> str:
    summary = str(item.get("summary") or "")
    lines = [f"# {summary}", "",
             f"Jira {item.get('key')}, 기간 {item.get('start') or '?'} ~ {item.get('end') or '?'}"
             + (f", 상위 {item.get('epic_summary')}" if item.get("epic_summary") else ""),
             f"초안 작성 {datetime.now().strftime('%Y-%m-%d %H:%M')}, 자동 작성이므로 내용을 확인하고 고쳐 쓰세요.", ""]
    for name in sections_for(summary):
        lines += [f"## {name}", "", "- (작성)", ""]
    if commits:
        lines += ["## 참고: 관련 커밋", ""] + [f"- {c}" for c in commits] + [""]
    if activity:
        lines += ["## 참고: 관련 메일·일정 활동", ""] + [f"- {a}" for a in activity] + [""]
    return "\n".join(lines).rstrip() + "\n"


def polish_with_ai(item: dict[str, Any], draft: str) -> str:
    """추론 대체: Claude 가 시간 안에 못 다듬은 초안만 gemini-4-hydrogen 으로 다듬는다."""
    prompt = ("아래 문서 초안의 '(작성)' 부분을 참고 자료에 있는 사실만으로 채워라. 모르는 내용은 '(확인 필요)'로 둔다. "
              "제목과 절 구성은 그대로 두고 Markdown 으로만 답한다.\n\n" + draft)
    text = _sib("llm_models").generate("reasoning", prompt, max_tokens=4000)
    if text.startswith("```"):
        text = text.strip("`").split("\n", 1)[-1].strip()
    return text if text.startswith("#") else ""


def _sib(name: str):
    import importlib
    import sys as _sys

    for full in (f"scripts.{name}", name):
        if full in _sys.modules:
            return _sys.modules[full]
    try:
        return importlib.import_module(f"scripts.{name}")
    except ImportError:
        return importlib.import_module(name)


def list_drafts() -> list[dict[str, Any]]:
    if not DRAFTS_DIR.exists():
        return []
    out = []
    for path in sorted(DRAFTS_DIR.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)[:20]:
        first = path.read_text(encoding="utf-8", errors="replace").splitlines()[:1]
        out.append({"key": path.stem, "title": first[0].lstrip("# ").strip() if first else path.stem,
                    "updated_at": datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="minutes")})
    return out


def run(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="일정 기반 문서 초안")
    parser.add_argument("--auto", action="store_true", help="새로 대상이 된 작업만, AI 모드 설정을 따름")
    parser.add_argument("--ai", action="store_true", help="Gemini 로 본문 다듬기")
    parser.add_argument("--key", help="이 작업 하나만 (이미 있어도 다시 작성)")
    args = parser.parse_args(argv)
    today = date.today()
    items = [it for it in load_json(TASKS_JSON, {}).get("items", []) if is_doc_task(it)]
    if args.key:
        items = [it for it in items if it.get("key") == args.key]
    else:
        items = [it for it in items if due_for_draft(it, today) and not (DRAFTS_DIR / f"{it['key']}.md").exists()]
    use_ai = args.ai or (args.auto and os.environ.get("AUTOREPORT_AI_MODE", "summary") != "off")
    try:
        import claude_jobs

        to_claude = use_ai and not args.ai and claude_jobs.preference() == "claude"
    except Exception:
        claude_jobs, to_claude = None, False
    made = []
    for item in items[:5]:
        draft = build_draft(item, related_commits(item["key"], item=item), related_activity(item["key"]))
        if use_ai and not to_claude:
            try:
                draft = polish_with_ai(item, draft) or draft
            except Exception:
                pass
        DRAFTS_DIR.mkdir(parents=True, exist_ok=True)
        target = DRAFTS_DIR / f"{item['key']}.md"
        target.write_text(draft, encoding="utf-8")
        try:
            from doc_registry import register

            register(target, by="claude", title=str(item.get("summary") or item["key"]), kind="draft",
                     note="일정 기반 초안" + (" (AI)" if use_ai else ""))
        except Exception:
            pass
        if to_claude:
            claude_jobs.enqueue("polish_draft", item["key"], {"path": str(target), "summary": str(item.get("summary") or ""),
                                                             "start": item.get("start", ""), "end": item.get("end", "")})
        made.append(item["key"])
    if made:
        try:
            from notify import send_notification

            send_notification(f"문서 초안 {len(made)}건 작성", ", ".join(made) + " 초안을 킴스 허브에서 확인하세요.", priority=2, tags=["memo"])
        except Exception:
            pass
        print("drafts: " + ", ".join(made))
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
