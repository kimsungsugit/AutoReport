from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import date, timedelta
from html import escape
from pathlib import Path
from typing import Any
import re
from hashlib import sha1
try:
    import quiet_subprocess  # Windows: git·cmd 실행 때 검은 창이 뜨지 않게
except ImportError:
    from scripts import quiet_subprocess
quiet_subprocess.install()


SCRIPT_DIR = Path(__file__).resolve().parent
WORKSPACE_ROOT = SCRIPT_DIR.parent

sys.path.insert(0, str(WORKSPACE_ROOT))
from scripts.design_system import DESIGN_CSS, CHECKLIST_JS, TABS_JS
from scripts.generate_periodic_reports import REGENERATE_BAR_HTML, REGENERATE_SCRIPT


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate startup reports for multiple projects.")
    parser.add_argument("--config", default=str(SCRIPT_DIR / "startup_projects.json"))
    parser.add_argument("--date", default=None, help="Reference date YYYY-MM-DD")
    parser.add_argument("--ai", choices=("off", "summary", "full"), default=None,
                        help="각 프로젝트 리포트의 AI 호출 정책 (기본: AUTOREPORT_AI_MODE 또는 summary)")
    return parser.parse_args()


def previous_business_day(target: date) -> date:
    current = target - timedelta(days=1)
    while current.weekday() >= 5:
        current -= timedelta(days=1)
    return current


def load_projects(config_path: Path) -> list[dict]:
    data = json.loads(config_path.read_text(encoding="utf-8"))
    projects = data.get("projects") or []
    return [item for item in projects if isinstance(item, dict) and item.get("enabled", True) and item.get("report") is not False]


def is_git_repo(path: Path) -> bool:
    return (path / ".git").exists()


def run_project_report(project: dict, report_date: str | None, ai_mode: str | None = None) -> tuple[bool, str]:
    repo_path = Path(str(project.get("path") or "")).resolve()
    # Key output on the config `name` (what every reader uses: the portfolio loader, the
    # id namespace, main(), and jira_proxy's id-prefix reconstruction). Falling back to
    # repo_path.name only when name is unset. Previously this used repo_path.name, which
    # agrees with `name` only by coincidence — when /add-project sets name != folder,
    # the report writes one dir while readers look in another → approvals never persist.
    safe_name = str(project.get("name") or repo_path.name)
    output_root = WORKSPACE_ROOT / "reports" / "projects" / safe_name
    cmd = [
        sys.executable,
        str(SCRIPT_DIR / "generate_periodic_reports.py"),
        "--repo",
        str(repo_path),
        "--output-root",
        str(output_root),
    ]
    profile = str(project.get("profile") or "").strip()
    if profile:
        cmd.extend(["--profile", profile])
    if report_date:
        cmd.extend(["--date", report_date])
    if ai_mode:
        cmd.extend(["--ai", ai_mode])
    try:
        proc = subprocess.run(cmd, text=True, capture_output=True, encoding="utf-8", errors="replace", timeout=600)
    except subprocess.TimeoutExpired:
        return False, "Timed out after 600s"
    if proc.returncode == 0:
        return True, proc.stdout.strip()
    return False, (proc.stderr.strip() or proc.stdout.strip() or "Unknown error")


def parse_markdown_sections(path: Path) -> dict[str, list[str]]:
    if not path.exists():
        return {}
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        match = re.match(r"^##\s+(.+)$", line)
        if match:
            current = match.group(1).strip()
            sections[current] = []
            continue
        if current:
            sections[current].append(line)
    return sections


_PLACEHOLDER_TOKENS = {"none", "없음", "n/a", "-", "(none)"}


def _strip_placeholders(items: list[str]) -> list[str]:
    return [x for x in items if x.strip().lower() not in _PLACEHOLDER_TOKENS]


def parse_jira_plan(path: Path) -> dict[str, object]:
    sections = parse_markdown_sections(path)

    def pick(*aliases: str) -> list[str]:
        for name in aliases:
            raw = sections.get(name)
            if not raw:
                continue
            items = [line[2:].strip() for line in raw if line.startswith("- ")]
            if items:
                return items
        return []

    task_lines = pick("Task", "상위 작업")
    completed = _strip_placeholders(pick("Completed", "완료된 작업"))
    in_progress = _strip_placeholders(pick("In Progress", "진행 중인 작업"))
    remaining = _strip_placeholders(pick("Remaining", "남은 작업", "Subtasks", "하위 작업"))
    validation = _strip_placeholders(pick("Validation", "완료 조건"))
    sprint_status = _strip_placeholders(pick("Sprint Status", "스프린트 현황"))

    task_name = ""
    task_goal = ""
    task_scope: list[str] = []
    for line in task_lines:
        # Handle both ASCII (:) and full-width (：) colons, EN/KO prefix.
        normalized = line.replace("：", ":", 1)
        if normalized.startswith(("Name:", "이름:")):
            task_name = normalized.split(":", 1)[1].strip()
        elif normalized.startswith(("Goal:", "목표:")):
            task_goal = normalized.split(":", 1)[1].strip()
        else:
            task_scope.append(line)
    return {
        "task_name": task_name,
        "task_goal": task_goal,
        "task_scope": task_scope,
        "completed": completed,
        "in_progress": in_progress,
        "remaining": remaining,
        "validation": validation,
        "sprint_status": sprint_status,
    }


def parse_next_plan(path: Path) -> dict[str, object]:
    """Parse the actual next-plan artifact used by the portfolio Task Plans tab."""
    sections = parse_markdown_sections(path)

    def pick(*aliases: str) -> list[str]:
        for name in aliases:
            raw = sections.get(name)
            if not raw:
                continue
            items = [line[2:].strip() for line in raw if line.startswith("- ")]
            items = _strip_placeholders(items)
            if items:
                return items
        return []

    summary = pick("계획 요약", "Plan Summary", "Summary")
    priority = pick("우선 작업", "Priority Actions", "Priority Work")
    mid_term = pick("중기 작업", "Mid-term Actions", "Mid-term Work")
    risks = pick("리스크", "Risks")
    return {
        "task_name": summary[0] if summary else "",
        "task_goal": summary[1] if len(summary) > 1 else (summary[0] if summary else ""),
        "task_scope": summary[:3],
        "remaining": (priority + mid_term)[:7],
        "risks": risks[:4],
    }


def merge_task_plan(next_plan: dict[str, object], jira_status: dict[str, object]) -> dict[str, object]:
    """Use next-plan for future work and Jira status only for execution evidence."""
    merged = dict(jira_status)
    for key in ("task_name", "task_goal", "task_scope", "remaining", "risks"):
        value = next_plan.get(key)
        if value:
            merged[key] = value
    return merged


_DAILY_SECTION_ALIASES: dict[str, str] = {
    # Primary facets (### subsection)
    "### \uC8FC\uC694 \uBCC0\uACBD \uC131\uACA9": "primary",
    "### Primary Change Facets": "primary",
    # Supporting facets (### subsection)
    "### \uBCF4\uC870 \uBCC0\uACBD \uC131\uACA9": "supporting",
    "### Supporting Change Facets": "supporting",
    # Executive summary (## section)
    "## \uD575\uC2EC \uC694\uC57D": "summary",
    "## Summary": "summary",
    # Source-based key changes (## section)
    "## \uC18C\uC2A4 \uAE30\uBC18 \uD575\uC2EC \uBCC0\uACBD": "source_changes",
    "## Key Source Changes": "source_changes",
}

_WORK_TYPE_PATTERNS: tuple[str, ...] = (
    r"-\s*\uC791\uC5C5 \uC720\uD615:\s*`([^`]+)`",
    r"-\s*Work Type:\s*`([^`]+)`",
)


def parse_daily_facets(path: Path) -> dict[str, object]:
    if not path.exists():
        return {"work_type": "", "primary_facets": [], "supporting_facets": [], "summary": [], "source_changes": []}

    text = path.read_text(encoding="utf-8", errors="replace")
    work_type = ""
    for pattern in _WORK_TYPE_PATTERNS:
        m = re.search(pattern, text)
        if m:
            work_type = m.group(1).strip()
            break

    primary: list[str] = []
    supporting: list[str] = []
    summary: list[str] = []
    source_changes: list[str] = []
    buckets = {
        "primary": primary,
        "supporting": supporting,
        "summary": summary,
        "source_changes": source_changes,
    }
    current: str | None = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line in _DAILY_SECTION_ALIASES:
            current = _DAILY_SECTION_ALIASES[line]
            continue
        if line.startswith("## "):
            current = None
            continue
        if current and line.startswith("- "):
            buckets[current].append(line[2:].strip())

    return {
        "work_type": work_type,
        "primary_facets": primary[:3],
        "supporting_facets": supporting[:3],
        "summary": summary[:3],
        "source_changes": source_changes[:3],
    }


def parse_automation_status(path: Path, project_name: str) -> dict[str, object]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    for item in payload.get("projects") or []:
        if str(item.get("name") or "") == project_name:
            return dict(item)
    return {}


def build_task_board(item: dict) -> str:
    plan = item.get("task_plan_data") or item.get("jira_plan_data") or {}
    daily = item.get("daily_data") or {}
    auto_status = item.get("automation_status_data") or {}
    task_name = str(plan.get("task_name") or item["name"])
    task_goal = str(plan.get("task_goal") or item["message"])
    task_scope = [str(x) for x in (plan.get("task_scope") or [])[:3]]
    completed = [str(x) for x in (plan.get("completed") or [])[:3]]
    in_progress = [str(x) for x in (plan.get("in_progress") or [])[:3]]
    remaining = [str(x) for x in (plan.get("remaining") or [])[:4]]
    validation = [str(x) for x in (plan.get("validation") or [])[:3]]
    sprint_status = [str(x) for x in (plan.get("sprint_status") or [])[:3]]
    work_type = str(daily.get("work_type") or "")
    primary_facets = [str(x) for x in (daily.get("primary_facets") or [])[:3]]
    supporting_facets = [str(x) for x in (daily.get("supporting_facets") or [])[:3]]
    summary = [str(x) for x in (daily.get("summary") or [])[:2]]
    source_changes = [str(x) for x in (daily.get("source_changes") or [])[:3]]
    task_scope_html = "".join(f"<li>{escape(x)}</li>" for x in task_scope) or "<li>No scoped items</li>"
    subtask_html = "".join(
        f"""
<li class="subtask-item">
  <label class="check-label">
  <input class="check-input" type="checkbox" data-checklist-id="{sha1((item['name'] + '::' + text).encode('utf-8')).hexdigest()[:16]}">
  <span class="check-box"></span>
  <div>
    <strong>{escape(text)}</strong>
    <span>Remaining Work: {escape(text[:72])}</span>
  </div>
  </label>
</li>
"""
        for text in remaining
    ) or '<li class="subtask-item"><span class="check-box done"></span><div><strong>No remaining tasks</strong><span>Remaining work already cleared</span></div></li>'
    validation_html = "".join(f"<li>{escape(x)}</li>" for x in validation) or "<li>Validation not defined</li>"
    sprint_html = "".join(f"<li>{escape(x)}</li>" for x in sprint_status) or "<li>Status not defined</li>"
    completed_html = "".join(f"<li>{escape(x)}</li>" for x in completed) or "<li>No completed items</li>"
    progress_html = "".join(f"<li>{escape(x)}</li>" for x in in_progress) or "<li>No in-progress items</li>"
    summary_html = "".join(f"<li>{escape(x)}</li>" for x in summary) or "<li>핵심 요약 없음</li>"
    source_change_html = "".join(f"<li>{escape(x)}</li>" for x in source_changes) or "<li>핵심 변경 파일 없음</li>"
    primary_facet_html = "".join(f'<span class="facet-chip primary">{escape(x)}</span>' for x in primary_facets) or '<span class="facet-chip primary">핵심 변경 분류 없음</span>'
    supporting_facet_html = "".join(f'<span class="facet-chip support">{escape(x)}</span>' for x in supporting_facets) or '<span class="facet-chip support">보조 변경 없음</span>'
    auto_status_text = str(auto_status.get("status") or "")
    jira_plan_link = item.get("jira_plan_link", "")
    next_plan_link = item.get("next_plan_link", "")
    auto_status_link = item.get("automation_status_link", "")
    return f"""
<section class="task-board">
  <div class="task-col parent">
    <div class="task-tag">Parent Task</div>
    {f'<div class="work-type">{escape(work_type)}</div>' if work_type else ''}
    {f'<div class="work-type">Auto Commit · {escape(auto_status_text)}</div>' if auto_status_text else ''}
    <h3>{escape(task_name)}</h3>
    <p>{escape(task_goal)}</p>
    <div class="facet-zone">
      <div class="facet-title">Primary Change Facets</div>
      <div class="facet-row">{primary_facet_html}</div>
      <div class="facet-title">Supporting Change Facets</div>
      <div class="facet-row">{supporting_facet_html}</div>
    </div>
    <div class="snapshot-block">
      <div class="facet-title">Executive Snapshot</div>
      <ul>{summary_html}</ul>
    </div>
    <div class="snapshot-block">
      <div class="facet-title">Key Source Changes</div>
      <ul>{source_change_html}</ul>
    </div>
    <ul>{task_scope_html}</ul>
  </div>
  <div class="task-col subtasks">
    <div class="task-tag">Remaining Work</div>
    <ul class="subtask-list">{subtask_html}</ul>
  </div>
  <div class="task-col result">
    <div class="task-tag">Sprint Snapshot</div>
    <div class="snapshot-block">
      <div class="facet-title">Status</div>
      <ul>{sprint_html}</ul>
    </div>
    <div class="snapshot-block">
      <div class="facet-title">Completed</div>
      <ul>{completed_html}</ul>
    </div>
    <div class="snapshot-block">
      <div class="facet-title">In Progress</div>
      <ul>{progress_html}</ul>
    </div>
    <div class="facet-title">Definition Of Done</div>
    <ul>{validation_html}</ul>
    <div class="task-links">
      {f'<a href="{escape(next_plan_link)}">Next Plan</a>' if next_plan_link else ''}
      {f'<a href="{escape(jira_plan_link)}">Jira Status</a>' if jira_plan_link else ''}
      {f'<a href="{escape(auto_status_link)}">Auto Commit Status</a>' if auto_status_link else ''}
    </div>
  </div>
</section>
"""


def _build_jira_sections(run_date: str) -> tuple[str, str]:
    """Build Jira live board + suggestions panel for portfolio dashboard."""
    try:
        from scripts.generate_periodic_reports import (
            html_jira_live_board, html_jira_suggestions_panel,
            JIRA_BOARD_SCRIPT, JIRA_SUGGESTIONS_SCRIPT,
        )
        config_path = SCRIPT_DIR / "startup_projects.json"
        if not config_path.exists():
            return "", ""
        with open(config_path, encoding="utf-8") as f:
            projects = json.load(f).get("projects", [])

        boards_html = ""
        # Dedup boards by (project_key, sprint_id, board_id): 여러 프로젝트가 같은
        # 사내 Jira sprint 를 공유할 때 보드가 중복 렌더링 되는 것을 방지.
        seen_boards: set[tuple[str, int, int]] = set()
        # Collect suggestions from all projects into ONE panel so the Epic
        # grouping shows each Epic exactly once (previously each project
        # emitted its own panel, doubling the APPL-373/APPL-418 headers).
        # Suggestion IDs are namespaced with project prefix to keep them
        # unique inside the merged list.
        merged_suggestions: list[dict[str, Any]] = []
        for pc in projects:
            jcfg = pc.get("jira") if isinstance(pc.get("jira"), dict) else None
            if not jcfg:
                continue
            board_key = (
                str(jcfg.get("project_key", "")),
                int(jcfg.get("sprint_id") or 0),
                int(jcfg.get("board_id") or 0),
            )
            if board_key not in seen_boards:
                seen_boards.add(board_key)
                boards_html += html_jira_live_board(pc)
            # Load suggestions from file
            sugg_path = WORKSPACE_ROOT / "reports" / "projects" / pc["name"] / "reports" / "jira" / f"{run_date}-jira-suggestions.json"
            if sugg_path.exists():
                with open(sugg_path, encoding="utf-8") as sf:
                    sugg_data = json.load(sf)
                proj_prefix = pc.get("name", "p")
                for s in sugg_data.get("suggestions", []) or []:
                    if isinstance(s, dict):
                        s = dict(s)  # don't mutate the on-disk copy
                        s["id"] = f"{proj_prefix}-{s.get('id', '')}"
                        s["_project"] = proj_prefix
                        merged_suggestions.append(s)
        # Cross-project suggestion dedup: when projects share a sprint (or one lacks an
        # epic_key so the full shared task list is returned), two projects can each emit
        # an identical date-based complete/transition/comment card for the same task_key,
        # and the epic-grouped panel would otherwise show it twice (a reviewer could
        # complete the same issue twice). Collapse byte-identical (task_key, type,
        # suggested_text) cards, keeping the first with its prefixed id; distinct
        # add_subtask cards (each keyed by its own repo's commit text) survive.
        if merged_suggestions:
            _seen_sig: set[tuple[str, str, str]] = set()
            _deduped: list[dict[str, Any]] = []
            for s in merged_suggestions:
                sig = (s.get("task_key", ""), s.get("type", ""), s.get("suggested_text", ""))
                if sig in _seen_sig:
                    continue
                _seen_sig.add(sig)
                _deduped.append(s)
            merged_suggestions = _deduped
        suggestions_html = html_jira_suggestions_panel(merged_suggestions, run_date) if merged_suggestions else ""

        scripts = ""
        if boards_html:
            scripts += JIRA_BOARD_SCRIPT
        if suggestions_html:
            scripts += JIRA_SUGGESTIONS_SCRIPT
        return boards_html + suggestions_html, scripts
    except Exception as exc:
        # Silent fail used to swallow real bugs (missing imports, malformed
        # JSON, etc.) and leave the Jira panels empty without explanation.
        # Surface the cause to stderr so daily-run logs capture it; the
        # caller still gets safe empty defaults so the dashboard renders.
        import traceback
        print(f"[_build_jira_sections] {exc!r}", file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        return "", ""


def render_portfolio_dashboard(run_date: str, items: list[dict]) -> str:
    history_dashboard = WORKSPACE_ROOT / "reports" / "history" / f"{run_date}-history-dashboard.html"
    history_link = history_dashboard.as_uri() if history_dashboard.exists() else ""
    jira_html, jira_scripts = _build_jira_sections(run_date)
    cards = []
    board_sections = []
    for item in items:
        status = item["status"]
        badge_class = "badge-ok" if status == "generated" else "badge-warn"
        daily_link = item.get("daily_link", "")
        dashboard_link = item.get("dashboard_link", "")
        jira_plan_link = item.get("jira_plan_link", "")
        daily = item.get("daily_data") or {}
        auto_status = item.get("automation_status_data") or {}
        work_type = str(daily.get("work_type") or "")
        primary_facets = [str(x) for x in (daily.get("primary_facets") or [])[:2]]
        supporting_facets = [str(x) for x in (daily.get("supporting_facets") or [])[:2]]
        summary = [str(x) for x in (daily.get("summary") or [])[:1]]
        source_changes = [str(x) for x in (daily.get("source_changes") or [])[:2]]
        auto_status_text = str(auto_status.get("status") or "")
        card_primary_html = "".join(f'<span class="mini-chip primary">{escape(x)}</span>' for x in primary_facets)
        card_support_html = "".join(f'<span class="mini-chip support">{escape(x)}</span>' for x in supporting_facets)
        auto_chip_html = f'<span class="mini-chip support">Auto Commit · {escape(auto_status_text)}</span>' if auto_status_text else ""
        summary_html = "".join(f"<p class=\"summary-line\">{escape(x)}</p>" for x in summary)
        source_change_html = "".join(f"<li>{escape(x)}</li>" for x in source_changes)
        cards.append(
            f"""
<section class="card">
  <div class="head">
    <div>
      <h2>{escape(item['name'])}</h2>
      <p>{escape(item['path'])}</p>
    </div>
    <span class="badge {badge_class}">{escape(status.upper())}</span>
  </div>
  {f'<p class="work-type-line">Work Type · <strong>{escape(work_type)}</strong></p>' if work_type else ''}
  <p class="message">{escape(item['message'])}</p>
  <div class="mini-facets">
    {card_primary_html}
    {card_support_html}
    {auto_chip_html}
  </div>
  {summary_html}
  <div class="source-box">
    <div class="source-title">Key Source Changes</div>
    <ul>{source_change_html or '<li>핵심 변경 파일 없음</li>'}</ul>
  </div>
  <div class="links">
    {f'<a href="{escape(dashboard_link)}">Project Dashboard</a>' if dashboard_link else ''}
    {f'<a href="{escape(daily_link)}">Daily Report</a>' if daily_link else ''}
    {f'<a href="{escape(jira_plan_link)}">Jira Status</a>' if jira_plan_link else ''}
    {f'<a href="{escape(item.get("automation_status_link",""))}">Auto Commit Status</a>' if item.get("automation_status_link","") else ''}
  </div>
</section>
"""
        )
        if status == "generated":
            board_sections.append(
                f"""
<section class="project-board">
  <div class="project-head">
    <div>
      <h2>{escape(item['name'])}</h2>
      <p>{escape(item['path'])}</p>
    </div>
    <div class="project-links">
      {f'<a href="{escape(dashboard_link)}">Open Project Dashboard</a>' if dashboard_link else ''}
      {f'<a href="{escape(jira_plan_link)}">Open Jira Status</a>' if jira_plan_link else ''}
    </div>
  </div>
  {build_task_board(item)}
</section>
"""
            )
    project_count = sum(1 for it in items if it.get("status") == "generated")
    return f"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Multi Project Startup Dashboard {run_date}</title>
  <style>
{DESIGN_CSS}
    /* --- Portfolio overrides --- */
    .badge-ok {{ background:var(--ok-bg); color:var(--ok-ink); }}
    .badge-warn {{ background:var(--warn-bg); color:var(--warn-ink); }}
    .task-board {{ grid-template-columns:1.1fr 1.1fr .9fr; }}
  </style>
</head>
<body>
  <a href="#main-content" class="skip-link">Skip to content</a>
  <button class="theme-toggle" id="theme-toggle" onclick="toggleTheme()">Light</button>
  <div id="jira-toast" class="jira-toast"></div>
  <div class="wrap" id="main-content">
    <section class="hero">
      <h1>Multi Project Startup Dashboard</h1>
      <p>{escape(run_date)} portfolio summary for {project_count} repositories.</p>
      {f'<div class="hero-links"><a href="{escape(history_link)}">Open History Dashboard</a></div>' if history_link else ''}
    </section>
    {REGENERATE_BAR_HTML}
    <nav class="tab-nav" role="tablist" aria-label="Portfolio sections" data-tab-group="portfolio">
      <button class="tab-button" role="tab" data-tab-group="portfolio" data-tab="overview" id="tab-btn-overview" aria-selected="true" aria-controls="tab-panel-overview" tabindex="0">Overview</button>
      <button class="tab-button" role="tab" data-tab-group="portfolio" data-tab="jira"     id="tab-btn-jira"     aria-selected="false" aria-controls="tab-panel-jira"     tabindex="-1">Jira &amp; Gantt</button>
      <button class="tab-button" role="tab" data-tab-group="portfolio" data-tab="plans"    id="tab-btn-plans"    aria-selected="false" aria-controls="tab-panel-plans"    tabindex="-1">Task Plans</button>
    </nav>
    <section class="tab-panel is-active" data-tab-group="portfolio" data-tab="overview" role="tabpanel" id="tab-panel-overview" aria-labelledby="tab-btn-overview">
      <h2 class="section-title">Project Status Cards</h2>
      <div class="grid">
        {"".join(cards)}
      </div>
    </section>
    <section class="tab-panel" data-tab-group="portfolio" data-tab="jira" role="tabpanel" id="tab-panel-jira" aria-labelledby="tab-btn-jira" hidden>
      {jira_html or '<p class="section-copy">연결된 Jira 보드가 없습니다.</p>'}
    </section>
    <section class="tab-panel" data-tab-group="portfolio" data-tab="plans" role="tabpanel" id="tab-panel-plans" aria-labelledby="tab-btn-plans" hidden>
      <h2 class="section-title">Portfolio Task Boards</h2>
      <p class="section-copy">Use each parent task as the Jira task draft, then create the listed subtasks and close them against the shown completion criteria.</p>
      <div class="portfolio-grid">
        {"".join(board_sections)}
      </div>
    </section>
  </div>
{CHECKLIST_JS}
{TABS_JS}
<script>window.__JIRA_PORTFOLIO__ = true;</script>
{jira_scripts}
{REGENERATE_SCRIPT}
<script>
(function() {{
  const btn = document.getElementById('theme-toggle');
  const saved = localStorage.getItem('dashboard-theme');
  if (saved) {{
    document.documentElement.setAttribute('data-theme', saved);
    btn.textContent = saved === 'dark' ? 'Light' : 'Dark';
  }} else {{
    const isDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
    btn.textContent = isDark ? 'Light' : 'Dark';
  }}
  window.toggleTheme = function() {{
    const current = document.documentElement.getAttribute('data-theme');
    const isDark = current === 'dark' || (!current && window.matchMedia('(prefers-color-scheme: dark)').matches);
    const next = isDark ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    localStorage.setItem('dashboard-theme', next);
    btn.textContent = next === 'dark' ? 'Light' : 'Dark';
  }};
}})();
</script>
</body>
</html>"""


def main() -> int:
    try:
        from dotenv import load_dotenv
        load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    except ImportError:
        pass

    args = parse_args()
    config_path = Path(args.config)
    projects = load_projects(config_path)
    run_date = args.date or date.today().isoformat()
    run_day = date.fromisoformat(run_date)
    automation_day = previous_business_day(run_day).isoformat()
    automation_json = WORKSPACE_ROOT / "reports" / "automation_status" / f"{automation_day}-auto-commit-push.json"
    automation_html = WORKSPACE_ROOT / "reports" / "automation_status" / f"{automation_day}-auto-commit-push.html"
    items: list[dict] = []

    for project in projects:
        name = str(project.get("name") or Path(str(project.get("path") or "")).name or "project")
        repo_path = Path(str(project.get("path") or "")).resolve()
        if not repo_path.exists():
            items.append({"name": name, "path": str(repo_path), "status": "skipped", "message": "Path does not exist."})
            continue
        if not is_git_repo(repo_path):
            items.append({"name": name, "path": str(repo_path), "status": "skipped", "message": "Git repository not found. Reports will start once this folder is committed or cloned as a git repo."})
            continue

        ok, message = run_project_report(project, args.date, args.ai)
        output_root = WORKSPACE_ROOT / "reports" / "projects" / name
        dashboard = output_root / "reports" / "dashboard" / f"{run_date}-startup-dashboard.html"
        daily = output_root / "reports" / "daily_brief" / f"{run_date}-daily-report.html"
        daily_md = output_root / "reports" / "daily_brief" / f"{run_date}-daily-report.md"
        jira_plan = output_root / "reports" / "jira" / f"{run_date}-jira-status.html"
        jira_plan_md = output_root / "reports" / "jira" / f"{run_date}-jira-status.md"
        next_plan = output_root / "reports" / "plans" / f"{run_date}-next-plan.html"
        next_plan_md = output_root / "reports" / "plans" / f"{run_date}-next-plan.md"
        jira_status_data = parse_jira_plan(jira_plan_md)
        next_plan_data = parse_next_plan(next_plan_md)
        items.append(
            {
                "name": name,
                "path": str(repo_path),
                "status": "generated" if ok else "skipped",
                "message": "Reports generated successfully." if ok else message,
                "dashboard_link": dashboard.as_uri() if dashboard.exists() else "",
                "daily_link": daily.as_uri() if daily.exists() else "",
                "jira_plan_link": jira_plan.as_uri() if jira_plan.exists() else "",
                "next_plan_link": next_plan.as_uri() if next_plan.exists() else "",
                "jira_plan_data": jira_status_data,
                "task_plan_data": merge_task_plan(next_plan_data, jira_status_data),
                "daily_data": parse_daily_facets(daily_md),
                "automation_status_link": automation_html.as_uri() if automation_html.exists() else "",
                "automation_status_data": parse_automation_status(automation_json, name),
            }
        )

    output = WORKSPACE_ROOT / "reports" / "portfolio" / f"{run_date}-multi-project-dashboard.html"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render_portfolio_dashboard(run_date, items), encoding="utf-8")

    print("Generated multi-project dashboard:")
    print(output)
    for item in items:
        print(f"{item['name']}: {item['status']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
