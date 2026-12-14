from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha1
from pathlib import Path
from typing import Any
from urllib import parse as urllib_parse
from urllib import request as urllib_request
from urllib.parse import urlparse
from html import escape
try:
    import quiet_subprocess  # Windows: git·cmd 실행 때 검은 창이 뜨지 않게
except ImportError:
    from scripts import quiet_subprocess
quiet_subprocess.install()

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import config
from scripts.design_system import (
    DESIGN_CSS,
    SVG_PALETTE, SVG_BG_DARK, SVG_STROKE, SVG_TEXT_DARK, SVG_TEXT_DARKER,
    SVG_TEXT_LIGHT, SVG_TEXT_MUTED, SVG_TEXT_ACCENT, SVG_IMPACT_STROKE,
    SVG_SUBTITLE_TINTS, svg_text_color_for,
    SVG_SUB_ON_DARK, SVG_SUB_ON_WARM, SVG_META_LIGHT,
)


def load_get_adapter():
    module_path = REPO_ROOT / "workflow" / "llm_adapters.py"
    spec = importlib.util.spec_from_file_location("workflow_llm_adapters", module_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Unable to load adapter module from {module_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.get_adapter


get_adapter = load_get_adapter()


# AI 호출 정책. off = 규칙 기반만, summary = 새 커밋이 있을 때만 요약(기본),
# full = 예전처럼 매번 호출. CLI --ai 가 우선이고 없으면 AUTOREPORT_AI_MODE.
AI_MODES = ("off", "summary", "full")
_AI_MODE = "summary"
_TEAM_ANALYSIS_CACHE: dict[str, dict[str, list[str]]] = {}


def set_ai_mode(mode: str | None) -> str:
    global _AI_MODE
    candidate = (mode or os.environ.get("AUTOREPORT_AI_MODE", "") or "summary").strip().lower()
    _AI_MODE = candidate if candidate in AI_MODES else "summary"
    return _AI_MODE


def get_ai_mode() -> str:
    return _AI_MODE


def compact_json(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def llm_policy(report_type: str, payload: dict[str, Any]) -> tuple[bool, bool, str]:
    """Return (use LLM for sections, use LLM for team analysis, skip reason)."""
    mode = get_ai_mode()
    if mode == "off":
        return False, False, "AI off 모드"
    if mode == "full":
        return True, True, ""
    has_commits = int(payload.get("commit_count") or 0) > 0
    if not has_commits:
        return False, False, "새 커밋 없음"
    if report_type.startswith("jira"):
        # Jira 문서의 사실 필드는 어차피 sprint_tasks 로 덮어쓰므로 요약 모드에서는 규칙 기반.
        return False, True, "Jira 문서는 규칙 기반"
    return True, True, ""


def _team_cache_key(payload: dict[str, Any]) -> str:
    return "|".join(str(payload.get(k) or "") for k in ("repository", "window_start", "window_end"))


# Sprint-wide git evidence window. 50 was far too small for active repos (a 5-month
# sprint on CyberSecurity has 600+ commits), which silently starved Rule 1/2 of evidence.
_GIT_EVIDENCE_CAP = 1500

# Dashboard suggestion cap. 10 was set when a sprint held a dozen tasks; a sprint
# with hundreds of issues silently dropped most cards (only the log showed it), so
# a whole week of finished work could stay invisible. Per-project override:
# startup_projects.json → jira.max_suggestions.
_DEFAULT_MAX_SUGGESTIONS = 60
_MAX_SUGGESTIONS_LIMIT = 300


def _resolve_max_suggestions(payload: dict[str, Any], explicit: int | None) -> int:
    """Cap size: explicit argument > project config > default, clamped to 1..300."""
    value = explicit
    if value is None:
        cfg = payload.get("jira_config")
        if isinstance(cfg, dict):
            raw = cfg.get("max_suggestions")
            if raw is not None:
                try:
                    value = int(raw)
                except (TypeError, ValueError):
                    value = None
    if value is None:
        value = _DEFAULT_MAX_SUGGESTIONS
    return max(1, min(int(value), _MAX_SUGGESTIONS_LIMIT))


def _drop_if_expired(
    data: dict[str, Any], reference_day: date | None = None
) -> dict[str, Any]:
    """Return {} if the sprint window already ended — avoids leaking stale Jira data
    into reports when the next sprint hasn't been opened on the server side yet."""
    if not data:
        return data
    sprint = data.get("sprint") or {}
    end = sprint.get("end")
    if not end:
        return data
    try:
        if date.fromisoformat(end) < (reference_day or date.today()):
            return {}
    except (ValueError, TypeError):
        pass
    return data


def _log_swallowed(context: str, exc: BaseException) -> None:
    """Surface an otherwise-swallowed exception on stderr so scheduler.log captures it.

    The Jira pipeline's #1 failure mode is silent: a config/fetch/git failure degrades
    to empty sprint_tasks → "0 suggestions / empty board" with zero trace, which is hard
    to distinguish from a legitimately-empty sprint. Logging here keeps the safe fallback
    behavior but makes the cause diagnosable (mirrors html_jira_live_board's stderr log).
    """
    import sys
    print(f"[autoreport:{context}] swallowed {type(exc).__name__}: {exc}", file=sys.stderr)


def load_sprint_tasks(repo_root: Path | None = None) -> dict[str, Any]:
    """Load sprint task definitions via TaskProvider.

    Uses JiraApiTaskProvider if JIRA_URL/JIRA_TOKEN are set,
    otherwise falls back to sprint_tasks.json. Expired sprints are dropped.

    When repo_root is given, looks up that repo's project entry in
    startup_projects.json and passes its `jira` config (project_key, sprint_id)
    to the provider. Without this, get_task_provider() falls back to
    sprint_id=None and returns an empty sprint.
    """
    project_config: dict[str, Any] | None = None
    if repo_root is not None:
        try:
            cfg_path = Path(__file__).resolve().parent / "startup_projects.json"
            if cfg_path.exists():
                target = str(repo_root.resolve()).replace("\\", "/").lower()
                with open(cfg_path, encoding="utf-8") as _f:
                    for _proj in json.load(_f).get("projects", []) or []:
                        _pp_raw = str(_proj.get("path") or "").strip()
                        if not _pp_raw:
                            continue
                        try:
                            _pp = str(Path(_pp_raw).resolve()).replace("\\", "/").lower()
                        except OSError:
                            continue
                        if _pp == target and isinstance(_proj.get("jira"), dict):
                            project_config = _proj
                            break
        except Exception as exc:
            _log_swallowed("load_sprint_tasks/config", exc)
            project_config = None
    try:
        task_provider_path = REPO_ROOT / "workflow" / "task_provider.py"
        spec = importlib.util.spec_from_file_location("task_provider", task_provider_path)
        if spec and spec.loader:
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return _drop_if_expired(mod.get_task_provider(project_config).get_tasks())
    except Exception as exc:
        _log_swallowed("load_sprint_tasks/provider", exc)
    # Direct fallback
    path = Path(__file__).resolve().parent / "sprint_tasks.json"
    if not path.exists():
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            return _drop_if_expired(json.load(f))
    except (json.JSONDecodeError, OSError):
        return {}


def _project_jira_for_repo(repo_root: Path) -> dict[str, Any] | None:
    """Find the jira config for `repo_root` in startup_projects.json.

    Why: load_sprint_tasks() returns global fallback data (Release_claude의 APPL sprint),
    which previously leaked into every project's report regardless of jira configuration.
    Returns the project's `jira` dict if configured, else None — None means "this repo
    has no Jira and should not have sprint_tasks injected".
    """
    try:
        cfg_path = Path(__file__).resolve().parent / "startup_projects.json"
        if not cfg_path.exists():
            return None
        target = str(repo_root.resolve()).replace("\\", "/").lower()
        with open(cfg_path, encoding="utf-8") as f:
            data = json.load(f)
        for proj in data.get("projects", []) or []:
            proj_path_raw = str(proj.get("path") or "").strip()
            if not proj_path_raw:
                continue
            try:
                proj_path = str(Path(proj_path_raw).resolve()).replace("\\", "/").lower()
            except OSError:
                continue
            if proj_path == target:
                jira = proj.get("jira")
                return jira if isinstance(jira, dict) else None
    except Exception as exc:
        _log_swallowed("_project_jira_for_repo", exc)
        return None
    return None


def _keyword_pattern(keyword: str) -> re.Pattern[str]:
    """Build a word-boundary-aware regex for a keyword.

    Hyphens and underscores in keywords are treated as flexible
    separators so that e.g. ``github-actions`` matches ``github actions``,
    ``github-actions``, and ``github_actions``.  Short keywords (<=2 chars)
    always require word boundaries to avoid false positives
    (e.g. ``ci`` matching ``spe*ci*fication``).
    """
    # Split on hyphens/underscores, escape each part, rejoin with flexible separator
    parts = re.split(r"[-_]", keyword)
    normalized = r"[-_ ]?".join(re.escape(p) for p in parts)
    return re.compile(rf"(?<![a-z0-9]){normalized}(?![a-z0-9])", re.IGNORECASE)


def _parse_keywords(raw_keywords: list) -> list[dict[str, Any]]:
    """Normalize keywords to [{word, weight, pattern}] format.

    Supports both old format (list of strings) and new format
    (list of {word, weight} dicts).
    """
    result = []
    for kw in raw_keywords:
        if isinstance(kw, str):
            result.append({"word": kw.lower(), "weight": 1, "pattern": _keyword_pattern(kw)})
        elif isinstance(kw, dict):
            word = str(kw.get("word", "")).lower()
            weight = int(kw.get("weight", 1))
            if word:
                result.append({"word": word, "weight": weight, "pattern": _keyword_pattern(word)})
    return result


def match_commits_to_tasks(
    commits: list[dict[str, str]],
    changed_files: list[str],
    sprint_data: dict[str, Any],
    report_date: date,
) -> list[dict[str, Any]]:
    """Match commits and changed files to sprint tasks by weighted keywords."""
    tasks = sprint_data.get("tasks") or []
    if not tasks:
        return []
    search_text = " ".join(
        [c.get("subject", "") for c in commits]
        + changed_files
    ).lower()
    matched = []
    for task in tasks:
        try:
            task_start = date.fromisoformat(task["start"])
            task_end = date.fromisoformat(task["end"])
        except (ValueError, KeyError) as exc:
            print(f"[WARN] task {task.get('key', '?')} 날짜 파싱 실패: {exc}")
            continue
        # subtask status 집계
        subtasks = task.get("subtasks", [])
        subtask_done = sum(1 for s in subtasks if s.get("status") == "done")
        subtask_total = len(subtasks)
        # Status 결정: Jira 의 실제 상태(`task['status']`)가 있으면 그것을 우선.
        # Why: 이전엔 날짜만으로 재할당해서 end_date < today 인 in_progress 작업이
        # 강제로 "완료" 가 되어 Rule 2 (기한 초과 완료 제안) 가 종료일 다음날부터
        # 절대 발동 안 되는 구조 버그가 있었다. Jira 상태를 신뢰하고, 그 정보가
        # 없을 때만 날짜 기반 fallback.
        jira_status = (task.get("status") or "").strip().lower()
        _jira_kor = {"done": "완료", "in_progress": "진행 중", "pending": "예정"}
        if jira_status in _jira_kor:
            status = _jira_kor[jira_status]
        else:
            if report_date < task_start:
                status = "예정"
            elif report_date > task_end:
                status = "완료"
            elif subtask_total > 0 and subtask_done == subtask_total:
                status = "완료"
            else:
                status = "진행 중"
        kw_entries = _parse_keywords(task.get("keywords", []))
        weighted_score = sum(
            entry["weight"] for entry in kw_entries
            if entry["pattern"].search(search_text)
        )
        related_commits = [
            c["subject"] for c in commits
            if any(entry["pattern"].search(c.get("subject", "")) for entry in kw_entries)
        ]
        matched.append({
            "key": task["key"],
            "title": task["title"],
            "start": task["start"],
            "end": task["end"],
            "status": status,
            "subtasks": subtasks,
            "hit_count": weighted_score,
            "related_commits": related_commits[:5],
            "subtask_progress": f"{subtask_done}/{subtask_total}",
            # Preserve Epic so downstream board grouping + shared-sprint isolation
            # work. Previously dropped → payload sprint_tasks had no epic_key, so
            # every task collapsed into "No Epic" and epic scoping was impossible.
            "epic_key": task.get("epic_key", ""),
            "epic_summary": task.get("epic_summary", ""),
        })
    matched.sort(key=lambda x: x["hit_count"], reverse=True)
    return matched


def _scope_tasks_to_epic(tasks: list[dict[str, Any]], epic_scope: str) -> list[dict[str, Any]]:
    """Restrict tasks to a single 큰틀(Epic) for shared-sprint isolation.

    Several projects (CyberSecurity, Release_claude) share one APPL sprint; without
    this, each project's report body + suggestions show the *other* project's tasks.

    No-op when epic_scope is empty OR when no task carries an epic_key (e.g. the local
    sprint_tasks.json fallback doesn't populate epics) — so non-Jira projects relying
    on the fallback aren't wiped to an empty board.
    """
    if not epic_scope or not any(t.get("epic_key") for t in tasks):
        return list(tasks)
    return [t for t in tasks if t.get("epic_key") == epic_scope]


FIELD_SEP = "\x1f"
DEFAULT_EXCLUDED_TOP_LEVEL_DIRS = {
    "TResultParser",
    "backup_before_split",
    "backup_phase_a",
    "my_lin_gateway_251118_bakup",
    "report",
    "reports",
    "output",
    "jenkins_reports_http_192.168.110.40_7000_job_HDPDM01_PDS64_RD_lastSuccessfulBuild_20260119_115031",
    "jenkins_reports_http_192.168.110.40_7000_job_KJPDS02_DV_lastSuccessfulBuild_20260119_115122",
}

REPORT_DEPRIORITIZED_TOP_LEVEL_DIRS = {
    "stremlit_",
}
IGNORED_PATH_SEGMENTS = {
    ".svn",
    ".vs",
    "__pycache__",
    ".pytest_cache",
    ".codex_tmp",
}


@dataclass
class Commit:
    short_hash: str
    authored_at: str
    author: str
    subject: str


@dataclass
class ReportWindow:
    start: date
    end: date
    label: str


def run_git(repo_root: Path, args: list[str], check: bool = True) -> str:
    proc = subprocess.run(
        ["git", "-c", f"safe.directory={repo_root}", *args],
        cwd=repo_root,
        text=True,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if check and proc.returncode != 0:
        message = proc.stderr.strip() or proc.stdout.strip() or "git command failed"
        raise RuntimeError(f"{' '.join(args)}: {message}")
    return proc.stdout.strip()


def detect_repo_root(start: Path) -> Path:
    return Path(run_git(start, ["rev-parse", "--show-toplevel"]))


def detect_branch(repo_root: Path) -> str:
    return run_git(repo_root, ["branch", "--show-current"])


def detect_remote_url(repo_root: Path) -> str:
    url = run_git(repo_root, ["remote", "get-url", "origin"], check=False)
    return url or "-"


def detect_upstream(repo_root: Path) -> str | None:
    upstream = run_git(repo_root, ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}"], check=False)
    return upstream or None


def ahead_behind(repo_root: Path, upstream: str | None) -> tuple[int, int] | None:
    if not upstream:
        return None
    counts = run_git(repo_root, ["rev-list", "--left-right", "--count", f"{upstream}...HEAD"], check=False)
    if not counts:
        return None
    left, right = counts.split()
    return int(right), int(left)


def parse_commits(raw: str) -> list[Commit]:
    commits: list[Commit] = []
    for line in raw.splitlines():
        if not line.strip():
            continue
        parts = line.split(FIELD_SEP)
        if len(parts) != 4:
            continue
        commits.append(Commit(parts[0], parts[1], parts[2], parts[3]))
    return commits


def get_commits(repo_root: Path, branch: str, start_day: date, end_day: date) -> list[Commit]:
    start_iso = datetime.combine(start_day, time.min).isoformat()
    end_iso = datetime.combine(end_day + timedelta(days=1), time.min).isoformat()
    raw = run_git(
        repo_root,
        ["log", branch, f"--since={start_iso}", f"--until={end_iso}", f"--pretty=format:%h{FIELD_SEP}%ad{FIELD_SEP}%an{FIELD_SEP}%s", "--date=iso"],
        check=False,
    )
    return parse_commits(raw)


def _commit_url(remote_url: str, full_hash: str) -> str:
    """Build a human-facing commit URL without assuming the commit is pushed yet."""
    cleaned = (remote_url or "").strip()
    if not cleaned or cleaned == "-":
        return ""
    if cleaned.endswith(".git"):
        cleaned = cleaned[:-4]
    if cleaned.startswith("git@") and ":" in cleaned:
        host_path = cleaned[4:]
        host, path = host_path.split(":", 1)
        cleaned = f"https://{host}/{path}"
    if not cleaned.startswith(("http://", "https://")):
        return ""
    return f"{cleaned.rstrip('/')}/commit/{full_hash}"


_EXECUTABLE_VALIDATION_COMMAND_RE = re.compile(
    r"(?i)(?:^|[:：]\s*|[`'\"])(?:"
    r"(?:python\s+-m\s+)?pytest\b|python\s+-m\s+unittest\b|"
    r"python\s+-m\s+compileall\b|npm(?:\.cmd)?\s+(?:run\s+)?test\b|"
    r"dotnet\s+test\b|node\s+--check\b|ruff\b|mypy\b|"
    r"cargo\s+test\b|go\s+test\b|mvn\s+test\b|gradle(?:w)?\s+test\b)"
)


def _is_executable_validation_line(value: Any) -> bool:
    """Reject headings and analysis prose; keep only an executable command line."""
    return bool(_EXECUTABLE_VALIDATION_COMMAND_RE.search(str(value or "").strip()))


def collect_commit_evidence(
    repo_root: Path,
    commits: list[Commit],
    remote_url: str,
    github_meta: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Preserve commit-level evidence for plans and Jira traceability.

    The legacy payload kept only the short hash and subject, so Jira proposals lost
    the commit body, changed files, validation notes, and even the exact SHA.  This
    collector deliberately uses local git as the source of truth; remote availability
    is recorded separately because a valid local commit may still be awaiting push.
    """
    remote_shas = {
        str(item.get("sha") or "")[:7]
        for item in ((github_meta or {}).get("commits") or [])
        if item.get("sha")
    }
    evidence: list[dict[str, Any]] = []
    for commit in commits[:20]:
        raw = run_git(
            repo_root,
            ["show", "-s", "--format=%H%x1f%B", commit.short_hash],
            check=False,
        )
        full_hash, _, body = raw.partition(FIELD_SEP)
        full_hash = full_hash.strip() or commit.short_hash
        body = body.strip()
        files_raw = run_git(
            repo_root,
            ["diff-tree", "--no-commit-id", "--name-only", "-r", full_hash],
            check=False,
        )
        files = [line.strip() for line in files_raw.splitlines() if line.strip()]
        numstat_raw = run_git(
            repo_root,
            ["show", "--numstat", "--format=", full_hash],
            check=False,
        )
        added = deleted = 0
        for line in numstat_raw.splitlines():
            parts = line.split("\t", 2)
            if len(parts) != 3:
                continue
            if parts[0].isdigit():
                added += int(parts[0])
            if parts[1].isdigit():
                deleted += int(parts[1])
        jira_keys = sorted(set(re.findall(
            r"\b[A-Z][A-Z0-9]+-[0-9]+\b",
            f"{commit.subject}\n{body}",
        )))
        body_lines = [
            re.sub(r"^[\s*+-]+", "", line).strip()
            for line in body.splitlines()
            if line.strip()
        ]
        validation = [
            line for line in body_lines
            if _is_executable_validation_line(line)
        ][:12]
        validation_environment = []
        for line in body_lines:
            match = re.match(
                r"(?i)^(?:validation environment|test environment|environment|"
                r"검증 환경|테스트 환경|실행 환경)\s*[:：]\s*(.+)$",
                line,
            )
            if match and match.group(1).strip():
                validation_environment.append(match.group(1).strip())
        executed_validation: list[dict[str, str]] = []
        verification_plan: list[dict[str, str]] = []
        try:
            from workflow.jira_planning import parse_validation_evidence

            validation_inputs = [
                {
                    "text": line,
                    "environment": "; ".join(validation_environment),
                }
                for line in validation
            ]
            executed_validation, verification_plan = parse_validation_evidence(
                validation_inputs,
                source=f"commit:{full_hash}",
            )
        except (ImportError, TypeError, ValueError) as exc:
            _log_swallowed("collect_commit_evidence/validation", exc)
        evidence.append({
            "hash": full_hash,
            "short_hash": full_hash[:7],
            "time": commit.authored_at,
            "author": commit.author,
            "subject": commit.subject,
            "body": body,
            "url": _commit_url(remote_url, full_hash),
            "remote_synced": full_hash[:7] in remote_shas,
            "files": files[:80],
            "added_lines": added,
            "deleted_lines": deleted,
            "jira_keys": jira_keys,
            "validation": validation,
            "executed_validation": executed_validation,
            "verification_plan": verification_plan,
            "validation_environment": validation_environment,
        })
    return evidence


def get_changed_files(repo_root: Path, branch: str, start_day: date, end_day: date) -> list[str]:
    start_iso = datetime.combine(start_day, time.min).isoformat()
    end_iso = datetime.combine(end_day + timedelta(days=1), time.min).isoformat()
    raw = run_git(repo_root, ["log", branch, f"--since={start_iso}", f"--until={end_iso}", "--name-only", "--pretty=format:"], check=False)
    files: list[str] = []
    seen: set[str] = set()
    for line in raw.splitlines():
        path = line.strip()
        if not path or path in seen:
            continue
        seen.add(path)
        files.append(path)
    return files


def get_diff_numstat(repo_root: Path, branch: str, start_day: date, end_day: date) -> list[dict[str, Any]]:
    start_iso = datetime.combine(start_day, time.min).isoformat()
    end_iso = datetime.combine(end_day + timedelta(days=1), time.min).isoformat()
    raw = run_git(
        repo_root,
        ["log", branch, f"--since={start_iso}", f"--until={end_iso}", "--numstat", "--pretty=format:"],
        check=False,
    )
    rows: list[dict[str, Any]] = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        added, deleted, path = parts
        try:
            added_i = int(added) if added.isdigit() else 0
            deleted_i = int(deleted) if deleted.isdigit() else 0
        except ValueError:
            added_i = 0
            deleted_i = 0
        rows.append({"path": path, "added": added_i, "deleted": deleted_i, "total": added_i + deleted_i})
    return rows


def summarize_diff_stats(numstats: list[dict[str, Any]]) -> dict[str, Any]:
    filtered = [item for item in numstats if is_relevant_path(str(item.get("path", "")))]
    total_added = sum(int(item["added"]) for item in filtered)
    total_deleted = sum(int(item["deleted"]) for item in filtered)
    top_files = sorted(filtered, key=lambda item: int(item["total"]), reverse=True)[:10]
    return {
        "total_added": total_added,
        "total_deleted": total_deleted,
        "top_files": top_files,
    }


def changed_markdown_docs(paths: list[str]) -> list[str]:
    return [path for path in paths if path.lower().endswith(".md")]


def is_relevant_path(path: str) -> bool:
    normalized = path.replace("\\", "/")
    parts = [part for part in normalized.split("/") if part]
    if any(part in IGNORED_PATH_SEGMENTS for part in parts):
        return False
    return parts[0] not in DEFAULT_EXCLUDED_TOP_LEVEL_DIRS


def get_uncommitted(repo_root: Path) -> list[str]:
    raw = run_git(repo_root, ["status", "--short"], check=False)
    return [line for line in raw.splitlines() if line.strip()]


def top_directories(paths: list[str], limit: int = 5) -> list[tuple[str, int]]:
    counts: Counter[str] = Counter()
    for path in paths:
        normalized = path.replace("\\", "/")
        root = normalized.split("/", 1)[0]
        if root in REPORT_DEPRIORITIZED_TOP_LEVEL_DIRS:
            continue
        counts[root] += 1
    return counts.most_common(limit)


def month_bounds(target: date) -> tuple[date, date]:
    start = date(target.year, target.month, 1)
    if target.month == 12:
        next_month = date(target.year + 1, 1, 1)
    else:
        next_month = date(target.year, target.month + 1, 1)
    return start, next_month - timedelta(days=1)


def previous_month(today: date) -> tuple[date, date]:
    first_day_this_month = date(today.year, today.month, 1)
    return month_bounds(first_day_this_month - timedelta(days=1))


def previous_business_day(target: date) -> date:
    current = target - timedelta(days=1)
    while current.weekday() >= 5:
        current -= timedelta(days=1)
    return current


def should_generate_weekly(today: date) -> bool:
    # Thursday(3) first, then Friday(4), then Monday(0)
    return today.weekday() in (3, 4, 0)


def should_generate_monthly(today: date) -> bool:
    # Generate on first 5 business days of new month (Mon-Fri)
    if today.weekday() >= 5:
        return False
    _, prev_month_end = previous_month(today)
    return today > prev_month_end and today.day <= 7


def ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def write_text(path: Path, text: str) -> None:
    ensure_parent(path)
    path.write_text(text, encoding="utf-8")


def write_text_atomic(path: Path, text: str) -> None:
    """Write via a same-dir temp file + os.replace so a crash or a concurrent reader
    never sees a partial/empty file. Used for the suggestions JSON, which a separate
    long-running jira_proxy process reads and rewrites (a torn read there silently
    degrades to an empty list and can wipe pending suggestions)."""
    import os
    import tempfile
    ensure_parent(path)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)  # atomic on same volume (NTFS + POSIX)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def merge_suggestion_status(fresh: list[dict[str, Any]], existing_path: Path) -> list[dict[str, Any]]:
    """Carry approved/rejected/failed status (and the user-edited text/description the
    proxy persists at approve time) from a prior suggestions file onto freshly-generated
    suggestions, matched by their content-stable id. Without this, a regenerate rewrites
    the file all-'pending', wiping the audit trail and resurrecting already-applied cards
    — so a second approve fires a DUPLICATE Jira write (duplicate subtask / comment).
    Matches by id only, so this is safe only with stable ids (see _stable_id)."""
    if not existing_path.exists():
        return fresh
    try:
        prior = json.loads(existing_path.read_text(encoding="utf-8")).get("suggestions", []) or []
    except (json.JSONDecodeError, OSError) as exc:
        _log_swallowed("merge_suggestion_status/read", exc)
        return fresh
    # Carry only TERMINAL user decisions (approved/rejected). Deliberately NOT 'failed':
    # a transient Jira hiccup must not permanently bury a never-applied suggestion —
    # letting it regenerate as fresh 'pending' makes it retryable.
    prior_by_id = {
        p["id"]: p for p in prior
        if isinstance(p, dict) and p.get("id") and p.get("status") in ("approved", "rejected")
    }
    if not prior_by_id:
        return fresh
    carried = 0
    for s in fresh:
        prev = prior_by_id.get(s.get("id"))
        if not prev:
            continue
        s["status"] = prev.get("status", s.get("status"))
        # Preserve the exact reviewed editable values and Jira/outbox trace. Using
        # membership (not truthiness) retains an intentionally-cleared description.
        for k in (
            "suggested_text",
            "suggested_description",
            "start",
            "end",
            "report_required",
            "created_task_key",
            "jira_operation_id",
            "jira_proposal_marker",
            "jira_outbox_state",
            "jira_review_revision",
            "jira_applied_revision",
        ):
            if k in prev:
                s[k] = prev[k]
        if s.get("type") == "create_task":
            try:
                from workflow.jira_apply import proposal_revision

                s["proposal_revision"] = proposal_revision(s)
            except Exception as exc:
                _log_swallowed("merge_suggestion_status/proposal_revision", exc)
        carried += 1
    if carried:
        _log_swallowed(
            "merge_suggestion_status/carried",
            RuntimeError(f"carried {carried} non-pending statuses across regen (of {len(prior_by_id)} prior)"),
        )
    return fresh


def cleanup_legacy_jira_outputs(output_root: Path, today: date) -> None:
    jira_dir = output_root / "reports" / "jira"
    legacy_names = [
        f"{today.isoformat()}-jira-plan.md",
        f"{today.isoformat()}-jira-plan.html",
        f"{today.isoformat()}-jira-result.md",
        f"{today.isoformat()}-jira-result.html",
    ]
    for name in legacy_names:
        path = jira_dir / name
        if path.exists():
            path.unlink()


def load_auto_commit_status(repo_name: str, target_day: date) -> dict[str, Any] | None:
    status_path = REPO_ROOT / "reports" / "automation_status" / f"{target_day.isoformat()}-auto-commit-push.json"
    if not status_path.exists():
        return None
    try:
        payload = json.loads(status_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    for item in payload.get("projects") or []:
        if str(item.get("name") or "") == repo_name:
            return dict(item)
    return None


def choose_gemini_config() -> dict[str, Any] | None:
    configs = config.load_oai_config_list()
    gemini_items = []
    for item in configs:
        model = str(item.get("model") or "").lower()
        api_type = str(item.get("api_type") or "").lower()
        if "gemini" in model or api_type == "google":
            gemini_items.append(dict(item))
    if not gemini_items:
        return None

    preferred = os.environ.get("LLM_GEMINI_PREFERRED_SUBSTRING", "gemini-3.5-flash-lite").strip().lower()

    def rank(item: dict[str, Any]) -> tuple[int, int, int]:
        model = str(item.get("model") or "").lower()
        return (1 if preferred and preferred in model else 0, 1 if ("gemini-3" in model or "pro" in model) else 0, 1 if "flash" not in model else 0)

    gemini_items.sort(key=rank, reverse=True)
    return gemini_items[0]


def clean_json_block(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        return "\n".join(lines).strip()
    return stripped


def parse_github_repo(remote_url: str) -> tuple[str, str] | None:
    if not remote_url or remote_url == "-":
        return None
    cleaned = remote_url.strip()
    if cleaned.endswith(".git"):
        cleaned = cleaned[:-4]
    if cleaned.startswith("git@github.com:"):
        path = cleaned.split("git@github.com:", 1)[1]
    else:
        parsed = urlparse(cleaned)
        if parsed.netloc.lower() != "github.com":
            return None
        path = parsed.path.lstrip("/")
    parts = [part for part in path.split("/") if part]
    if len(parts) < 2:
        return None
    return parts[0], parts[1]


def github_request(url: str, token: str | None = None, params: dict[str, Any] | None = None) -> Any:
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    full_url = url
    if params:
        full_url = f"{url}?{urllib_parse.urlencode(params)}"
    req = urllib_request.Request(full_url, headers=headers)
    with urllib_request.urlopen(req, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def iso_window(start_day: date, end_day: date) -> tuple[str, str]:
    start_iso = datetime.combine(start_day, time.min, tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")
    end_iso = datetime.combine(end_day + timedelta(days=1), time.min, tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")
    return start_iso, end_iso


def fetch_github_metadata(remote_url: str, branch: str, window: ReportWindow, local_commits: list[Commit]) -> dict[str, Any]:
    repo = parse_github_repo(remote_url)
    if not repo:
        return {"enabled": False, "reason": "remote_not_github"}
    owner, name = repo
    token = (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip() or None
    start_iso, end_iso = iso_window(window.start, window.end)
    base = f"https://api.github.com/repos/{owner}/{name}"
    try:
        commit_items = github_request(f"{base}/commits", token=token, params={"sha": branch, "since": start_iso, "until": end_iso, "per_page": 30})
        pulls = github_request(f"{base}/pulls", token=token, params={"state": "all", "sort": "updated", "direction": "desc", "per_page": 20})
    except Exception as exc:
        msg = str(exc)
        # 404 is the normal case for new private repos accessed without a token —
        # don't leak it as an "api_failed" risk into the AI prompt.
        if "404" in msg:
            return {"enabled": False, "reason": "private_or_empty"}
        return {"enabled": False, "reason": "api_failed", "error": msg}

    local_map = {commit.short_hash: commit for commit in local_commits}
    github_commits = []
    for item in commit_items:
        sha = str(item.get("sha") or "")
        short = sha[:7]
        if local_map and short not in local_map:
            continue
        commit_info = item.get("commit") or {}
        author_info = commit_info.get("author") or {}
        github_commits.append(
            {
                "sha": short,
                "message": str(commit_info.get("message") or "").splitlines()[0],
                "html_url": item.get("html_url") or "",
                "author_login": (item.get("author") or {}).get("login") or "",
                "authored_at": author_info.get("date") or "",
            }
        )

    prs = []
    for item in pulls:
        prs.append(
            {
                "number": item.get("number"),
                "title": item.get("title") or "",
                "state": item.get("state") or "",
                "html_url": item.get("html_url") or "",
                "updated_at": item.get("updated_at") or "",
                "merged_at": item.get("merged_at") or "",
            }
        )

    return {
        "enabled": True,
        "repo": f"{owner}/{name}",
        "commit_count": len(github_commits),
        "commits": github_commits[:20],
        "pull_requests": prs[:10],
        "token_used": bool(token),
    }


def infer_work_type(changed_files: list[str], commits: list[Commit], profile_name: str = "general_software") -> str:
    text = " ".join(commit.subject.lower() for commit in commits)
    normalized_paths = [path.replace("\\", "/").lower() for path in changed_files]
    uds_hits = sum(1 for path in normalized_paths if "uds" in path)
    quality_hits = sum(1 for path in normalized_paths if any(token in path for token in ("quality", "validation", "coverage", "baseline", "compare")))
    test_hits = sum(1 for path in normalized_paths if path.startswith("tests/") or "/test_" in path or path.endswith("_test.py"))
    docs_hits = sum(1 for path in normalized_paths if path.endswith(".md") or path.startswith("docs/") or path.startswith("project_docs/"))
    backend_hits = sum(1 for path in normalized_paths if path.startswith("backend/"))
    frontend_hits = sum(1 for path in normalized_paths if path.startswith("frontend/"))
    app_hits = sum(
        1
        for path in normalized_paths
        if path.startswith("src/")
        or path.endswith((".cs", ".xaml", ".csproj", ".sln"))
        or "/viewmodels/" in path
        or "/views/" in path
    )
    automation_hits = sum(
        1
        for path in normalized_paths
        if path.startswith("scripts/")
        or path.endswith((".ps1", ".cmd", ".bat"))
        or path.endswith(".json")
    )
    deploy_hits = sum(1 for path in normalized_paths if path.startswith("installer/") or "publish.ps1" in path or "build-installer" in path)

    if uds_hits >= 3 and (quality_hits >= 2 or test_hits >= 3):
        return "uds_quality"
    if uds_hits >= 3:
        return "uds_enhancement"
    if profile_name == "desktop_app" and (app_hits >= 5 or (app_hits >= 3 and deploy_hits >= 1)):
        return "app_bootstrap" if len(changed_files) >= 30 else "feature"
    if profile_name == "reporting_automation" and automation_hits >= 3:
        return "automation_build"
    if any(word in text for word in ("fix", "bug", "error", "hotfix")):
        return "bugfix"
    if any(word in text for word in ("refactor", "cleanup")):
        return "refactor"
    if any(word in text for word in ("test", "qa")):
        return "test"
    if backend_hits + frontend_hits >= 4:
        return "feature"
    if docs_hits >= max(app_hits, automation_hits, backend_hits + frontend_hits, 3):
        return "documentation"
    if app_hits >= 3:
        return "app_bootstrap"
    if automation_hits >= 3:
        return "automation_build"
    return "maintenance"


def work_type_label(work_type: str) -> str:
    mapping = {
        "uds_quality": "UDS 생성 및 품질 개선",
        "uds_enhancement": "UDS 생성 고도화",
        "app_bootstrap": "앱 초기 구축",
        "automation_build": "자동화 구축",
        "bugfix": "버그 수정",
        "refactor": "구조 개선",
        "test": "테스트 보강",
        "documentation": "문서화",
        "feature": "기능 개발",
        "maintenance": "유지보수",
    }
    return mapping.get(work_type, work_type)


def infer_change_facets(changed_files: list[str], commits: list[Commit], diff_summary: dict[str, Any]) -> list[dict[str, str]]:
    text = " ".join(commit.subject.lower() for commit in commits)
    normalized_paths = [path.replace("\\", "/").lower() for path in changed_files]
    top_files = [str(item.get("path", "")).replace("\\", "/").lower() for item in (diff_summary.get("top_files") or [])]
    all_paths = normalized_paths + top_files
    app_paths = [
        path
        for path in all_paths
        if path.startswith("src/")
        or path.endswith((".cs", ".xaml", ".csproj", ".sln", ".slnx"))
        or "/viewmodels/" in path
        or "/views/" in path
    ]
    automation_paths = [
        path
        for path in all_paths
        if path.startswith("scripts/")
        or path.endswith(".ps1")
        or path.endswith(".cmd")
        or path.endswith(".bat")
        or "startup" in path
        or "schedule" in path
    ]

    facets: list[dict[str, str]] = []

    def add(name: str, reason: str) -> None:
        if any(item["name"] == name for item in facets):
            return
        facets.append({"name": name, "reason": reason})

    if any("uds" in path for path in all_paths):
        add("UDS", "UDS 생성, 분석, 문서화 관련 경로 변경이 감지되었습니다.")
    if any(any(token in path for token in ("quality", "validation", "coverage", "baseline", "compare")) for path in all_paths):
        add("품질", "품질 평가, 검증, 커버리지 관련 변경이 포함되었습니다.")
    if app_paths:
        add("앱", "데스크톱 애플리케이션 구조, 화면, 디바이스 연동 관련 소스 변경이 포함되었습니다.")
    if automation_paths:
        add("자동화", "스크립트, 스케줄링, 시작 프로그램 연동 등 자동 실행 경로 변경이 감지되었습니다.")
    if any(word in text for word in ("feature", "add", "implement", "create", "신규", "추가")):
        add("기능", "커밋 메시지에 신규 기능 또는 추가 작업 표현이 포함되었습니다.")
    if any(word in text for word in ("fix", "bug", "error", "hotfix", "resolve", "수정", "오류")):
        add("버그수정", "커밋 메시지에 수정 또는 오류 대응 표현이 포함되었습니다.")
    if any(word in text for word in ("refactor", "cleanup", "restructure", "architecture", "구조", "리팩터")):
        add("구조개선", "커밋 메시지에 구조 정리 또는 리팩터링 표현이 포함되었습니다.")
    if any(path.startswith("frontend/") for path in all_paths) or any(word in text for word in ("ui", "ux", "screen", "layout")):
        add("UI", "프론트엔드 경로 또는 화면 관련 변경이 감지되었습니다.")
    if any(path.startswith("backend/") or "/api/" in path for path in all_paths) or any(word in text for word in ("api", "endpoint", "server")):
        add("API", "백엔드 또는 API 관련 경로가 변경되었습니다.")
    if any("/config" in path or path.endswith((".json", ".yaml", ".yml", ".ini", ".toml", ".env")) for path in all_paths):
        add("설정", "설정 파일 또는 구성 경로 변경이 감지되었습니다.")
    if any(path.startswith("tests/") or "/test_" in path or path.endswith("_test.py") for path in all_paths) or any(word in text for word in ("test", "qa", "검증")):
        add("테스트", "테스트 파일 또는 검증 관련 변경이 포함되었습니다.")
    if any(path.endswith(".md") or path.startswith("docs/") or path.startswith("project_docs/") for path in all_paths):
        add("문서", "문서 파일 또는 문서 디렉터리 변경이 포함되었습니다.")
    if any(path.startswith("installer/") or path.startswith(".github/") or "docker" in path or "build" in path or "deploy" in path for path in all_paths):
        add("배포", "배포, 빌드, 설치 관련 경로 변경이 감지되었습니다.")
    if any(word in text for word in ("performance", "optimize", "speed", "latency", "성능")):
        add("성능", "성능 개선 관련 표현이 커밋 메시지에 포함되었습니다.")

    if not facets:
        add("유지보수", "경로와 커밋 이력을 기준으로 일반 유지보수 작업으로 분류했습니다.")
    return facets[:6]


def split_change_facets(
    facets: list[dict[str, str]],
    work_type: str,
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    if not facets:
        return [], []

    primary_keywords_by_work_type: dict[str, set[str]] = {
        "uds_quality": {"UDS", "품질", "테스트", "API", "기능", "구조개선"},
        "uds_enhancement": {"UDS", "기능", "API", "품질", "테스트"},
        "app_bootstrap": {"앱", "기능", "UI", "API", "구조개선", "품질", "배포"},
        "automation_build": {"자동화", "기능", "구조개선", "설정", "API", "테스트"},
        "feature": {"기능", "UI", "API", "구조개선", "품질"},
        "bugfix": {"버그수정", "품질", "테스트", "API", "UI"},
        "refactor": {"구조개선", "품질", "API", "테스트"},
        "test": {"테스트", "품질", "API", "기능"},
        "documentation": {"문서", "설정"},
        "maintenance": {"유지보수", "설정", "문서"},
    }
    fallback_secondary = {"문서", "설정", "배포"}
    primary_names = primary_keywords_by_work_type.get(work_type, {"기능", "API", "UI", "품질", "구조개선"})

    major: list[dict[str, str]] = []
    support: list[dict[str, str]] = []

    for item in facets:
        name = str(item.get("name", ""))
        if name in primary_names:
            major.append(item)
        else:
            support.append(item)

    if not major:
        for item in facets:
            name = str(item.get("name", ""))
            if name not in fallback_secondary:
                major.append(item)
                break

    if not major and facets:
        major.append(facets[0])

    support = [item for item in facets if item not in major]
    return major[:3], support[:3]


def infer_source_insights(changed_files: list[str], diff_summary: dict[str, Any]) -> list[str]:
    normalized_paths = [path.replace("\\", "/") for path in changed_files]
    insights: list[str] = []

    def top_matches(predicate, limit: int = 4) -> list[str]:
        return [path for path in normalized_paths if predicate(path.lower())][:limit]

    uds_paths = top_matches(lambda path: "uds" in path)
    quality_paths = top_matches(lambda path: any(token in path for token in ("quality", "validation", "coverage", "baseline", "compare")))
    test_paths = top_matches(lambda path: path.startswith("tests/") or "/test_" in path or path.endswith("_test.py"))
    parser_paths = top_matches(lambda path: any(token in path for token in ("parser", "analyzer", "source_parser", "function_analyzer", "impact_analysis")))

    if uds_paths:
        insights.append(
            f"UDS 생성 흐름이 확장되었습니다. 근거 파일: {', '.join(uds_paths[:4])}"
        )
    if quality_paths:
        insights.append(
            f"품질 평가와 검증 루프가 강화되었습니다. 근거 파일: {', '.join(quality_paths[:4])}"
        )
    if test_paths:
        insights.append(
            f"테스트와 회귀 검증 범위가 넓어졌습니다. 근거 파일: {', '.join(test_paths[:4])}"
        )
    if parser_paths:
        insights.append(
            f"소스 파싱과 영향 분석 로직이 보강되었습니다. 근거 파일: {', '.join(parser_paths[:4])}"
        )

    top_files = diff_summary.get("top_files") or []
    if top_files:
        major = top_files[:3]
        insights.append(
            "변경량이 큰 핵심 파일: " + ", ".join(
                f"{item.get('path', '')} (+{int(item.get('added', 0))}/-{int(item.get('deleted', 0))})"
                for item in major
            )
        )

    return insights[:5]


def build_context_payload(
    *,
    today: date,
    report_type: str,
    window: ReportWindow,
    repo_root: Path,
    branch: str,
    remote_url: str,
    upstream: str | None,
    sync_state: tuple[int, int] | None,
    commits: list[Commit],
    changed_files: list[str],
    uncommitted: list[str],
    github_meta: dict[str, Any],
    profile_name: str,
    jira_enabled: bool = True,
) -> dict[str, Any]:
    diff_summary = summarize_diff_stats(
        get_diff_numstat(repo_root, branch, window.start, window.end)
    )
    change_facets = infer_change_facets(changed_files, commits, diff_summary)
    work_type = infer_work_type(changed_files, commits, profile_name)
    primary_change_facets, supporting_change_facets = split_change_facets(change_facets, work_type)
    source_insights = infer_source_insights(changed_files, diff_summary)
    domain_profile = get_domain_profile(profile_name)
    auto_commit_status = load_auto_commit_status(repo_root.name, window.end)
    # Shared-sprint isolation: scope this repo's sprint_tasks to its configured 큰틀
    # (Epic) so the board / completed / in_progress lists / Gemini prompt / fact-override
    # all see only this project's tasks — not other projects sharing the same Jira sprint.
    _jira_cfg = _project_jira_for_repo(repo_root)
    epic_scope = str((_jira_cfg or {}).get("epic_key") or "")
    if jira_enabled:
        _sprint_tasks = _scope_tasks_to_epic(
            match_commits_to_tasks(
                [{"hash": c.short_hash, "time": c.authored_at, "author": c.author, "subject": c.subject} for c in commits[:20]],
                changed_files,
                load_sprint_tasks(repo_root),
                today,
            ),
            epic_scope,
        )
    else:
        _sprint_tasks = []
    commit_evidence = collect_commit_evidence(
        repo_root,
        commits,
        remote_url,
        github_meta,
    )
    return {
        "today": today.isoformat(),
        "report_type": report_type,
        "window_start": window.start.isoformat(),
        "window_end": window.end.isoformat(),
        "repository": repo_root.name,
        "repo_root": str(repo_root),
        "domain_profile": profile_name,
        "domain_profile_name": domain_profile["name"],
        "domain_focus": list(domain_profile["focus"]),
        "branch": branch,
        "remote_url": remote_url,
        "upstream": upstream or "",
        "sync_status": {"ahead": sync_state[0] if sync_state else 0, "behind": sync_state[1] if sync_state else 0},
        "commit_count": len(commits),
        "changed_file_count": len(changed_files),
        "uncommitted_count": len(uncommitted),
        "work_type": work_type,
        "change_facets": change_facets,
        "primary_change_facets": primary_change_facets,
        "supporting_change_facets": supporting_change_facets,
        "source_insights": source_insights,
        "auto_commit_status": auto_commit_status or {},
        "top_areas": [{"area": area, "count": count} for area, count in top_directories(changed_files, limit=8)],
        "diff_summary": diff_summary,
        "recent_commits": commit_evidence,
        "changed_files": changed_files[:80],
        "changed_docs": changed_markdown_docs(changed_files)[:20],
        "uncommitted": uncommitted[:30],
        "github": github_meta,
        "jira_enabled": jira_enabled,
        "jira_planning_enabled": bool((_jira_cfg or {}).get("auto_plan", False)),
        "jira_project_key": str(
            (_jira_cfg or {}).get("project_key")
            or os.environ.get("JIRA_PROJECT_KEY")
            or ""
        ),
        "jira_config": dict(_jira_cfg or {}),
        "epic_scope": epic_scope,
        "sprint_tasks": _sprint_tasks,
    }


def _build_sprint_summary(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Build sprint task summary with completion details for weekly/monthly reports."""
    sprint_tasks = list(payload.get("sprint_tasks") or [])
    if not sprint_tasks:
        return []
    summary = []
    for task in sprint_tasks:
        subtasks = task.get("subtasks", [])
        done_subtasks = [s for s in subtasks if s.get("status") == "done"]
        in_progress_subtasks = [s for s in subtasks if s.get("status") == "in_progress"]
        completion_details = []
        for s in done_subtasks:
            completion_details.append(f"{s['title']}: {s.get('description', '')}")
        summary.append({
            "key": task["key"],
            "title": task["title"],
            "status": task["status"],
            "subtask_progress": task.get("subtask_progress", f"{len(done_subtasks)}/{len(subtasks)}"),
            "completion_details": completion_details,
            "in_progress_details": [s["title"] for s in in_progress_subtasks],
            "related_commits": task.get("related_commits", []),
        })
    return summary


def _jira_wiki_list(items: list[str]) -> str:
    """Bullet list, or "" when there is nothing to say.

    Empty returns "" (not "* 없음") so _jira_plan_description can drop the whole
    section — a heading over "없음" is noise in the Jira body, not information.
    """
    return "\n".join(f"* {item}" for item in items if str(item).strip())


_SCOPE_RENDER_LIMIT = 8


def _jira_wiki_list_capped(items: list[str], limit: int = _SCOPE_RENDER_LIMIT) -> str:
    """Bullet list truncated for reading, with the remainder shown as a count.

    Render-time only: ``proposal['scope']`` keeps every entry, because the quality
    gate anchors task-specific risks on the full scope/source_files token set.
    A 26-file commit otherwise opened the ticket with a 26-line wall.
    """
    cleaned = [str(item) for item in items if str(item).strip()]
    if len(cleaned) <= limit:
        return _jira_wiki_list(cleaned)
    body = _jira_wiki_list(cleaned[:limit])
    return f"{body}\n* 외 {len(cleaned) - limit}개"


_SUBTASK_RENDER_LIMIT = 5


def _jira_subtask_lines(items: list[Any], limit: int = _SUBTASK_RENDER_LIMIT) -> str:
    """Render the work breakdown as numbered bullets: title — 설명 (완료: 조건).

    Kept in the description rather than created as real Jira 부작업: creating
    issues is a Jira write, and this pipeline is review-gated. A reviewer reads
    the breakdown here and decides.
    """
    rendered: list[str] = []
    for item in items:
        if isinstance(item, dict):
            summary = str(item.get("summary") or "").strip()
            description = str(item.get("description") or "").strip()
            criteria = [
                str(entry).strip()
                for entry in (item.get("acceptance_criteria") or [])
                if str(entry).strip()
            ]
        else:
            summary, description, criteria = str(item or "").strip(), "", []
        if not summary:
            continue
        line = f"*{len(rendered) + 1}. {summary}*"
        if description:
            line += f" — {description}"
        if criteria:
            line += f" (완료: {'; '.join(criteria)})"
        rendered.append(line)
    if len(rendered) <= limit:
        return _jira_wiki_list(rendered)
    body = _jira_wiki_list(rendered[:limit])
    return f"{body}\n* 외 {len(rendered) - limit}개"


def _next_business_day(value: date) -> date:
    current = value + timedelta(days=1)
    while current.weekday() >= 5:
        current += timedelta(days=1)
    return current


def _add_business_days(value: date, working_days: int) -> date:
    current = value
    remaining = max(0, int(working_days))
    while remaining:
        current += timedelta(days=1)
        if current.weekday() < 5:
            remaining -= 1
    return current


def _jira_validation_lines(items: list[Any], *, planned: bool = False) -> list[str]:
    """Render structured validation records without mixing plans with results."""
    lines: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            text = str(item or "").strip()
            if text:
                lines.append(text)
            continue
        command = str(item.get("command") or "").strip()
        environment = str(item.get("environment") or "").strip()
        source = str(item.get("source") or "").strip()
        if planned:
            expected = str(item.get("expected_result") or "").strip()
            criteria = str(item.get("pass_criteria") or "").strip()
            status = str(item.get("status") or "not_run").strip()
            parts = [
                f"명령: {command}" if command else "",
                f"환경: {environment}" if environment else "",
                f"기대 결과: {expected}" if expected else "",
                f"판정 기준: {criteria}" if criteria else "",
                f"상태: {status}",
            ]
        else:
            actual = str(item.get("actual_result") or item.get("result") or "").strip()
            exit_code = item.get("exit_code")
            parts = [
                f"명령: {command}" if command else "",
                f"환경: {environment}" if environment else "",
                f"실제 결과: {actual}" if actual else "",
                f"종료 코드: {exit_code}" if exit_code not in (None, "") else "",
                f"출처: {source}" if source else "",
            ]
        rendered = " | ".join(part for part in parts if part)
        if rendered:
            lines.append(rendered)
    return lines


# Developer shorthand that a manager cannot read. Commit subjects arrive with
# conventional-commit prefixes, short shas, file paths and §-section refs; those
# name code, not work, and they were why the first Jira upload had to be deleted.
_CONVENTIONAL_PREFIX_RE = re.compile(
    r"^(?:feat|fix|docs|test|chore|refactor|perf|style|build|ci|merge|revert)"
    r"(?:\([^)]*\))?\s*[:!]\s*", re.IGNORECASE)
_SCOPE_PREFIX_RE = re.compile(
    r"^(?:tara|replay|gui|cli|samples|process|quality|review|docgen|harness|"
    r"target|trace|scheduler|channel|caps|notice|codegen|hosting|loopback)\s*:\s*",
    re.IGNORECASE)
_CODE_PATH_RE = re.compile(
    r"\S*[/\\]\S+"
    r"|\b[\w.-]+\.(?:py|js|jsx|ts|tsx|md|json|html?|xlsx|xlsm|xml|csv|asc|dbc|ldf|"
    r"arxml|docx|bat|ps1|spec|yml|yaml|sqlite)\b")
_SECTION_REF_RE = re.compile(r"§\s*[\d.]+[A-Za-z]*")
_BACKTICK_RE = re.compile(r"`[^`]*`")
_SHORT_SHA_RE = re.compile(r"\b[0-9a-f]{7,40}\b")
# snake_case / dotted identifiers and bare file extensions read as code to a
# reviewer even when the surrounding sentence is Korean.
_IDENTIFIER_RE = re.compile(
    r"(?<![\\w])_*[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+(?![\\w])")
_BARE_EXT_RE = re.compile(
    r"(?<![A-Za-z0-9])\.(?:py|js|jsx|ts|md|json|html?|xlsx|xlsm|xml|csv|asc|dbc|"
    r"ldf|arxml|docx|bat|ps1|spec|yml|yaml|sqlite)\b", re.IGNORECASE)
# Separators left behind once code tokens are removed ("A — + B", "A ·, B").
_DANGLING_SEP_RE = re.compile(r"\s*[-—+·,/]{1,}(?=\s*[-—+·,/])")
_HANGUL_RE = re.compile(r"[가-힣]")


def _manager_phrase(text: Any) -> str:
    """Strip code identifiers from one line so a non-engineer can read it."""
    out = str(text or "").strip()
    out = _CONVENTIONAL_PREFIX_RE.sub("", out)
    out = _SCOPE_PREFIX_RE.sub("", out)
    out = _BACKTICK_RE.sub(" ", out)
    out = _CODE_PATH_RE.sub(" ", out)
    out = _SECTION_REF_RE.sub(" ", out)
    out = _SHORT_SHA_RE.sub(
        lambda m: "" if re.search(r"[a-f]", m.group(0)) else m.group(0), out)
    out = _IDENTIFIER_RE.sub(" ", out)
    out = _BARE_EXT_RE.sub(" ", out)
    out = re.sub(r"\(\s*\)|\[\s*\]", " ", out)
    out = re.sub(r"\s{2,}", " ", out)
    out = _DANGLING_SEP_RE.sub("", out)
    out = re.sub(r"\s{2,}", " ", out)
    return out.strip(" \t-—·,:;+/")


def _reads_as_work(phrase: str) -> bool:
    """True when the cleaned line still says something a reviewer can act on."""
    return len(phrase) >= 4 and bool(_HANGUL_RE.search(phrase))


def _jira_plan_description(proposal: dict[str, Any]) -> str:
    """Render one proposal as the plain work list a manager approves.

    The earlier layout (목적/문제/완료 조건/검증/리스크/근거 커밋 with sha links)
    was written for an engineer reading a diff.  The person who approves these
    cards is not one, so the body is now the work items and nothing else.
    The single audit line survives: without it a plan reads as a result.
    """
    bullets: list[str] = []
    for item in proposal.get("subtasks") or []:
        raw = item.get("summary") if isinstance(item, dict) else item
        phrase = _manager_phrase(raw)
        if _reads_as_work(phrase):
            bullets.append(phrase)
    if not bullets:
        for entry in proposal.get("scope") or []:
            phrase = _manager_phrase(entry)
            if _reads_as_work(phrase):
                bullets.append(phrase)
    if not bullets:
        for line in str(proposal.get("outcome") or "").splitlines():
            phrase = _manager_phrase(line)
            if _reads_as_work(phrase):
                bullets.append(phrase)
    bullets = list(dict.fromkeys(bullets))[:_SCOPE_RENDER_LIMIT]
    body = "\n".join(f"* {line}" for line in bullets)
    executed = _jira_validation_lines(
        list(proposal.get("executed_validation") or []), planned=False
    )
    if not executed:
        body = (body + "\n* 검증 미실행").strip("\n")
    return body


def generate_jira_creation_suggestions(
    payload: dict[str, Any],
    plan_sections: dict[str, Any] | None,
    max_suggestions: int | None = None,
) -> list[dict[str, Any]]:
    """Turn commit evidence + plan sections into safe create/comment proposals.

    This path never emits complete/transition actions.  A commit carrying an explicit
    Jira key binds to that issue as a progress comment; otherwise a new Task proposal is
    produced with a deterministic Jira-side dedupe marker.
    """
    commits = list(payload.get("recent_commits") or [])
    if not payload.get("jira_planning_enabled") or not commits:
        return []
    try:
        from workflow.jira_planning import (
            build_create_task_proposals,
            enrich_proposal_quality,
        )
        proposals = [enrich_proposal_quality(item) for item in build_create_task_proposals(
            commits,
            plan_sections or {},
            repository_url=str(payload.get("remote_url") or ""),
            default_project_key=str(payload.get("jira_project_key") or ""),
            default_epic_key=str(payload.get("epic_scope") or ""),
        )]
    except Exception as exc:
        _log_swallowed("generate_jira_creation_suggestions", exc)
        return []

    cfg = dict(payload.get("jira_config") or {})
    try:
        report_day = date.fromisoformat(str(payload.get("today") or date.today().isoformat()))
    except ValueError:
        report_day = date.today()
    horizon = int(cfg.get("plan_horizon_days") or 7)
    horizon = min(max(horizon, 1), 90)
    result: list[dict[str, Any]] = []
    for proposal in proposals[:_resolve_max_suggestions(payload, max_suggestions)]:
        start_day = _next_business_day(report_day)
        raw_estimate = (proposal.get("schedule") or {}).get("estimated_working_days")
        try:
            estimated_working_days = int(raw_estimate or horizon)
        except (TypeError, ValueError):
            estimated_working_days = horizon
        estimated_working_days = min(max(estimated_working_days, 1), horizon)
        end_day = _add_business_days(start_day, estimated_working_days)
        related_key = str(proposal.get("related_jira_key") or "")
        source_commits = list(proposal.get("source_commits") or [])
        validation = list(proposal.get("validation") or [])
        executed_validation = list(proposal.get("executed_validation") or [])
        verification_plan = list(proposal.get("verification_plan") or [])
        evidence_type = str(proposal.get("evidence_type") or "plan_draft")
        quality_score = int(proposal.get("quality_score") or 0)
        quality_grade = str(proposal.get("quality_grade") or "draft")
        blocking_reasons = list(proposal.get("blocking_reasons") or [])
        auto_apply_eligible = bool(proposal.get("auto_apply_eligible"))
        stype = "comment" if related_key else "create_task"
        if related_key:
            commit_lines = [
                f"{str(c.get('sha') or '')[:12]} {c.get('subject') or ''}".strip()
                for c in source_commits
            ]
            action_text = "\n".join([
                "AutoReport 커밋/계획 진행 업데이트",
                str(proposal.get("outcome") or ""),
                *[f"- {line}" for line in commit_lines],
                *[
                    f"- 실행 검증: {line}"
                    for line in _jira_validation_lines(executed_validation)
                ],
                *[
                    f"- 향후 검증: {line}"
                    for line in _jira_validation_lines(verification_plan, planned=True)
                ],
            ]).strip()
            description = ""
        else:
            _raw_summary = str(proposal.get("summary") or "")
            action_text = _manager_phrase(_raw_summary) or _raw_summary
            description = _jira_plan_description(proposal)
        result.append({
            "id": proposal["id"],
            "action": proposal.get("action") or "create_task",
            "issue_type": proposal.get("issue_type") or "Task",
            "task_key": related_key,
            "type": stype,
            "title": (
                f"{related_key} 커밋·계획 업데이트"
                if related_key else f"신규 작업 계획 — {proposal.get('summary', '')}"
            ),
            "subtitle": (
                f"명시적 Jira 키 연결 · 근거 커밋 {len(source_commits)}건"
                if related_key else (
                    f"{proposal.get('project_key', '')} 신규 Task · "
                    f"{evidence_type} · 근거 커밋 {len(source_commits)}건 · 품질 {quality_score}/100"
                )
            ),
            "suggested_text": action_text,
            "suggested_description": description,
            "reason": (
                f"{proposal.get('binding_source')} 우선 연결"
                if related_key else (
                    "기존 Jira 키가 없는 커밋과 실행 계획에서 생성"
                    if not blocking_reasons
                    else "품질 보완 필요: " + "; ".join(str(item) for item in blocking_reasons[:3])
                )
            ),
            "confidence": (
                "high" if related_key and source_commits and executed_validation
                else "medium" if related_key
                else {"high": "high", "manual": "medium", "draft": "low"}.get(
                    quality_grade, "low"
                )
            ),
            "status": "pending",
            "project_key": proposal.get("project_key") or payload.get("jira_project_key") or "",
            "epic_key": proposal.get("epic_key") or "",
            "epic_summary": "커밋·계획 자동 생성",
            "dedupe_marker": proposal.get("dedupe_marker") or "",
            "labels": ["autoreport", f"autoreport-{proposal['id'].lower()}"],
            "source_commits": source_commits,
            "source_files": proposal.get("source_files") or [],
            "grouping_rationale": proposal.get("grouping_rationale") or "",
            "proposal_type": proposal.get("proposal_type") or evidence_type,
            "create_suppressed": bool(proposal.get("create_suppressed")),
            "plan_source": proposal.get("plan_source") or "",
            "acceptance_criteria": proposal.get("acceptance_criteria") or [],
            "validation": validation,
            "executed_validation": executed_validation,
            "verification_plan": verification_plan,
            "evidence_type": evidence_type,
            "quality_score": quality_score,
            "quality_grade": quality_grade,
            "quality_dimensions": proposal.get("quality_dimensions") or {},
            "blocking_reasons": blocking_reasons,
            "auto_apply_eligible": auto_apply_eligible,
            "problem": proposal.get("problem") or "",
            "outcome": proposal.get("outcome") or "",
            "purpose": proposal.get("purpose") or "",
            "scope": proposal.get("scope") or [],
            "out_of_scope": proposal.get("out_of_scope") or [],
            # Structured alongside the rendered description so the quality report
            # and any later "create these as real 부작업" step read records rather
            # than re-parsing wiki bullets.
            "subtasks": proposal.get("subtasks") or [],
            "remaining_work": proposal.get("remaining_work") or [],
            "risks": proposal.get("risks") or [],
            "task_specific_risks": proposal.get("task_specific_risks") or [],
            "validation_environment": proposal.get("validation_environment") or [],
            "schedule": proposal.get("schedule") or {},
            "schedule_rationale": proposal.get("schedule_rationale") or "",
            "epic_rationale": proposal.get("epic_rationale") or "",
            "start": start_day.isoformat(),
            "end": end_day.isoformat(),
            "report_required": str(cfg.get("report_required") or "yes"),
        })
    return result


def generate_jira_suggestions(
    payload: dict[str, Any],
    ai_sections: dict[str, Any] | None = None,
    max_suggestions: int | None = None,
) -> list[dict[str, Any]]:
    """Generate actionable Jira suggestions from commit-task matching and AI analysis.

    Returns a list of suggestion dicts with id, task_key, type, title,
    suggested_text, reason, confidence, status fields.
    """
    max_suggestions = _resolve_max_suggestions(payload, max_suggestions)
    plan_sections = dict((ai_sections or {}).get("plan") or ai_sections or {})
    try:
        suggestion_day = date.fromisoformat(
            str(payload.get("today") or date.today().isoformat())
        )
    except ValueError:
        suggestion_day = date.today()
    planning_suggestions = generate_jira_creation_suggestions(
        payload,
        plan_sections,
        max_suggestions=max_suggestions,
    )
    # Suggestions only make sense for repos whose jira is configured in
    # startup_projects.json. Previously we grabbed the *first* jira-enabled
    # project's live data unconditionally, which leaked Release_claude's APPL
    # sprint into every other project's reports. Match by repo_root instead.
    sprint_tasks = []
    epic_scope = ""
    if payload.get("jira_enabled"):
        try:
            from workflow.task_provider import get_task_provider
            repo_root_str = str(payload.get("repo_root") or "")
            if repo_root_str:
                matched_pc = _project_jira_for_repo(Path(repo_root_str))
                if matched_pc:
                    # Need the full project dict (with name/path) for the provider
                    _sp_path = Path(__file__).resolve().parent / "startup_projects.json"
                    target = str(Path(repo_root_str).resolve()).replace("\\", "/").lower()
                    with open(_sp_path, encoding="utf-8") as _f:
                        for _pc in json.load(_f).get("projects", []) or []:
                            _pp = str(Path(str(_pc.get("path") or "")).resolve()).replace("\\", "/").lower()
                            if _pp == target and isinstance(_pc.get("jira"), dict):
                                epic_scope = str(_pc["jira"].get("epic_key") or "")
                                provider = get_task_provider(_pc)
                                live_data = _drop_if_expired(
                                    provider.get_tasks(), suggestion_day
                                )
                                sprint_tasks = live_data.get("tasks", [])
                                break
        except Exception as exc:
            _log_swallowed("generate_jira_suggestions/live_fetch", exc)
    # Fallback to payload data if Jira unavailable (also empty when jira_enabled=False)
    if not sprint_tasks:
        sprint_tasks = list(payload.get("sprint_tasks") or [])
    # Shared-sprint isolation: multiple projects (e.g. CyberSecurity + Release_claude)
    # share one APPL sprint. Without scoping, repo A's unmatched commits land on repo
    # B's first in-progress task via the add_subtask parent fallback (_pick_parent),
    # and repo A's report even suggests completing repo B's subtasks. Restrict the
    # whole suggestion pass to the project's own 큰틀(Epic) when one is configured.
    epic_scope = epic_scope or str(payload.get("epic_scope") or "")
    sprint_tasks = _scope_tasks_to_epic(sprint_tasks, epic_scope)
    if not sprint_tasks:
        # Planning-only projects and expired sprints return here before the legacy
        # task-matching pipeline.  Create cards still need the same optimistic
        # revision used by the proxy; otherwise every approval is rejected as stale.
        try:
            from workflow.jira_apply import proposal_revision

            for suggestion in planning_suggestions:
                if suggestion.get("type") == "create_task":
                    suggestion["proposal_revision"] = proposal_revision(suggestion)
        except Exception as exc:
            _log_swallowed(
                "generate_jira_suggestions/planning_only_revision", exc
            )
        return planning_suggestions[:max_suggestions]

    # Cross-epic ambiguity guard (used by ALL emission paths: unmatched / matched-parent
    # / comment). When a shared sprint spans more than one 큰틀(Epic) — OR mixes keyed
    # with unkeyed tasks — and no epic_scope is set, a commit that doesn't clearly belong
    # to one task must NOT be parked on an arbitrary OTHER epic's task (the historical
    # leak). Computed over attachable (non-done) tasks so a done task can't flip it; a
    # missing/blank epic_key is its OWN bucket so partial config still suppresses.
    _attachable = [t for t in sprint_tasks if t.get("status") not in ("완료", "done")]
    _epic_keys_present = {t.get("epic_key") for t in _attachable if t.get("epic_key")}
    _epic_buckets = len(_epic_keys_present) + (1 if any(not t.get("epic_key") for t in _attachable) else 0)
    _multi_epic_unscoped = (not epic_scope) and _epic_buckets > 1

    suggestions: list[dict[str, Any]] = list(planning_suggestions)
    sid = 0
    # Honor the report date (payload['today']) instead of the wall clock so that
    # backdated reports compute 종료일/시작일 도래 against the correct day — and so the
    # date-sensitive 규칙(Rule 2/3) tests are deterministic. Falls back to today.
    today = suggestion_day

    # Build commit evidence — use sprint-wide commits, not just daily
    all_commits = [c.get("subject", "") for c in (payload.get("recent_commits") or [])]
    # subject → body mapping; bodies enrich add_subtask descriptions AND feed
    # commit↔task matching. Seed from payload first (so body matching works without a
    # live git repo), then the git-log block below adds/refines from the working tree.
    commit_bodies: dict[str, str] = {}
    # subject → short sha. Lets a task/부작업 whose title cites a commit sha (e.g. the
    # retro plan tasks "… (7890686)") match that commit even when no keyword overlaps.
    commit_shas: dict[str, str] = {}
    for _c in (payload.get("recent_commits") or []):
        if _c.get("subject") and _c.get("sha") and _c["subject"] not in commit_shas:
            commit_shas[_c["subject"]] = str(_c["sha"])
    for _c in (payload.get("recent_commits") or []):
        _cs, _cb = _c.get("subject", ""), _c.get("body", "")
        if _cs and _cb and _cs not in commit_bodies:
            commit_bodies[_cs] = _cb
    # Extend with git log from sprint period if available
    try:
        repo_root = Path(payload.get("repo_root", ""))
        if repo_root.exists():
            import subprocess
            # Order-independent sprint start (not sprint_tasks[0], which depends on task
            # ordering after epic-scoping) + an --until clamp so a backdated report
            # (payload['today']) never pulls commits made AFTER the report date as
            # evidence. Mirrors the main collector get_commits (--since AND --until).
            sprint_start = min(
                (str(t.get("start")) for t in sprint_tasks if t.get("start")), default=""
            )
            if sprint_start:
                result = subprocess.run(
                    ["git", "log", f"--since={sprint_start}",
                     f"--until={(today + timedelta(days=1)).isoformat()}",
                     "--format=%h\x1f%s\x1f%b\x1e", f"-{_GIT_EVIDENCE_CAP}"],
                    cwd=str(repo_root), capture_output=True, text=True, timeout=20,
                    encoding="utf-8", errors="replace",
                )
                if result.returncode == 0:
                    git_commits: list[str] = []
                    for chunk in result.stdout.split("\x1e"):
                        chunk = chunk.strip()
                        if not chunk:
                            continue
                        parts = chunk.split("\x1f", 2)
                        if len(parts) < 2:
                            continue
                        sha, subj = parts[0].strip(), parts[1].strip()
                        if not subj:
                            continue
                        git_commits.append(subj)
                        if sha and subj not in commit_shas:
                            commit_shas[subj] = sha
                        body = parts[2].strip() if len(parts) >= 3 else ""
                        if body and subj not in commit_bodies:
                            commit_bodies[subj] = body
                    if len(git_commits) >= _GIT_EVIDENCE_CAP:
                        _log_swallowed(
                            "generate_jira_suggestions/git_log_cap",
                            RuntimeError(f"git log hit -{_GIT_EVIDENCE_CAP} cap; older sprint commits excluded from evidence"),
                        )
                    all_commits = list(dict.fromkeys(git_commits + all_commits))  # dedupe
                elif result.returncode != 0:
                    _log_swallowed(
                        "generate_jira_suggestions/git_log",
                        RuntimeError(f"git log rc={result.returncode}: {result.stderr.strip()[:200]}"),
                    )
    except Exception as exc:
        _log_swallowed("generate_jira_suggestions/git_log", exc)
    local_sprint = {}
    try:
        _local_path = Path(__file__).resolve().parent / "sprint_tasks.json"
        if _local_path.exists():
            with open(_local_path, encoding="utf-8") as _f:
                local_sprint = {t["key"]: t for t in json.load(_f).get("tasks", []) if t.get("key")}
    except Exception:
        pass

    # Provider's title tokenizer, reused so the keyword matching reflects the LIVE
    # tasks that actually drive suggestions — not just the expired on-disk
    # sprint_tasks.json cache (local_sprint), whose keys (APPL-374..) are absent from
    # the live sprint (APPL-423..). Same conservative policy (Hangul>=3 / English>=4 /
    # skip list) that produced the live task keywords, so no looser second tokenizer.
    try:
        from workflow.task_provider import _default_keywords_from_title as _kw_from_title
    except Exception as exc:
        _log_swallowed("generate_jira_suggestions/kw_tokenizer_import", exc)
        _kw_from_title = None

    # Noise patterns — skip these commits in suggestions.
    # NOTE: previously `"chore:"` (단독) 가 prefix 였으나 모든 chore commit 을 차단해서
    # `chore: requirements.txt 추가` 같은 의미 있는 변경도 unmatched_commits 에서 빠졌다.
    # 이제 진짜 noise 인 자동 스냅샷·머지·CI 만 prefix 로 차단하고, chore: 의 noise
    # 변종(bump/deps/lockfile 등)은 _is_noise_commit 의 보조 체크로 처리.
    _NOISE_PREFIXES = ("chore(auto)", "merge ", "merge:", "fix gitlab ci", "fix ci", "skip hanging")
    _NOISE_KEYWORDS = {"ci", "build", "fix", "merge", "snapshot", "chore"}
    _NOISE_CHORE_BODY = (
        "bump ", "bump:", "deps", "lockfile", "lock file",
        "regenerate", "regen ", "update package", "update deps",
        "ignore ", ".gitignore", "gitignore",
    )

    _CC_PREFIXES = ("feat: ", "fix: ", "refactor: ", "test: ", "chore: ", "docs: ",
                    "feat(", "fix(", "refactor(", "test(", "chore(", "docs(")

    def _strip_cc_prefix(msg: str) -> str:
        """Drop conventional-commit prefix ('feat: ', 'fix(scope): ', etc) from a subject."""
        m = msg.lstrip()
        low = m.lower()
        for p in _CC_PREFIXES:
            if low.startswith(p):
                if "(" in p:  # scoped form 'feat(scope): rest' — find ')' then ': '
                    paren = m.find(")")
                    colon = m.find(":", paren)
                    if paren != -1 and colon != -1:
                        return m[colon + 1:].lstrip()
                return m[len(p):].lstrip()
        return m

    # Trailer prefixes — strict colon/# matching to avoid false-positive cuts
    # when a body line happens to start with a similar word.
    _BODY_TRAILER_PREFIXES = (
        # Standard git trailers (must end with colon)
        "co-authored-by:", "signed-off-by:", "reviewed-by:", "acked-by:",
        "tested-by:", "reported-by:",
        # Issue closing patterns (with # or colon)
        "closes #", "closes:", "fixes #", "fixes:", "resolves #", "resolves:",
        "refs:", "ref:",
        # Korean section markers that follow the main body — strict colon
        "검증:", "검증 결과:", "검증 영향:", "검증 안 한 사항:",
        "발견 출처:", "다음 단계:", "미해결:",
        "남은 작업:", "남은 logic:", "남은 type:",
    )

    def _format_body_for_desc(body: str, *, max_lines: int = 8, max_chars: int = 700) -> str:
        """Build a Jira subtask description from a commit body.

        Preserves headers + dash bullets (not just bullets) so context isn't lost.
        Normalizes '*'/'•' bullet markers to '-'.
        Stops at the first trailer line (git trailers + common section markers).
        Clips by whole lines so the last line never breaks mid-word.
        """
        if not body:
            return ""
        kept: list[str] = []
        for raw in body.splitlines():
            s = raw.rstrip()
            sl = s.lstrip().lower()
            if any(sl.startswith(p) for p in _BODY_TRAILER_PREFIXES):
                break
            if not s.strip() and not kept:
                continue  # leading blank lines
            kept.append(s)
            if len(kept) >= max_lines + 4:  # over-collect so we can trim trailing blanks
                break
        while kept and not kept[-1].strip():
            kept.pop()
        if not kept:
            return ""
        normalized: list[str] = []
        for s in kept[:max_lines]:
            stripped = s.lstrip()
            if stripped.startswith(("* ", "• ")):
                indent = s[: len(s) - len(stripped)]
                normalized.append(indent + "- " + stripped[2:])
            else:
                normalized.append(s)
        out: list[str] = []
        total = 0
        for s in normalized:
            if total + len(s) + 1 > max_chars and out:
                break
            out.append(s)
            total += len(s) + 1
        return "\n".join(out)

    def _is_noise_commit(subj: str) -> bool:
        sl = subj.lower().strip()
        if any(sl.startswith(p) for p in _NOISE_PREFIXES):
            return True
        # chore: 의 진짜 noise 변종만 추가 차단. 일반 chore: 는 의미 있는 변경
        # (e.g. "chore: requirements.txt 추가") 일 수 있어 통과시킨다.
        if sl.startswith("chore:"):
            rest = sl[6:].strip()
            return any(rest.startswith(k) for k in _NOISE_CHORE_BODY)
        return False

    def _commit_match_text(subj: str) -> str:
        """Subject + a capped, trailer-stripped slice of the body (lowercased), so
        matching also sees the Korean context conventional commits put in the body
        (e.g. 'feat(tara): work' / body '- ISO 26262 HARA 위협분석 ...'). The cap via
        _format_body_for_desc strips git trailers / section markers to limit noise."""
        body = _format_body_for_desc(commit_bodies.get(subj, ""), max_lines=3)
        return (subj + " " + body).lower() if body else subj.lower()

    _pat_cache: dict[str, re.Pattern[str]] = {}
    # Inflectional-suffix allowlist for English keyword recall: task titles carry the
    # noun ('report') while commits use verb/plural forms ('reporting'/'reports').
    # Applied ONLY to single-token Latin terms len>=4, so it cannot widen short terms
    # into wrong matches (scan↛scandal, mark↛market — those suffixes aren't listed).
    # Scoped to the suggestion path's _en_pat; the shared _keyword_pattern (used by
    # match_commits_to_tasks) stays strict.
    _STEM_SUFFIX = r"(?:s|es|ed|ing|er|ers|or|ors|ion|ions|ation|ations|ment|ments|able|ible)?"

    def _en_pat(term: str) -> re.Pattern[str]:
        p = _pat_cache.get(term)
        if p is None:
            if len(term) >= 4 and re.fullmatch(r"[a-z0-9]+", term):
                p = re.compile(rf"(?<![a-z0-9]){re.escape(term)}{_STEM_SUFFIX}(?![a-z0-9])", re.IGNORECASE)
            else:
                p = _keyword_pattern(term)
            _pat_cache[term] = p
        return p

    def _term_in(term: str, text: str, text_ns: str) -> bool:
        """Does a search term appear in the commit text?

        - Hangul terms: substring, plus a whitespace-insensitive fallback ('위협분석'
          matches '위협 분석') — but only when the stripped term is >=4 chars, so a
          3-char token like '관리자' can't match across the '관리 자료실' word boundary.
        - English/Latin terms: word-boundary match (_keyword_pattern) so 'api' does NOT
          match inside 'rapid'. (Same boundary semantics as match_commits_to_tasks.)
        text is lowercased; text_ns is text with whitespace removed."""
        if any("가" <= ch <= "힣" for ch in term):
            if term in text:
                return True
            t = re.sub(r"\s+", "", term)
            return len(t) >= 4 and t in text_ns
        return bool(_en_pat(term).search(text))

    # Precompute commit match-text once (depends only on the subject, not the task):
    # _match_commits_for runs per task across Rule 2 + matched-parent + comment passes,
    # so this avoids re-parsing every commit body O(tasks) times.
    _mt = {s: _commit_match_text(s) for s in all_commits}
    _mt_ns = {s: re.sub(r"\s+", "", v) for s, v in _mt.items()}

    def _match_commits_for(task_title: str, task_key: str, body_aware: bool = True) -> list[str]:
        """Find commits relevant to a task by keyword matching.

        body_aware=True matches subject+body; False matches the subject only — used when
        cross-epic ambiguity means a body token must not ATTACH a commit to a (possibly
        foreign) task."""
        kw_task = local_sprint.get(task_key, {})
        keywords = [e.get("word", "").lower() for e in kw_task.get("keywords", [])
                     if e.get("word") and e.get("word", "").lower() not in _NOISE_KEYWORDS]
        # Live tasks are absent from the expired on-disk cache (kw_task == {} for them),
        # so also seed keywords from the title via the provider's tokenizer — the same
        # policy that built the live task keywords — instead of relying only on the
        # cache + a raw title split.
        if _kw_from_title:
            keywords += [e["word"] for e in _kw_from_title(task_title)
                         if e["word"] not in _NOISE_KEYWORDS]
        # Also use words from the title (exclude generic words)
        title_words = [w.lower() for w in task_title.split()
                       if len(w) >= 3 and w.lower() not in ("및", "위한", "통한", "결과")]
        search_terms = set(keywords + title_words)
        cited_shas = {m.lower() for m in re.findall(r"\b[0-9a-f]{7,40}\b", task_title)}
        if not search_terms and not cited_shas:
            return []
        matched = []
        for subj in all_commits:
            if _is_noise_commit(subj):
                continue
            _sha = commit_shas.get(subj, "").lower()
            if _sha and any(_sha.startswith(c) or c.startswith(_sha) for c in cited_shas):
                matched.append(subj)
                continue
            if body_aware:
                text, text_ns = _mt[subj], _mt_ns[subj]
            else:
                text = subj.lower()
                text_ns = re.sub(r"\s+", "", text)
            if any(_term_in(term, text, text_ns) for term in search_terms):
                matched.append(subj)
        return matched[:5]

    def _cited_commits_for(task_title: str) -> list[str]:
        """Commits whose sha is cited verbatim in the task/부작업 title — explicit
        provenance, stronger than keyword overlap."""
        cited = {m.lower() for m in re.findall(r"\b[0-9a-f]{7,40}\b", task_title)}
        if not cited:
            return []
        out = []
        for subj in all_commits:
            _sha = commit_shas.get(subj, "").lower()
            if _sha and any(_sha.startswith(c) or c.startswith(_sha) for c in cited):
                out.append(subj)
        return out[:5]

    for task in sprint_tasks:
        key = task.get("key", "")
        if not key:
            continue

        title = task.get("title", "")
        status = task.get("status", "")
        subtasks = task.get("subtasks", [])
        done_subs = [s for s in subtasks if s.get("status") == "done"]
        is_in_progress = status in ("진행 중", "in_progress")
        is_pending = status in ("예정", "pending")
        is_done = status in ("완료", "done")
        t_start = task.get("start", "")
        t_end = task.get("end", "")

        if is_done:
            continue

        # ── 하위작업 개별 제안 ──
        for sub in subtasks:
            skey = sub.get("key", "")
            stitle = sub.get("title", "")
            sst = sub.get("status", "")
            if not skey:
                continue

            # 진행 중 부작업 → 완료 처리 제안.
            # Status alone is NEVER completion evidence: the old path marked every
            # in-progress subtask as a medium-confidence complete action, which made the
            # unconfirmed batch button capable of closing unfinished Jira work. Require a
            # matching commit with an explicit completion marker.
            # Explicitly cited shas are the strongest evidence: a 부작업 whose title
            # names the commits it covers ("… (7890686, e290c4e)") is provably done.
            completion_commits: list[str] = _cited_commits_for(stitle)
            if not completion_commits and sst == "in_progress":
                # Keyword fallback, in-progress only. A PENDING 부작업 must never be
                # closed on keyword overlap: planned work whose title happens to carry
                # a completion word ("… 잔재 제거", "… 정리") would otherwise be
                # reported as finished before anyone started it.
                sub_commits = _match_commits_for(stitle, skey)
                completion_commits = [
                    c for c in sub_commits
                    if re.search(
                        r"(?i)(?:완료|종료|해결|complete(?:d)?|finish(?:ed)?|resolve(?:d)?|done)",
                        f"{c}\n{commit_bodies.get(c, '')}",
                    )
                ]
            # A pending 부작업 with cited-sha evidence is a complete candidate; one
            # WITHOUT evidence falls through to the start-transition rule below.
            if sst == "in_progress" or completion_commits:
                if not completion_commits:
                    continue
                sid += 1
                # Description: prefer Jira live, fall back to local sprint_tasks.json
                desc = sub.get("description", "")
                if not desc:
                    local_task = local_sprint.get(key, {})
                    for ls in local_task.get("subtasks", []):
                        if ls.get("title") == stitle:
                            desc = ls.get("description", "")
                            break
                # Say HOW it was completed, in the report register a manager reads:
                # what was done, ending in ~함. A bare "완료" tells them nothing.
                how_lines = "\n".join(
                    f"* {line}" for line in
                    (p for p in (_manager_phrase(c) for c in completion_commits[:3])
                     if _reads_as_work(p))
                )
                text = f"{stitle} 완료함."
                if how_lines:
                    text += f"\n{how_lines}"
                suggestions.append({
                    "id": f"s{sid}",
                    "task_key": skey,
                    "type": "complete",
                    "title": f"  └ {stitle} — 완료 처리",
                    "subtitle": f"{key} 하위작업 · {title}",
                    "suggested_text": text,
                    # status/comment-only — 부작업 설명 덮어쓰기 방지(설명은 텍스트에 이미 포함).
                    "suggested_description": "",
                    "reason": (
                        f"명시적 완료 커밋 {len(completion_commits)}건: "
                        + ", ".join(completion_commits[:2])
                    ),
                    "confidence": "high" if len(completion_commits) >= 2 else "medium",
                    "source_commits": completion_commits[:5],
                    "status": "pending",
                })

            # pending 부작업 + 상위 시작일 도래 → 시작 제안
            elif sst == "pending" and t_start:
                try:
                    if date.fromisoformat(t_start) <= today:
                        sid += 1
                        suggestions.append({
                            "id": f"s{sid}",
                            "task_key": skey,
                            "type": "transition",
                            "title": f"  └ {stitle} — 작업 시작",
                            "subtitle": f"{key} 하위작업 · {title} · 시작일 {t_start}",
                            "suggested_text": f"상위 작업({key}) 시작일 도래로 작업 시작함.",
                            # status-only — never re-write the 부작업's own description.
                            "suggested_description": "",
                            "reason": f"시작일 {t_start} ≤ 오늘",
                            "confidence": "low",
                            "status": "pending",
                        })
                except ValueError:
                    pass

        # ── 상위 작업 제안 ──

        # Rule 1: 부작업 전부 done → 상위 완료 보고
        if subtasks and len(done_subs) == len(subtasks) and is_in_progress:
            sid += 1
            sub_lines = []
            for s in done_subs:
                local_task = local_sprint.get(key, {})
                desc = s.get("description", "")
                if not desc:
                    for ls in local_task.get("subtasks", []):
                        if ls.get("title") == s.get("title"):
                            desc = ls.get("description", "")
                            break
                sub_lines.append(f"- {s.get('title', '')}: {desc or '완료'}")
            sub_results = "\n".join(sub_lines)
            suggestions.append({
                "id": f"s{sid}",
                "task_key": key,
                "type": "complete",
                "title": f"{title} — 전체 완료 보고",
                "subtitle": f"상위 작업 · 부작업 {len(done_subs)}/{len(subtasks)} 완료",
                "suggested_text": f"부작업 전건 완료로 종료 요청함.\n{sub_results}",
                # status/comment-only — never re-write the issue's own description.
                "suggested_description": "",
                "reason": f"부작업 {len(done_subs)}/{len(subtasks)} 완료",
                "confidence": "high",
                "status": "pending",
            })
            continue

        # Rule 2: 종료일 도래/초과 → 완료 처리 제안
        # Why: 종료일 당일에도 활성화해야 사용자가 "오늘 마감" 인 작업을
        # 미리 인지하고 완료 처리할 수 있다. (이전: <today, 누락 1일)
        if t_end and is_in_progress:
            try:
                end_date = date.fromisoformat(t_end)
                if end_date <= today:
                    sid += 1
                    days_over = (today - end_date).days
                    sub_status_lines = []
                    for s in subtasks:
                        st_label = {"done": "완료", "in_progress": "진행 중", "pending": "대기"}.get(s.get("status", ""), "?")
                        local_task = local_sprint.get(key, {})
                        detail = ""
                        live_desc = s.get("description", "")
                        if live_desc:
                            detail = f" ({live_desc[:50]})"
                        else:
                            for ls in local_task.get("subtasks", []):
                                if ls.get("title") == s.get("title") and ls.get("description"):
                                    detail = f" ({ls['description'][:50]})"
                                    break
                        sub_status_lines.append(f"- {s.get('title', '')}: {st_label}{detail}")
                    sub_report = "\n".join(sub_status_lines) if sub_status_lines else ""
                    if days_over == 0:
                        subtitle_period = f"종료일 {t_end} (오늘)"
                        text_prefix = f"종료일({t_end}) 도래."
                        when_text = f"종료일 {t_end} 도래"
                        over_label = "종료일 도래"
                    else:
                        subtitle_period = f"종료일 {t_end} ({days_over}일 경과)"
                        text_prefix = f"기한({t_end}) 대비 {days_over}일 경과."
                        when_text = f"종료일 {t_end} 경과"
                        over_label = f"기한 초과 ({days_over}일)"
                    # Evidence-gate confidence. A date-only "마감 도래" must not claim 'high'
                    # (the batch-approve signal nudging 종료 요청) without real proof of work:
                    # require a SUBJECT match or >=2 body matches. A lone body-only token is
                    # thin → medium; no evidence → low (medium if some subtasks are done).
                    subj_hits = _match_commits_for(title, key, body_aware=False)
                    body_hits = _match_commits_for(title, key)
                    if subj_hits or len(body_hits) >= 2:
                        rule2_conf = "high"
                    elif body_hits or done_subs:
                        rule2_conf = "medium"
                    else:
                        rule2_conf = "low"
                    # A date or keyword match proves neither implementation completion
                    # nor acceptance. Rule 2 is always a progress-check COMMENT. Actual
                    # complete actions come only from explicit completion evidence or
                    # the separate all-subtasks-done rule.
                    title_suffix = f"{over_label} — 진행 점검 필요"
                    rule2_closing = "진행 상황 점검 필요함."
                    _evidence = [
                        p for p in (_manager_phrase(c)
                                    for c in dict.fromkeys(subj_hits + body_hits))
                        if _reads_as_work(p)
                    ][:3]
                    if _evidence:
                        rule2_closing = (
                            "\n".join(f"* {line}" for line in _evidence)
                            + "\n" + rule2_closing
                        )
                    reason_text = f"{when_text} — 진행 상황 점검 필요"
                    suggestions.append({
                        "id": f"s{sid}",
                        "task_key": key,
                        "type": "comment",
                        "title": f"{title} — {title_suffix}",
                        "subtitle": f"상위 작업 · {subtitle_period} · 부작업 {len(done_subs)}/{len(subtasks)} 완료",
                        "suggested_text": f"{text_prefix}\n{sub_report}\n{rule2_closing}",
                        # status/comment-only card — never re-write the issue's own
                        # description (a stale snapshot would clobber concurrent edits).
                        "suggested_description": "",
                        "reason": f"{reason_text} ({len(done_subs)}/{len(subtasks)} 부작업 완료)",
                        "confidence": rule2_conf,
                        "status": "pending",
                    })
                    continue
            except ValueError:
                pass

        # Rule 3: 시작일 도래 + pending → 진행 중 전환
        if is_pending and t_start:
            try:
                if date.fromisoformat(t_start) <= today:
                    sid += 1
                    suggestions.append({
                        "id": f"s{sid}",
                        "task_key": key,
                        "type": "transition",
                        "title": f"{title} — 작업 시작",
                        "subtitle": f"상위 작업 · 시작일 {t_start}",
                        "suggested_text": f"시작일({t_start}) 도래로 작업 시작함.",
                        # status-only — never re-write the issue's own description.
                        "suggested_description": "",
                        "reason": f"시작일 {t_start} ≤ 오늘 {today.isoformat()}",
                        "confidence": "high",
                        "status": "pending",
                    })
                    continue
            except ValueError:
                pass

    # ── 커밋 기반 새 작업/하위작업 추가 제안 ──
    # Collect all keywords used by the "is this commit already covered?" gate.
    # Seed from the LIVE sprint tasks first (the tasks actually driving suggestions),
    # using the provider's tokenizer so the policy matches how live task keywords were
    # built — previously this used ONLY local_sprint (the expired on-disk cache), so in
    # production every live commit was tested against a stale, disjoint vocabulary and
    # real covered work got re-suggested as low-confidence add_subtask noise.
    all_keywords: set[str] = set()
    for t in sprint_tasks:
        for kw in t.get("keywords", []) or []:
            w = (kw.get("word", "") if isinstance(kw, dict) else str(kw)).lower()
            if w:
                all_keywords.add(w)
        if _kw_from_title:
            for e in _kw_from_title(t.get("title", "")):
                all_keywords.add(e["word"])
        for st in t.get("subtasks", []) or []:
            for w in st.get("title", "").lower().split():
                if len(w) >= 3 and w not in ("및", "위한", "통한"):
                    all_keywords.add(w)
    # Supplement with the local cache (covers tasks not in the live fetch).
    for lt in local_sprint.values():
        for kw in lt.get("keywords", []):
            w = kw.get("word", "").lower()
            if w:
                all_keywords.add(w)
        for st in lt.get("subtasks", []):
            for w in st.get("title", "").lower().split():
                if len(w) >= 3 and w not in ("및", "위한", "통한"):
                    all_keywords.add(w)

    # Find feature/fix commits that don't match any existing task keyword
    unmatched_commits: list[str] = []
    for subj in all_commits:
        if _is_noise_commit(subj):
            continue
        if not any(_term_in(kw, _mt[subj], _mt_ns[subj]) for kw in all_keywords):
            unmatched_commits.append(subj)

    # Group unmatched commits and suggest subtask additions
    if unmatched_commits and len(suggestions) < max_suggestions:
        # Pick the best parent PER COMMIT: score by word-overlap between commit
        # subject and task title. Falls back to the first in_progress / pending
        # task when overlap is zero (common when commits are English but tasks
        # are Korean), so the previous behavior remains the floor.
        _active_parents = [t for t in sprint_tasks if t.get("status") in ("진행 중", "in_progress")]
        if not _active_parents:
            _active_parents = [t for t in sprint_tasks if t.get("status") in ("예정", "pending")]

        def _pick_parent(commit_subj: str) -> tuple[dict[str, Any] | None, int]:
            """Return (best parent, word-overlap score). score 0 = no lexical overlap
            with any active task title — a guess, not a real match."""
            if not _active_parents:
                return None, -1
            # Include capped body tokens so a zero-subject-overlap commit can still
            # find its right parent via body context (epic isolation upstream bounds
            # the cross-epic risk; the 3-line cap bounds the noise).
            subj_words = {w for w in re.split(r"[\s,/\-_:()]+", _mt.get(commit_subj, commit_subj.lower())) if len(w) >= 3}
            best = _active_parents[0]
            best_score = -1
            for cand in _active_parents:
                title_lower = (cand.get("title") or "").lower()
                score = sum(1 for w in subj_words if w in title_lower)
                if score > best_score:
                    best, best_score = cand, score
            return best, best_score

        # Also suggest for commits that DO match a task but NOT any subtask
        # → suggests adding a new subtask for that specific area
        if len(unmatched_commits) > 3:
            _log_swallowed(
                "generate_jira_suggestions/unmatched_cap",
                RuntimeError(f"{len(unmatched_commits)} unmatched commits; only first 3 considered for add_subtask"),
            )
        _suppressed_orphans: list[str] = []
        for commit_subj in unmatched_commits[:3]:
            if len(suggestions) >= max_suggestions:
                break
            # Strip conventional commit prefix from the title; description gets a
            # richer template so the two fields show distinct, useful info.
            clean_full = _strip_cc_prefix(commit_subj)
            clean_title = clean_full[:60]
            best_parent, best_score = _pick_parent(commit_subj)
            # score>=1 → genuine title overlap, always attach. score==0 → only attach
            # when there's no cross-epic ambiguity; otherwise SUPPRESS so the commit
            # doesn't leak onto a foreign epic's task. A guess is labeled honestly and
            # stays 'low'; a strong (>=2 word) overlap earns 'medium'. evidence_score
            # tie-breaks within a confidence tier at the final sort.
            if best_parent and (best_score >= 1 or not _multi_epic_unscoped):
                _is_guess = best_score <= 0
                body_desc = _format_body_for_desc(commit_bodies.get(commit_subj, ""))
                desc = body_desc if body_desc else f"- {clean_full}"
                sid += 1
                suggestions.append({
                    "id": f"s{sid}",
                    "task_key": best_parent["key"],
                    "type": "add_subtask",
                    "title": f"{best_parent['title']} — 하위작업 추가",
                    "subtitle": f"부모: {best_parent['key']} · 미매칭 커밋 기반",
                    "suggested_text": clean_title,
                    "suggested_description": desc,
                    "reason": (
                        "기존 태스크와 단어 겹침 없음 — 부모 검토 필요"
                        if _is_guess
                        else f"커밋 \"{clean_full[:50]}\" 이 {best_parent['key']} 제목과 겹침 (부작업 미존재)"
                    ),
                    "confidence": "medium" if best_score >= 2 else "low",
                    "evidence_score": float(max(best_score, 0)),
                    "status": "pending",
                    # dedup keys add_subtask on the source commit, not the truncated text.
                    "_src_commit": commit_subj,
                    # 부모 일정을 미리 채워두면 사용자는 변경할 때만 손대면 된다.
                    "parent_start": best_parent.get("start") or "",
                    "parent_end": best_parent.get("end") or "",
                })
            elif best_parent:
                # zero-overlap under multi-epic ambiguity → suppressed to avoid a
                # cross-epic leak; record so "0 제안 / 빈 보드" isn't mistaken for a
                # genuinely-covered sprint (symmetric with the unmatched/cap logs).
                _suppressed_orphans.append(commit_subj)
        if _suppressed_orphans:
            _log_swallowed(
                "generate_jira_suggestions/orphan_suppressed",
                RuntimeError(
                    f"{len(_suppressed_orphans)} unmatched commits suppressed under multi-epic "
                    f"ambiguity (need manual triage): {[c[:50] for c in _suppressed_orphans]}"
                ),
            )

    # Find commits matching a parent task but not covered by any subtask
    for task in sprint_tasks:
        if len(suggestions) >= max_suggestions:
            break
        tkey = task.get("key", "")
        ttitle = task.get("title", "")
        if task.get("status") in ("완료", "done"):
            continue
        # In a multi-epic shared sprint with no epic_scope, require a SUBJECT match to
        # attach — a body token coincidentally naming another epic's task would otherwise
        # leak across epics (the body-matching change reopened the #5 leak on this path).
        # Single-epic / epic_scoped paths keep full subject+body matching.
        task_commits = _match_commits_for(ttitle, tkey, body_aware=not _multi_epic_unscoped)
        if not task_commits:
            continue
        # Check which commits are NOT covered by any subtask title
        existing_sub_words = set()
        for s in task.get("subtasks", []):
            for w in s.get("title", "").lower().split():
                if len(w) >= 3:
                    existing_sub_words.add(w)
        for tc in task_commits[:2]:
            tc_words = set(w.lower() for w in tc.split() if len(w) >= 3)
            # If commit has significant words not in any subtask → new area
            new_words = tc_words - existing_sub_words - {"feat", "fix", "chore", "test", "refactor"}
            if len(new_words) >= 2:
                clean_full = _strip_cc_prefix(tc)
                clean_title = clean_full[:60]
                body_desc = _format_body_for_desc(commit_bodies.get(tc, ""))
                desc = body_desc if body_desc else f"- {clean_full}"
                sid += 1
                suggestions.append({
                    "id": f"s{sid}",
                    "task_key": tkey,
                    "type": "add_subtask",
                    "title": f"{ttitle} — 하위작업 추가",
                    "subtitle": f"부모: {tkey} · 신규 영역 커밋 감지",
                    "suggested_text": clean_title,
                    "suggested_description": desc,
                    "reason": f"커밋이 {tkey} 매칭되나 기존 부작업에 없는 영역",
                    "confidence": "medium",
                    # More matching commits / more new words → stronger evidence → ranks
                    # higher within the medium tier at the final sort.
                    "evidence_score": 0.5 * len(task_commits) + float(len(new_words)),
                    "status": "pending",
                    # dedup keys add_subtask on the source commit, not the truncated text.
                    "_src_commit": tc,
                    # 부모 일정을 미리 채워두면 사용자는 변경할 때만 손대면 된다.
                    "parent_start": task.get("start") or "",
                    "parent_end": task.get("end") or "",
                })
                break

    # ── 진행 상황 코멘트 (커버리지 갭) ──
    # An in_progress task with commit evidence but no rule-based complete/transition
    # suggestion produces nothing today — visible work, silent tool. Emit a low-friction
    # 'comment' suggestion (non-destructive, reversible; the type is wired end-to-end —
    # icon/label/jira_proxy add_comment — but was never emitted) to surface the activity.
    # Exclude tasks that already produced ANY card (complete/transition/add_subtask) so a
    # comment doesn't pile a second card on the same evidence and burn the cap.
    _covered_keys = {s.get("task_key") for s in suggestions
                     if s.get("type") in ("complete", "transition", "add_subtask")}

    def _clip_subj(c: str, limit: int = 40) -> str:
        """Clean a commit subject for a progress note: drop the cc-prefix, clip on the
        last space (not mid-word; works for Korean eojeol too) with an ellipsis."""
        s = _strip_cc_prefix(c)
        if len(s) <= limit:
            return s
        head = s[:limit]
        return (head.rsplit(" ", 1)[0] if " " in head else s[:limit - 1]) + "…"

    for task in sprint_tasks:
        if len(suggestions) >= max_suggestions:
            break
        if task.get("status") not in ("진행 중", "in_progress"):
            continue
        tkey = task.get("key", "")
        if not tkey or tkey in _covered_keys:
            continue
        # Subject-only under multi-epic ambiguity (same leak guard as the matched-parent
        # loop) so a body-only foreign-epic match can't surface as a comment either.
        tcommits = _match_commits_for(task.get("title", ""), tkey, body_aware=not _multi_epic_unscoped)
        if len(tcommits) < 2:
            continue
        sid += 1
        # Dedup near-identical iterations of the same feature by 15-char prefix so the
        # note doesn't read as a machine dump of repeated subjects.
        _seen_pref: set[str] = set()
        _lines: list[str] = []
        for _c in tcommits[:3]:
            _line = _clip_subj(_c)
            _pref = _line[:15].lower()
            if _pref in _seen_pref:
                continue
            _seen_pref.add(_pref)
            _lines.append(_line)
        _summ = "; ".join(_lines)
        suggestions.append({
            "id": f"s{sid}",
            "task_key": tkey,
            "type": "comment",
            "title": f"{task.get('title', '')} — 진행 상황 코멘트",
            "subtitle": f"상위 작업 · 관련 커밋 {len(tcommits)}건",
            "suggested_text": f"이번 스프린트 진행 사항: {_summ}",
            "suggested_description": "",
            "reason": f"{tkey} 관련 커밋 {len(tcommits)}건 — 진행 상황 공유 권장",
            "confidence": "medium" if len(tcommits) >= 3 else "low",
            "evidence_score": float(len(tcommits)),
            "status": "pending",
        })

    # Dedup: the unmatched-commit loop and the matched-parent loop can both emit an
    # add_subtask for the same (task_key, suggested_text) when a commit matches a
    # parent's title but isn't in any keyword set — producing identical cards. Keep
    # first occurrence (the higher-confidence emitter runs first in most paths).
    import hashlib

    def _stable_id(task_key: str, stype: str, disc: str) -> str:
        # Content-stable id (not a positional s{n}) so a regen, which can shift order
        # when an upstream task is added/removed, keeps the SAME id for the same logical
        # suggestion. Required for status-merge-on-regen and to stop a stale browser tab
        # from approving an id that now points at a different card. Discriminator is the
        # source commit for add_subtask, else just (task_key,type) — NOT the truncated
        # suggested_text, so a reworded summary doesn't orphan a still-pending card.
        h = hashlib.sha1(f"{task_key}|{stype}|{disc}".encode("utf-8")).hexdigest()[:10]
        return f"s{h}"

    _seen_sig: set[tuple] = set()
    _deduped: list[dict[str, Any]] = []
    for _s in suggestions:
        # Planning proposals already carry a content-stable id + Jira-side dedupe
        # marker from workflow.jira_planning. Preserve both. Falling through to the
        # legacy (task_key,type,disc) id would assign every keyless create_task the
        # same id, so distinct plans would overwrite/collapse in persistence and UI.
        _marker = str(_s.get("dedupe_marker") or "")
        if _marker:
            _sig = ("dedupe_marker", _marker)
            if _sig in _seen_sig:
                continue
            _seen_sig.add(_sig)
            if not _s.get("id"):
                _s["id"] = _stable_id(
                    _s.get("task_key", ""),
                    _s.get("type", "create_task"),
                    _marker,
                )
            _deduped.append(_s)
            continue
        # add_subtask cards key on the SOURCE commit, not the 60-char-truncated text:
        # the same commit can land in BOTH the unmatched and matched-parent loops on
        # different parents (different task_key) → keying on src collapses those to one;
        # and two DISTINCT commits sharing a 60-char prefix stay distinct (the old
        # (task_key, type, suggested_text) key would have wrongly merged them).
        _src = _s.pop("_src_commit", None)
        if _s.get("type") == "add_subtask" and _src:
            _sig = ("add_subtask", _src)
            _disc = _src
        else:
            _sig = (_s.get("task_key", ""), _s.get("type", ""), _s.get("suggested_text", ""))
            _disc = ""
        if _sig in _seen_sig:
            continue
        _seen_sig.add(_sig)
        _s["id"] = _stable_id(_s.get("task_key", ""), _s.get("type", ""), _disc)
        _deduped.append(_s)
    suggestions = _deduped

    # Attach epic_key / epic_summary so the suggestion review panel can group
    # cards by 큰틀 (Epic). Subtask suggestions inherit their parent's Epic.
    task_epic_map: dict[str, tuple[str, str]] = {}
    for _t in sprint_tasks:
        _ek = _t.get("epic_key") or ""
        _es = _t.get("epic_summary") or ""
        if _t.get("key"):
            task_epic_map[_t["key"]] = (_ek, _es)
        for _sub in _t.get("subtasks") or []:
            if _sub.get("key"):
                task_epic_map[_sub["key"]] = (_ek, _es)
    for _s in suggestions:
        _k = _s.get("task_key", "")
        if _k in task_epic_map:
            _ek, _es = task_epic_map[_k]
            _s["epic_key"] = _ek
            _s["epic_summary"] = _es

    # Optimistic revision for editable create-task cards. The proxy verifies this
    # base digest before applying user edits, so a same-day report regeneration
    # cannot make a stale browser approve a different revision under the same id.
    try:
        from workflow.jira_apply import proposal_revision

        for _s in suggestions:
            if _s.get("type") == "create_task":
                _s["proposal_revision"] = proposal_revision(_s)
    except Exception as exc:
        _log_swallowed("generate_jira_suggestions/proposal_revision", exc)

    # Confidence-aware truncation: the per-subtask loop appends medium/low cards
    # without a max_suggestions guard, so a task with many subtasks could push a
    # later task's high-confidence Rule 1/2/3 parent suggestion past the cap. Sort
    # by confidence (stable → original order preserved within a tier) before slicing
    # so high-value suggestions are never crowded out by low-value ones.
    # Primary key: confidence tier (high first). Secondary: evidence_score desc, so
    # within a tier a strongly-evidenced card (more matching commits / word overlap)
    # outranks a weakly-evidenced one instead of relying on accidental insertion order
    # — important when the [:max_suggestions] cut falls among same-tier cards.
    _conf_rank = {"high": 0, "medium": 1, "low": 2}
    suggestions.sort(key=lambda s: (_conf_rank.get(s.get("confidence", "low"), 2),
                                    -float(s.get("evidence_score", 0.0))))
    # Make the silent cap visible: a dropped card is indistinguishable from a
    # correctly-empty sprint without this. _log_swallowed only writes stderr, so the
    # return shape is unchanged. (failure mode #1 in the pipeline is "0 suggestions".)
    if len(suggestions) > max_suggestions:
        _dropped = suggestions[max_suggestions:]
        _log_swallowed(
            "generate_jira_suggestions/capped",
            RuntimeError(
                f"dropped {len(_dropped)} of {len(suggestions)} cards at cap={max_suggestions}: "
                f"{[(d.get('task_key'), d.get('type'), d.get('confidence')) for d in _dropped]}"
            ),
        )
    return suggestions[:max_suggestions]


def build_fallback_jira_doc(doc_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    # NOTE: doc_type is kept for API stability — callers (tests + main) pass it
    # positionally even though the fallback shape is doc-type-agnostic today.
    del doc_type
    commits = payload["recent_commits"]
    work_type = work_type_label(payload["work_type"])
    source_insights = list(payload.get("source_insights") or [])
    sprint_tasks = list(payload.get("sprint_tasks") or [])

    # Sprint task 기반 completed / in_progress / remaining 분류
    completed_tasks = []
    in_progress_tasks = []
    remaining_tasks = []
    for task in sprint_tasks:
        # .get() throughout: live JiraApiTaskProvider task dicts lack hit_count/start/end,
        # and this fallback runs OUTSIDE the Gemini try — a hard subscript would crash the
        # whole jira doc instead of degrading.
        entry = f"[{task.get('key', '')}] {task.get('title', '')}"
        if task.get("related_commits"):
            entry += f" — {', '.join(task['related_commits'][:2])}"
        status = task.get("status", "")
        if status == "완료":
            # 완료 상세 내역 추가
            done_subtasks = [s for s in task.get("subtasks", []) if s.get("status") == "done"]
            completed_tasks.append(entry)
            for s in done_subtasks:
                completed_tasks.append(f"  ✅ {s.get('title', '')}: {s.get('description', '')}")
        elif status == "진행 중":
            # Every 진행 중 task goes to in_progress so the doc body agrees with the
            # task-board badge (which renders the raw status). Annotate — not demote to
            # 잔여 — when no commit matched this period, preserving the "no recent
            # activity" signal without contradicting the board in the same report.
            in_progress_tasks.append(entry + ("" if task.get("hit_count", 0) else " (커밋 미매칭)"))
        else:
            remaining_tasks.append(entry)

    # 커밋 기반 보충
    if not completed_tasks and not in_progress_tasks:
        completed_tasks = [c["subject"] for c in commits[:5]] or ["집계된 완료 항목이 없습니다."]

    # task_board: 작업별 하위작업 구조
    task_board = []
    for task in sprint_tasks:
        subtasks = task.get("subtasks", [])
        task_board.append({
            "key": task.get("key", ""),
            "title": task.get("title", ""),
            "status": task.get("status", ""),
            "period": f"{task.get('start', '')} ~ {task.get('end', '')}",
            "subtasks": subtasks,
            "subtask_progress": task.get("subtask_progress", f"0/{len(subtasks)}"),
            "related_commits": task.get("related_commits", []),
        })

    return {
        "title": f"[{work_type}] {payload['today']} 스프린트 현황",
        "summary": source_insights[0] if source_insights else f"{work_type} 유형 작업에 대한 스프린트 현황입니다.",
        "task_name": f"{payload['repository']} {work_type} 작업",
        "task_goal": "Jira 스프린트 작업 기반으로 계획, 진행, 완료 현황을 추적합니다.",
        "scope": [f"[{t.get('key', '')}] {t.get('title', '')}" for t in sprint_tasks if t.get("status") == "진행 중"][:4] or ["스프린트 작업 범위 확인 필요"],
        "completed": completed_tasks or ["완료된 작업이 없습니다."],
        "in_progress": in_progress_tasks or ["진행 중인 작업이 없습니다."],
        "remaining": remaining_tasks or ["잔여 작업이 없습니다."],
        "task_board": task_board,
        "validation": ["커밋-작업 매핑 확인", "하위작업 완료 여부 점검"],
        "risks": ["미커밋 변경이 남아 있으면 결과 정리에 추가 확인이 필요합니다."] if payload["uncommitted_count"] else ["즉시 보이는 로컬 미커밋 변경은 없습니다."],
        "links": [item.get("html_url", "") for item in payload.get("github", {}).get("commits", [])[:5] if item.get("html_url")] or [],
        "status_summary": {
            "completed_count": len(completed_tasks),
            "in_progress_count": len(in_progress_tasks),
            "remaining_count": len(remaining_tasks),
        },
    }

def format_top_file_signal(payload: dict[str, Any], limit: int = 3) -> list[str]:
    diff_summary = payload.get("diff_summary") or {}
    items = diff_summary.get("top_files") or []
    return [
        f"{item.get('path', '')} (+{int(item.get('added', 0))}/-{int(item.get('deleted', 0))})"
        for item in items[:limit]
    ]


def format_area_signal(payload: dict[str, Any], limit: int = 3) -> list[str]:
    return [f"{item['area']} ({item['count']} files)" for item in (payload.get("top_areas") or [])[:limit]]


def build_fallback_sections(report_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    commits = payload["recent_commits"]
    areas = payload["top_areas"]
    uncommitted_count = payload["uncommitted_count"]
    work_type = work_type_label(payload["work_type"])
    diff = payload.get("diff_summary") or {}
    top_files = format_top_file_signal(payload, limit=3)
    area_signals = format_area_signal(payload, limit=3)
    commit_count = int(payload.get("commit_count", 0))
    changed_count = int(payload.get("changed_file_count", 0))
    total_added = int(diff.get("total_added", 0))
    total_deleted = int(diff.get("total_deleted", 0))
    source_insights = list(payload.get("source_insights") or [])

    if report_type == "daily":
        return {
            "title": f"데일리 리포트 - {payload['today']}",
            "summary": [
                f"{payload['window_start']}~{payload['window_end']} 기준 커밋 {commit_count}건, 변경 파일 {changed_count}건, 라인 변화 +{total_added}/-{total_deleted}가 확인됐습니다.",
                f"이번 작업은 {work_type} 유형으로 분류되며 중심 변경 영역은 {', '.join(area_signals) if area_signals else '주요 변경 영역 없음'} 입니다.",
                *source_insights[:2],
                f"가장 영향이 큰 파일은 {top_files[0]} 입니다." if top_files else "상위 영향 파일은 아직 집계되지 않았습니다.",
                *(f"최근 커밋: {entry['subject']}" for entry in commits[:2]),
            ][:6],
            "completed": [
                *source_insights[:2],
                *(f"{entry['subject']} · {entry['author']} · {entry['time']}" for entry in commits[:5]),
                *(f"핵심 영향 파일: {item}" for item in top_files[:2]),
            ][:7] or ["집계 구간 내 완료된 변경이 없습니다."],
            "focus": [
                *(f"소스 근거 확인: {item}" for item in source_insights[:2]),
                *(f"{item['area']} 영역 점검 및 후속 검증 정리 ({item['count']} files)" for item in areas[:3]),
                *(f"우선 검토 파일: {item}" for item in top_files[:2]),
            ][:6] or ["오늘 집중할 핵심 변경 영역을 다시 정리해야 합니다."],
            "risks": [
                (f"미커밋 변경 {uncommitted_count}건이 남아 있어 결과 정리와 Jira 반영 전에 추가 확인이 필요합니다." if uncommitted_count else "즉시 보이는 로컬 미커밋 변경 리스크는 없습니다."),
                (f"상위 영향 파일 {top_files[0]} 중심 회귀 검증이 필요합니다." if top_files else "영향 파일 기준의 추가 검증 포인트는 제한적입니다."),
                (f"변경이 {', '.join(area_signals[:2])}에 집중돼 있어 연관 기능 회귀 가능성을 점검해야 합니다." if len(area_signals) >= 2 else "주요 변경 영역에 대한 기본 점검은 계속 필요합니다."),
            ][:4],
            "next_actions": [
                *(f"{item['area']} 영역 검증 결과와 후속 조치를 정리합니다." for item in areas[:3]),
                ("미커밋 변경을 정리한 뒤 Jira 계획과 결과 문서를 갱신합니다." if uncommitted_count else "Jira 계획과 결과 문서를 최신 기준으로 유지합니다."),
                *(f"핵심 파일 리뷰 마감: {item}" for item in top_files[:1]),
            ][:5],
        }
    if report_type == "plan":
        return {
            "title": f"진행 계획서 - {payload['today']}",
            "summary": [
                f"최근 변경 이력을 기준으로 {work_type} 유형 작업 계획 초안을 작성했습니다.",
                f"우선 점검 대상 영역은 {', '.join(area_signals) if area_signals else '주요 변경 영역 없음'} 입니다.",
                *source_insights[:2],
                (f"핵심 영향 파일 {top_files[0]} 기준으로 검토 순서를 잡는 것이 좋습니다." if top_files else "영향 파일 기준 추가 정리가 필요합니다."),
            ],
            "priority_actions": [
                ("미커밋 변경을 먼저 정리하고 커밋 단위를 분리합니다." if uncommitted_count else "최근 변경사항의 검증 범위와 결과를 먼저 확정합니다."),
                *(f"핵심 변경 해석 반영: {item}" for item in source_insights[:2]),
                *(f"{item['area']} 영역 작업 범위와 Jira 하위작업을 정리합니다." for item in areas[:3]),
                *(f"우선 리뷰 파일: {item}" for item in top_files[:2]),
            ][:6],
            "mid_term_actions": [f"{item['area']} 영역 문서, 테스트, 검증 기록을 보강합니다." for item in areas[:3]] or ["다음 요구사항 후보와 중기 작업을 재정리합니다."],
            "risks": [
                f"변경 파일 {changed_count}건 규모이므로 검증 누락 없이 영역별 점검이 필요합니다.",
                ("미커밋 변경이 남아 있어 작업 경계가 흐려질 수 있습니다." if uncommitted_count else "현재 기준 큰 작업 경계 이슈는 보이지 않습니다."),
            ],
            "notes": [
                "자동 생성 초안이므로 실제 Jira 우선순위와 담당 범위에 맞춰 조정해야 합니다.",
                (f"상위 영향 파일: {', '.join(top_files[:2])}" if top_files else "상위 영향 파일 정보는 아직 제한적입니다."),
            ],
        }
    if report_type == "weekly":
        result = {
            "title": f"주간 리포트 - {payload['window_start']} to {payload['window_end']}",
            "summary": [
                f"주간 기준 커밋 {commit_count}건, 변경 파일 {changed_count}건, 라인 변화 +{total_added}/-{total_deleted}가 누적되었습니다.",
                f"이번 주 중심 영역은 {', '.join(area_signals) if area_signals else '주요 변경 영역 없음'} 입니다.",
                *source_insights[:2],
            ],
            "highlights": [*source_insights[:2], *[f"{entry['subject']} · {entry['author']}" for entry in commits[:5]]] or ["이번 주 집계된 커밋이 없습니다."],
            "areas": [*source_insights[:3], *[f"{item['area']} {item['count']}건 변경 · 상위 파일 리뷰 필요" for item in areas[:5]]] or ["주요 변경 영역이 없습니다."],
            "risks": [
                (f"상위 영향 파일 {top_files[0]} 중심 회귀 검증이 필요합니다." if top_files else "상위 영향 파일 기준 추가 검증 포인트는 제한적입니다."),
                "다음 주 초반에는 이번 주 누적 변경의 결과 정리와 검증 마감이 필요합니다.",
            ],
            "next_week": [f"{item['area']} 영역 일정 정리 및 검증 완료" for item in areas[:3]] or ["다음 주 우선순위와 검증 계획을 다시 정리합니다."],
        }
        result["sprint_summary"] = _build_sprint_summary(payload)
        return result
    result = {
        "title": f"월간 리포트 - {payload['window_start']} to {payload['window_end']}",
        "summary": [
            f"월간 기준 커밋 {commit_count}건, 변경 파일 {changed_count}건, 라인 변화 +{total_added}/-{total_deleted}가 누적되었습니다.",
            f"월간 중심 영역은 {', '.join(area_signals) if area_signals else '주요 변경 영역 없음'} 입니다.",
            *source_insights[:2],
        ],
        "highlights": [*source_insights[:2], *[f"{entry['subject']} · {entry['author']}" for entry in commits[:6]]] or ["이번 달 집계된 커밋이 없습니다."],
        "areas": [*source_insights[:3], *[f"{item['area']} {item['count']}건 변경 · 구조 점검 필요" for item in areas[:6]]] or ["주요 변경 영역이 없습니다."],
        "risks": [
            "반복 변경 영역은 설계 문서와 구조 점검을 함께 보강해야 합니다.",
            (f"상위 영향 파일 {top_files[0]} 기준으로 다음 달 우선순위를 정리해야 합니다." if top_files else "상위 영향 파일 기준 다음 달 우선순위 정리가 필요합니다."),
        ],
        "next_month": [f"{item['area']} 영역 구조 안정화와 검증 계획을 수립합니다." for item in areas[:3]] or ["다음 달 우선순위와 검증 계획을 다시 정리합니다."],
    }
    result["sprint_summary"] = _build_sprint_summary(payload)
    return result

def ask_gemini_for_sections(report_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    cfg = choose_gemini_config()
    if not cfg:
        raise RuntimeError("No Gemini config available")
    adapter = get_adapter(cfg)
    schemas = {
        "daily": '{"title": str, "summary": [str], "completed": [str], "focus": [str], "risks": [str], "next_actions": [str]}',
        # ``tasks`` is the Jira-ready expansion of priority_actions. The two
        # coexist on purpose: the plan document renders the flat list, while
        # workflow.jira_planning reads the structured records (it prefers the
        # record when both carry the same summary) to build a review card a
        # human can approve without rewriting it.
        "plan": (
            '{"title": str, "summary": [str], "priority_actions": [str], '
            '"mid_term_actions": [str], '
            '"tasks": [{"summary": str, "purpose": str, "problem": str, '
            '"scope": [str], "out_of_scope": [str], "acceptance_criteria": [str], '
            '"subtasks": [{"summary": str, "description": str, "acceptance_criteria": [str]}], '
            '"remaining_work": [str], "risks": [str]}], '
            '"risks": [str], "notes": [str]}'
        ),
        "weekly": '{"title": str, "summary": [str], "highlights": [str], "areas": [str], "risks": [str], "next_week": [str]}',
        "monthly": '{"title": str, "summary": [str], "highlights": [str], "areas": [str], "risks": [str], "next_month": [str]}',
        "jira": '{"title": str, "summary": str, "task_name": str, "task_goal": str, "scope": [str], "completed": [str], "in_progress": [str], "remaining": [str], "task_board": [{"key": str, "title": str, "status": str, "period": str, "subtasks": [str], "related_commits": [str]}], "validation": [str], "risks": [str], "links": [str], "status_summary": {"completed_count": int, "in_progress_count": int, "remaining_count": int}}',
    }
    system = (
        "You are an engineering reporting assistant. "
        "Write concise Korean project-management text based only on the provided context. "
        "Do not invent facts. Return JSON only."
    )
    user = (
        f"Generate a {report_type} document in Korean.\n"
        f"Required schema: {schemas[report_type]}\n"
        "Rules:\n"
        "- Use short, practical business language.\n"
        "- Reflect GitHub commit URLs or PRs when available.\n"
        "- Keep the work type framing consistent.\n"
        f"- Domain profile: {payload.get('domain_profile_name', '')}\n"
        f"- Domain focus: {', '.join(payload.get('domain_focus') or [])}\n"
        "- For jira, use ONLY task keys that appear in payload.sprint_tasks[].key. NEVER invent new keys (no APPL-001, APPL-101, etc.). If sprint_tasks is empty, return task_board: [] and leave completed/in_progress/remaining empty.\n"
        "- For each task_board entry, copy key/title/start/end from sprint_tasks; do not paraphrase or translate keys.\n"
        "- Show each task with its subtasks, status (완료/진행 중/예정), and related commits.\n"
        "- For daily/weekly/monthly/plan, when referencing Jira tasks in narrative text, quote keys exactly as they appear in payload.sprint_tasks[].key. Do not invent keys.\n"
        "- For plan, write one `tasks` entry for EVERY `priority_actions` and `mid_term_actions` item, reusing that exact sentence as `tasks[].summary`, so the flat lists and the structured list stay linked and no action reaches review without a body.\n"
        "- Each plan `tasks` entry reads like a Jira ticket a developer can start without asking questions: purpose = 왜 하는지 한 문장, problem = 지금 상태와 문제 1~2문장, scope/out_of_scope = 포함·제외 항목, acceptance_criteria = 판정 가능한 한국어 2개 이상(수치·'0건'·'이상' 등), subtasks = 3~5개이며 각각 summary(짧은 제목) + description(1~2문장) + acceptance_criteria 1개.\n"
        "- Ground every plan `tasks` sentence in the supplied context (commits, changed files, sprint tasks). If the context does not support a field, omit that field instead of inventing content.\n"
        "- No markdown fence, JSON only.\n\n"
        f"Context JSON:\n{compact_json(payload)}"
    )
    result = adapter.generate(
        [{"role": "system", "content": system}, {"role": "user", "content": user}],
        temperature=0.3,
        # A cap, not a spend: only generated tokens are billed. 4096 truncated the
        # plan document once `tasks` started carrying per-ticket narrative and a
        # 3~5 step breakdown, and a truncated body fails json.loads outright.
        max_tokens=8192 if report_type == "plan" else 4096,
        timeout=180.0,
    )
    data = json.loads(clean_json_block(result.get("output", "")))
    if not isinstance(data, dict):
        raise ValueError("LLM output is not a JSON object")
    return data


def build_fallback_ai_team_analysis(payload: dict[str, Any]) -> dict[str, list[str]]:
    source_insights = list(payload.get("source_insights") or [])
    areas = list(payload.get("top_areas") or [])
    diff = payload.get("diff_summary") or {}
    top_files = diff.get("top_files") or []
    return {
        "structure": [
            *(
                source_insights[:1]
                or [f"{payload.get('domain_profile_name', '프로젝트')} 기준 핵심 구조 변경을 상위 변경 영역과 영향 파일 기준으로 다시 정리해야 합니다."]
            ),
            *(f"{item['area']} 영역이 구조 변경 중심 축입니다. ({item['count']} files)" for item in areas[:2]),
        ][:3],
        "quality": [
            *(
                source_insights[1:2]
                or [f"{payload.get('domain_profile_name', '프로젝트')} 관점에서 품질, validation, coverage 관련 파일을 우선 검토해야 합니다."]
            ),
            f"{payload.get('domain_profile_name', '프로젝트')} 기준 검증 완료 조건을 정리합니다.",
            *(f"품질 영향 파일: {item.get('path', '')}" for item in top_files[:1]),
        ][:3],
        "feature": [
            *(
                source_insights[2:3]
                or [f"{payload.get('domain_profile_name', '프로젝트')} 기준 기능 영향은 화면/API/워크플로우 변경 파일과 연결해서 정리해야 합니다."]
            ),
            f"{payload.get('domain_profile_name', '프로젝트')} 사용자 흐름 또는 작업 흐름 변화가 있으면 영향도를 요약합니다.",
            *(f"기능 영향 파일: {item.get('path', '')}" for item in top_files[1:2]),
        ][:3],
        "jira_strategy": [
            f"상위 작업은 {payload.get('domain_profile_name', '프로젝트')}의 큰 변경 흐름 1개로 유지합니다.",
            *(f"{item['area']} 영역을 하위작업 단위로 정리합니다." for item in areas[:3]),
        ][:4],
    }


def ask_gemini_for_team_analysis(payload: dict[str, Any]) -> dict[str, list[str]]:
    cfg = choose_gemini_config()
    if not cfg:
        raise RuntimeError("No Gemini config available")
    adapter = get_adapter(cfg)
    system = (
        "You are a Gemini-based engineering reporting team. "
        "Act as four roles: structure analyst, quality analyst, feature analyst, and Jira planner. "
        "Use only the supplied context. Return JSON only."
    )
    user = (
        "Analyze the repository context in Korean.\n"
        'Required schema: {"structure":[str], "quality":[str], "feature":[str], "jira_strategy":[str]}\n'
        "Rules:\n"
        "- structure: explain how the source/code structure changed.\n"
        "- quality: explain how quality, validation, test, or coverage improved.\n"
        "- feature: explain user-facing or workflow-facing impact.\n"
        "- jira_strategy: explain parent task framing and grouped subtasks. Reference Epic/task names ONLY from payload.sprint_tasks; never invent Epic titles or APPL keys.\n"
        "- Keep each list to 2-4 concise bullets.\n"
        "- Mention concrete modules or paths when evidence is strong.\n"
        f"- Domain profile: {payload.get('domain_profile_name', '')}\n"
        f"- Domain focus: {', '.join(payload.get('domain_focus') or [])}\n"
        "- No markdown fence, JSON only.\n\n"
        f"Context JSON:\n{compact_json(payload)}"
    )
    result = adapter.generate(
        [{"role": "system", "content": system}, {"role": "user", "content": user}],
        temperature=0.2,
        max_tokens=3072,
        timeout=180.0,
    )
    data = json.loads(clean_json_block(result.get("output", "")))
    if not isinstance(data, dict):
        raise ValueError("LLM team analysis output is not a JSON object")
    return {
        "structure": [str(item) for item in (data.get("structure") or []) if str(item).strip()][:4],
        "quality": [str(item) for item in (data.get("quality") or []) if str(item).strip()][:4],
        "feature": [str(item) for item in (data.get("feature") or []) if str(item).strip()][:4],
        "jira_strategy": [str(item) for item in (data.get("jira_strategy") or []) if str(item).strip()][:4],
    }


def build_auto_commit_status_items(status: dict[str, Any]) -> list[str]:
    if not status:
        return []
    result = [f"상태: {status.get('status', 'unknown')}"]
    if status.get("branch"):
        result.append(f"브랜치: {status.get('branch')}")
    if status.get("commit"):
        result.append(f"커밋: {status.get('commit')}")
    if status.get("message"):
        result.append(f"메시지: {status.get('message')}")
    if status.get("changed_files") is not None:
        result.append(f"변경 파일 수: {status.get('changed_files')}")
    if status.get("error"):
        result.append(f"오류: {status.get('error')}")
    return result[:5]


def _render_sprint_summary(lines: list[str], sections: dict[str, Any], period_label: str) -> None:
    """Render sprint task summary into weekly/monthly markdown."""
    sprint_summary = list(sections.get("sprint_summary") or [])
    if not sprint_summary:
        return
    # 완료/진행 중 필터
    completed = [t for t in sprint_summary if t["status"] == "완료"]
    in_progress = [t for t in sprint_summary if t["status"] == "진행 중"]
    lines.extend(["", f"## {period_label} 스프린트 작업 현황", ""])
    if completed:
        lines.append(f"### 완료된 작업 ({len(completed)}건)")
        lines.append("")
        for t in completed:
            lines.append(f"**[{t['key']}] {t['title']}** ({t['subtask_progress']})")
            if t.get("completion_details"):
                lines.append("- 완료 내역:")
                for detail in t["completion_details"]:
                    lines.append(f"  - ✅ {detail}")
            if t.get("related_commits"):
                lines.append("- 관련 커밋:")
                for rc in t["related_commits"][:3]:
                    lines.append(f"  - {rc}")
            lines.append("")
    if in_progress:
        lines.append(f"### 진행 중인 작업 ({len(in_progress)}건)")
        lines.append("")
        for t in in_progress:
            lines.append(f"**[{t['key']}] {t['title']}** ({t['subtask_progress']})")
            if t.get("completion_details"):
                lines.append("- 완료된 하위작업:")
                for detail in t["completion_details"]:
                    lines.append(f"  - ✅ {detail}")
            if t.get("in_progress_details"):
                lines.append("- 진행 중:")
                for detail in t["in_progress_details"]:
                    lines.append(f"  - 🔄 {detail}")
            if t.get("related_commits"):
                lines.append("- 관련 커밋:")
                for rc in t["related_commits"][:3]:
                    lines.append(f"  - {rc}")
            lines.append("")


def render_report_markdown(report_type: str, sections: dict[str, Any], payload: dict[str, Any], mode: str) -> str:
    lines = [str(sections.get("title") or report_type.title()), "", "## 기준 정보", ""]
    lines.extend(
        [
            f"- 저장소: `{payload['repository']}`",
            f"- 분석 프로필: `{payload.get('domain_profile_name', '')}`",
            f"- 브랜치: `{payload['branch']}`",
            f"- 원격: {payload['remote_url']}",
            f"- 집계 구간: `{payload['window_start']}` ~ `{payload['window_end']}`",
            f"- 작업 유형: `{work_type_label(payload['work_type'])}`",
            f"- 커밋 수: `{payload['commit_count']}`",
            f"- 변경 파일 수: `{payload['changed_file_count']}`",
            f"- 미커밋 변경 수: `{payload['uncommitted_count']}`",
            f"- 생성 방식: `{mode}`",
        ]
    )
    if mode == "rules" and sections.get("_ai_skip_reason"):
        lines.append(f"- AI 생략 사유: `{sections.get('_ai_skip_reason')}` (정책: {sections.get('_ai_policy', '')})")
    if mode == "fallback" and sections.get("_gemini_sections_error"):
        lines.append(f"- Gemini 문서 생성 실패: `{sections.get('_gemini_sections_error')}`")
    if sections.get("_ai_team_mode") == "fallback" and sections.get("_gemini_team_error"):
        lines.append(f"- Gemini 역할 분석 실패: `{sections.get('_gemini_team_error')}`")
    github_meta = payload.get("github") or {}
    if github_meta.get("enabled"):
        lines.append(f"- GitHub API 저장소: `{github_meta.get('repo', '')}`")
        lines.append(f"- GitHub API 커밋 수: `{github_meta.get('commit_count', 0)}`")
    lines.append("")
    auto_commit_items = build_auto_commit_status_items(payload.get("auto_commit_status") or {})
    if auto_commit_items:
        lines.extend(["## 자동 커밋/푸시 상태", ""])
        lines.extend(f"- {item}" for item in auto_commit_items)
        lines.append("")
    primary_facets = payload.get("primary_change_facets") or []
    supporting_facets = payload.get("supporting_change_facets") or []
    facets = payload.get("change_facets") or []
    if primary_facets or supporting_facets or facets:
        lines.extend(["## 변경 성격", ""])
        if primary_facets:
            lines.extend(["### 주요 변경 성격", ""])
            for item in primary_facets:
                lines.append(f"- `{item.get('name', '')}`: {item.get('reason', '')}")
            lines.append("")
        if supporting_facets:
            lines.extend(["### 보조 변경 성격", ""])
            for item in supporting_facets:
                lines.append(f"- `{item.get('name', '')}`: {item.get('reason', '')}")
            lines.append("")
        elif not primary_facets:
            for item in facets:
                lines.append(f"- `{item.get('name', '')}`: {item.get('reason', '')}")
            lines.append("")
    source_insights = list(payload.get("source_insights") or [])
    if source_insights:
        lines.extend(["## 소스 기반 핵심 변경", ""])
        lines.extend(f"- {item}" for item in source_insights)
        lines.append("")
    ai_team = sections.get("_ai_team") or {}
    ai_team_mode = str(sections.get("_ai_team_mode") or "fallback")
    if ai_team:
        lines.extend(["## Gemini 역할 분석", "", f"- 분석 방식: `{ai_team_mode}`", ""])
        role_map = [
            ("구조 분석", list(ai_team.get("structure") or [])),
            ("품질 분석", list(ai_team.get("quality") or [])),
            ("기능 영향", list(ai_team.get("feature") or [])),
            ("Jira 전략", list(ai_team.get("jira_strategy") or [])),
        ]
        for title, items in role_map:
            lines.append(f"### {title}")
            lines.append("")
            lines.extend(f"- {item}" for item in items) if items else lines.append("- 없음")
            lines.append("")

    def add_section(title: str, items: list[str]) -> None:
        lines.append(f"## {title}")
        lines.append("")
        if items:
            lines.extend(f"- {item}" for item in items)
        else:
            lines.append("- 없음")
        lines.append("")

    if report_type == "daily":
        add_section("핵심 요약", list(sections.get("summary") or []))
        add_section("완료/변경 내용", list(sections.get("completed") or []))
        add_section("오늘 집중할 항목", list(sections.get("focus") or []))
        add_section("리스크", list(sections.get("risks") or []))
        add_section("다음 액션", list(sections.get("next_actions") or []))
    elif report_type == "plan":
        add_section("계획 요약", list(sections.get("summary") or []))
        add_section("우선 작업", list(sections.get("priority_actions") or []))
        add_section("중기 작업", list(sections.get("mid_term_actions") or []))
        add_section("리스크", list(sections.get("risks") or []))
        add_section("메모", list(sections.get("notes") or []))
    elif report_type == "weekly":
        add_section("주간 요약", list(sections.get("summary") or []))
        add_section("주요 하이라이트", list(sections.get("highlights") or []))
        add_section("변경 영역", list(sections.get("areas") or []))
        _render_sprint_summary(lines, sections, "이번 주")
        add_section("리스크", list(sections.get("risks") or []))
        add_section("다음 주 초점", list(sections.get("next_week") or []))
    else:
        add_section("월간 요약", list(sections.get("summary") or []))
        add_section("주요 하이라이트", list(sections.get("highlights") or []))
        add_section("변경 영역", list(sections.get("areas") or []))
        _render_sprint_summary(lines, sections, "이번 달")
        add_section("리스크", list(sections.get("risks") or []))
        add_section("다음 달 초점", list(sections.get("next_month") or []))

    evidence = [f"- `{entry['hash']}` {entry['subject']} ({entry['author']}, {entry['time']})" for entry in payload["recent_commits"][:10]] or ["- 커밋 없음"]
    lines.extend(["## 근거 데이터", "", *evidence, ""])

    github_links = [f"- `{entry.get('sha', '')}` {entry.get('html_url', '')}" for entry in github_meta.get("commits", [])[:10] if entry.get("html_url")]
    if github_links:
        lines.extend(["## GitHub 링크", "", *github_links, ""])

    diff_summary = payload.get("diff_summary") or {}
    top_files = diff_summary.get("top_files") or []
    if diff_summary:
        lines.extend(
            [
                "## 변경 통계",
                "",
                f"- 추가 라인: `{diff_summary.get('total_added', 0)}`",
                f"- 삭제 라인: `{diff_summary.get('total_deleted', 0)}`",
                "",
            ]
        )
        if top_files:
            lines.append("## 파일별 영향")
            lines.append("")
            for item in top_files[:8]:
                lines.append(
                    f"- `{item.get('path', '')}`: +{item.get('added', 0)} / -{item.get('deleted', 0)}"
                )
            lines.append("")

    changed_docs = payload.get("changed_docs") or []
    if changed_docs:
        lines.extend(["## 문서 변경 흔적", ""])
        for path in changed_docs[:10]:
            lines.append(f"- `{path}`")
        lines.append("")

    areas = payload.get("top_areas") or []
    if areas:
        lines.extend(["## 설계 변화 다이어그램", "", "```mermaid", "flowchart LR"])
        first = areas[0]["area"]
        lines.append('    A["Repository"] --> B["Primary Change Area"]')
        lines.append(f'    B --> C["{first}"]')
        for index, item in enumerate(areas[1:4], start=1):
            lines.append(f'    C --> N{index}["{item["area"]}"]')
        lines.append('    C --> Z["Reports / Jira / Docs"]')
        lines.extend(["```", ""])

        lines.extend(["## 변경 영향 다이어그램", "", "```mermaid", "flowchart TD"])
        lines.append('    A["Changed Source Files"] --> B["Structure / Service Layer"]')
        lines.append('    A --> C["Validation / Tests"]')
        lines.append('    B --> D["User Flow / API / Document Output"]')
        lines.append('    C --> E["Quality Confidence"]')
        lines.append('    D --> F["Daily / Weekly / Monthly Report"]')
        lines.append('    E --> F["Daily / Weekly / Monthly Report"]')
        lines.extend(["```", ""])
    return "\n".join(lines)


def render_jira_markdown(doc_type: str, sections: dict[str, Any], payload: dict[str, Any], mode: str) -> str:
    lines = [f"# {sections.get('title', doc_type)}", "", "## Meta", ""]
    lines.extend(
        [
            f"- Work Type: `{work_type_label(payload['work_type'])}`",
            f"- Domain Profile: `{payload.get('domain_profile_name', '')}`",
            f"- Repo: `{payload['repository']}`",
            f"- Branch: `{payload['branch']}`",
            f"- Window: `{payload['window_start']}` ~ `{payload['window_end']}`",
            f"- Generation: `{mode}`",
        ]
    )
    if mode == "fallback" and sections.get("_gemini_sections_error"):
        lines.append(f"- Gemini doc failure: `{sections.get('_gemini_sections_error')}`")
    if sections.get("_ai_team_mode") == "fallback" and sections.get("_gemini_team_error"):
        lines.append(f"- Gemini team failure: `{sections.get('_gemini_team_error')}`")
    lines.extend(["", "## Summary", "", str(sections.get("summary") or "-"), ""])
    primary_facets = payload.get("primary_change_facets") or []
    supporting_facets = payload.get("supporting_change_facets") or []
    facets = payload.get("change_facets") or []
    if primary_facets or supporting_facets or facets:
        lines.extend(["## Change Facets", ""])
        if primary_facets:
            lines.extend(["### Primary Change Facets", ""])
            for item in primary_facets:
                lines.append(f"- {item.get('name', '')}: {item.get('reason', '')}")
            lines.append("")
        if supporting_facets:
            lines.extend(["### Supporting Change Facets", ""])
            for item in supporting_facets:
                lines.append(f"- {item.get('name', '')}: {item.get('reason', '')}")
            lines.append("")
        elif not primary_facets:
            for item in facets:
                lines.append(f"- {item.get('name', '')}: {item.get('reason', '')}")
            lines.append("")
    ai_team = sections.get("_ai_team") or {}
    ai_team_mode = str(sections.get("_ai_team_mode") or "fallback")
    if ai_team:
        lines.extend(["## Gemini Team Analysis", "", f"- Mode: `{ai_team_mode}`", ""])
        for title, key in [("Structure", "structure"), ("Quality", "quality"), ("Feature Impact", "feature"), ("Jira Strategy", "jira_strategy")]:
            lines.append(f"### {title}")
            lines.append("")
            items = list(ai_team.get(key) or [])
            lines.extend(f"- {item}" for item in items) if items else lines.append("- None")
            lines.append("")

    def add(title: str, items: list[str]) -> None:
        lines.append(f"## {title}")
        lines.append("")
        if items:
            lines.extend(f"- {item}" for item in items)
        else:
            lines.append("- None")
        lines.append("")

    status_summary = sections.get("status_summary") or {}
    add("상위 작업", [f"이름: {sections.get('task_name', '-')}", f"목표: {sections.get('task_goal', '-')}", *list(sections.get('scope') or [])])
    add(
        "스프린트 현황",
        [
            f"완료: {status_summary.get('completed_count', len(list(sections.get('completed') or [])))}",
            f"진행 중: {status_summary.get('in_progress_count', len(list(sections.get('in_progress') or [])))}",
            f"잔여: {status_summary.get('remaining_count', len(list(sections.get('remaining') or [])))}",
        ],
    )
    # Task board: 작업별 계획 + 완료 내역
    task_board = list(sections.get("task_board") or [])
    if task_board:
        lines.extend(["## 작업별 상세 현황", ""])
        for tb in task_board:
            status_icon = {"완료": "✅", "진행 중": "🔄", "예정": "⏳"}.get(tb["status"], "⏳")
            progress = tb.get("subtask_progress", "")
            progress_str = f" ({progress})" if progress else ""
            lines.append(f"### {status_icon} [{tb['key']}] {tb['title']}{progress_str}")
            lines.append(f"- 기간: `{tb['period']}`")
            lines.append(f"- 상태: **{tb['status']}**")
            if tb.get("subtasks"):
                lines.append("- 하위작업:")
                sub_icons = {"done": "✅", "in_progress": "🔄", "pending": "⏳"}
                for st in tb["subtasks"]:
                    if isinstance(st, dict):
                        si = sub_icons.get(st.get("status", "pending"), "⏳")
                        lines.append(f"  - {si} {st['title']}: {st.get('description', '')}")
                    else:
                        lines.append(f"  {st}")
            if tb.get("related_commits"):
                lines.append("- 관련 커밋:")
                for rc in tb["related_commits"][:3]:
                    lines.append(f"  - {rc}")
            lines.append("")

    add("완료된 작업", list(sections.get("completed") or []))
    add("진행 중인 작업", list(sections.get("in_progress") or []))
    add("남은 작업", list(sections.get("remaining") or []))
    add("완료 조건", list(sections.get("validation") or []))
    add("리스크 및 확인 필요 사항", list(sections.get("risks") or []))
    add("참고 링크", list(sections.get("links") or []))

    diff_summary = payload.get("diff_summary") or {}
    if diff_summary:
        lines.extend(
            [
                "## Change Metrics",
                "",
                f"- Added lines: `{diff_summary.get('total_added', 0)}`",
                f"- Deleted lines: `{diff_summary.get('total_deleted', 0)}`",
                "",
            ]
        )

    areas = payload.get("top_areas") or []
    if areas:
        lines.extend(["## Architecture Delta", "", "```mermaid", "flowchart LR"])
        lines.append('    A["Repository"] --> B["Primary Change Area"]')
        lines.append(f'    B --> C["{areas[0]["area"]}"]')
        if len(areas) > 1:
            lines.append(f'    C --> D["{areas[1]["area"]}"]')
        lines.append('    C --> E["Jira Status / Remaining Work"]')
        lines.extend(["```", ""])

        lines.extend(["## Change Impact", "", "```mermaid", "flowchart TD"])
        lines.append('    A["Changed Source Files"] --> B["Design / Structure Review"]')
        lines.append('    A --> C["Validation / Risk Review"]')
        lines.append('    B --> D["Jira Status"]')
        lines.append('    C --> D["Jira Status"]')
        lines.extend(["```", ""])
    return "\n".join(lines)


def generate_document(report_type: str, payload: dict[str, Any]) -> tuple[str, str, dict[str, Any]]:
    use_sections_llm, use_team_llm, skip_reason = llm_policy(report_type, payload)
    sections_error = ""
    if use_sections_llm:
        try:
            sections = ask_gemini_for_sections(report_type, payload)
            mode = "gemini"
        except Exception as exc:
            sections = build_fallback_jira_doc(report_type, payload) if report_type.startswith("jira") else build_fallback_sections(report_type, payload)
            mode = "fallback"
            sections_error = f"{type(exc).__name__}: {exc}"
    else:
        sections = build_fallback_jira_doc(report_type, payload) if report_type.startswith("jira") else build_fallback_sections(report_type, payload)
        mode = "rules"

    # For jira reports: never trust the LLM for sprint-derived fact fields.
    # Why: Gemini was hallucinating Jira keys (e.g. APPL-101/102/103) for the
    # task_board / scope sections even when sprint_tasks carried the real
    # APPL-XXX keys from the live board. Overwrite those fields with the
    # deterministic fallback built directly from sprint_tasks.
    if report_type.startswith("jira") and mode == "gemini":
        # Never trust the LLM for sprint-derived fact fields. Two cases:
        # 1) sprint_tasks present → overwrite with deterministic fallback values
        #    derived directly from sprint_tasks (real APPL-XXX keys).
        # 2) sprint_tasks empty → wipe to deterministic placeholders so Gemini
        #    cannot inject hallucinated keys like APPL-001.  An empty board does
        #    not necessarily mean "Jira is unconfigured": commit-only projects
        #    deliberately set suggest_existing=false while keeping auto_plan=true.
        if payload.get("sprint_tasks"):
            truth = build_fallback_jira_doc(report_type, payload)
            # 'links' is fact-overridden too: the schema invites GitHub commit URLs, so
            # Gemini can fabricate plausible https://github.com/… links when github
            # metadata is empty. truth['links'] is the real payload.github-derived list.
            for fact_field in ("task_board", "scope", "completed", "in_progress",
                               "remaining", "status_summary", "links"):
                if fact_field in truth:
                    sections[fact_field] = truth[fact_field]
        else:
            sections["task_board"] = []
            if payload.get("jira_planning_enabled"):
                sections["scope"] = [
                    "기존 Jira 스프린트 조회 비활성 — 커밋 기반 신규 Task 자동 계획 활성"
                ]
                sections["completed"] = [
                    "기존 스프린트 이슈를 자동 추정하지 않고 커밋 근거로 새 작업을 계획합니다."
                ]
            elif payload.get("jira_enabled"):
                sections["scope"] = [
                    "Jira 연동됨 — 현재 스프린트 또는 설정된 Epic 범위에 표시할 작업 없음"
                ]
                sections["completed"] = ["현재 범위의 Jira 작업이 없습니다."]
            else:
                sections["scope"] = [
                    "Jira 스프린트 미연동 — startup_projects.json 의 jira 설정 필요"
                ]
                sections["completed"] = ["Jira 스프린트 미연동 상태입니다."]
            sections["in_progress"] = []
            sections["remaining"] = []
            sections["links"] = []
            sections["status_summary"] = {"completed_count": 0, "in_progress_count": 0, "remaining_count": 0}

    ai_team_error = ""
    team_key = _team_cache_key(payload)
    if use_team_llm and team_key in _TEAM_ANALYSIS_CACHE:
        ai_team = _TEAM_ANALYSIS_CACHE[team_key]
        ai_team_mode = "gemini"
    elif use_team_llm:
        try:
            ai_team = ask_gemini_for_team_analysis(payload)
            ai_team_mode = "gemini"
            _TEAM_ANALYSIS_CACHE[team_key] = ai_team
        except Exception as exc:
            ai_team = build_fallback_ai_team_analysis(payload)
            ai_team_mode = "fallback"
            ai_team_error = f"{type(exc).__name__}: {exc}"
    else:
        ai_team = build_fallback_ai_team_analysis(payload)
        ai_team_mode = "rules"

    sections["_ai_policy"] = get_ai_mode()
    sections["_ai_skip_reason"] = skip_reason
    sections["_ai_team"] = ai_team
    sections["_ai_team_mode"] = ai_team_mode
    sections["_gemini_sections_error"] = sections_error
    sections["_gemini_team_error"] = ai_team_error

    if report_type.startswith("jira"):
        return render_jira_markdown(report_type, sections, payload, mode), mode, sections
    title = str(sections.get("title") or "")
    if title and not title.startswith("# "):
        sections["title"] = f"# {title}"
    return render_report_markdown(report_type, sections, payload, mode), mode, sections


def render_detail_html(report_type: str, sections: dict[str, Any], payload: dict[str, Any], mode: str, markdown_path: Path) -> str:
    diff = payload.get("diff_summary") or {}
    commits = payload.get("recent_commits") or []
    areas = payload.get("top_areas") or []
    facets = payload.get("change_facets") or []
    primary_facets = payload.get("primary_change_facets") or []
    supporting_facets = payload.get("supporting_change_facets") or []
    changed_docs = payload.get("changed_docs") or []
    ai_team = sections.get("_ai_team") or {}
    ai_team_mode = str(sections.get("_ai_team_mode") or "fallback")
    title = str(sections.get("title") or report_type.title()).lstrip("# ").strip()
    repo_root = Path(str(payload.get("repo_root") or ".")).resolve()

    def list_block(title_text: str, items: list[str]) -> str:
        checkbox_mode = title_text in {"남은 작업", "Remaining"}
        item_class = ' class="checklist-item"' if checkbox_mode else ""
        body_items = []
        for item in items:
            item_text = str(item)
            if checkbox_mode:
                item_id = sha1(f"{markdown_path}:{title_text}:{item_text}".encode("utf-8")).hexdigest()[:16]
                body_items.append(
                    f'<li{item_class}><label class="check-label"><input class="check-input" type="checkbox" data-checklist-id="{item_id}"><span class="check-box" aria-hidden="true"></span><span class="check-text">{escape(item_text)}</span></label></li>'
                )
            else:
                body_items.append(f"<li>{escape(item_text)}</li>")
        body = "".join(body_items) or "<li>No items</li>"
        return f"""
<section class="detail-panel">
  <h3>{escape(title_text)}</h3>
  <ul>{body}</ul>
</section>
"""

    def file_link(path_str: str) -> str:
        raw = str(path_str or "").strip()
        if not raw:
            return ""
        candidate = Path(raw)
        if not candidate.is_absolute():
            candidate = (repo_root / candidate).resolve()
        if not candidate.exists():
            return ""
        return f'<a href="{escape(candidate.as_uri())}"><code>{escape(str(candidate))}</code></a>'

    def area_checkpoints(area_name: str) -> list[str]:
        area = area_name.lower()
        if area.startswith("backend"):
            return ["API 응답 구조 확인", "예외 처리와 상태 코드 확인", "주요 라우터 회귀 점검"]
        if area.startswith("frontend") or area.startswith("stremlit"):
            return ["주요 화면 렌더링 확인", "사용자 흐름 점검", "스타일 깨짐 여부 확인"]
        if area.startswith("tests"):
            return ["실패 테스트 여부 확인", "신규 검증 범위 확인", "회귀 테스트 누락 점검"]
        if area.startswith("docs") or area.startswith("project_docs"):
            return ["문서와 구현 일치 여부 확인", "링크와 예시 최신화", "Jira/보고 문구 반영 확인"]
        if area.startswith("installer") or area.startswith("deploy") or area.startswith(".github"):
            return ["배포 산출물 제외 여부 확인", "파이프라인 설정 검토", "릴리스 절차 영향도 확인"]
        return ["핵심 변경 파일 리뷰", "입출력 영향 범위 확인", "후속 검증 필요 여부 점검"]

    def area_risks(area_name: str) -> list[str]:
        area = area_name.lower()
        if area.startswith("backend"):
            return ["API 계약 변경 누락 가능성", "숨은 예외 경로 미검증 가능성"]
        if area.startswith("frontend") or area.startswith("stremlit"):
            return ["UI 회귀 가능성", "브라우저/해상도별 편차 가능성"]
        if area.startswith("tests"):
            return ["실구현 대비 테스트 갭 가능성", "테스트 데이터 의존성 가능성"]
        if area.startswith("docs") or area.startswith("project_docs"):
            return ["설명과 실제 동작 불일치 가능성", "문서 반영 누락 가능성"]
        if area.startswith("installer") or area.startswith("deploy") or area.startswith(".github"):
            return ["배포 경로 오염 가능성", "불필요 산출물 커밋 가능성"]
        return ["영향 범위 과소평가 가능성", "후속 작업 누락 가능성"]

    def area_owner(area_name: str) -> str:
        area = area_name.lower()
        if area.startswith("backend"):
            return "Backend"
        if area.startswith("frontend") or area.startswith("stremlit"):
            return "Frontend"
        if area.startswith("tests"):
            return "QA"
        if area.startswith("docs") or area.startswith("project_docs"):
            return "Docs"
        if area.startswith("installer") or area.startswith("deploy") or area.startswith(".github"):
            return "DevOps"
        return "Owner"

    def score_priority(file_count: int, added: int, deleted: int) -> tuple[str, str, str]:
        volume = file_count + added + deleted
        if volume >= 2500:
            return "High", "High", "Review Now"
        if volume >= 700:
            return "Medium", "Medium", "Review Soon"
        return "Low", "Low", "Monitor"

    def build_area_inspection() -> str:
        area_map: dict[str, dict[str, Any]] = {}
        changed_files = [str(path) for path in payload.get("changed_files") or []]
        diff_top = [dict(item) for item in (diff.get("top_files") or [])]
        for path in changed_files:
            area = path.replace("\\", "/").split("/", 1)[0]
            bucket = area_map.setdefault(area, {"file_count": 0, "added": 0, "deleted": 0, "files": []})
            bucket["file_count"] += 1
        for item in diff_top:
            path = str(item.get("path", ""))
            area = path.replace("\\", "/").split("/", 1)[0]
            bucket = area_map.setdefault(area, {"file_count": 0, "added": 0, "deleted": 0, "files": []})
            bucket["added"] += int(item.get("added", 0))
            bucket["deleted"] += int(item.get("deleted", 0))
            bucket["files"].append(path)
        ranked = sorted(
            area_map.items(),
            key=lambda pair: (int(pair[1].get("file_count", 0)) + int(pair[1].get("added", 0)) + int(pair[1].get("deleted", 0))),
            reverse=True,
        )[:4]
        if not ranked:
            return ""
        cards = []
        for area_name, stats in ranked:
            file_count = int(stats.get("file_count", 0))
            added = int(stats.get("added", 0))
            deleted = int(stats.get("deleted", 0))
            priority, impact, status = score_priority(file_count, added, deleted)
            owner = area_owner(area_name)
            risk_level = "High" if priority == "High" else ("Medium" if priority == "Medium" else "Low")
            files = list(dict.fromkeys(stats.get("files") or []))[:3]
            files_html = "".join(f"<li><code>{escape(path)}</code></li>" for path in files) or "<li>No key files</li>"
            checks_html = "".join(f"<li>{escape(item)}</li>" for item in area_checkpoints(area_name))
            risks_html = "".join(f"<li>{escape(item)}</li>" for item in area_risks(area_name))
            cards.append(
                f"""
<section class="area-card">
  <div class="area-head">
    <h3>{escape(area_name)}</h3>
    <span>{file_count} files · +{added} / -{deleted}</span>
  </div>
  <div class="area-badges">
    <span class="mini-badge priority-{priority.lower()}">Priority {priority}</span>
    <span class="mini-badge impact-{impact.lower()}">Impact {impact}</span>
    <span class="mini-badge risk-{risk_level.lower()}">Risk {risk_level}</span>
    <span class="mini-badge owner">{owner}</span>
    <span class="mini-badge status">{status}</span>
  </div>
  <div class="area-grid">
    <div>
      <h4>Key Files</h4>
      <ul>{files_html}</ul>
    </div>
    <div>
      <h4>Inspection Points</h4>
      <ul>{checks_html}</ul>
    </div>
    <div>
      <h4>Risk Points</h4>
      <ul>{risks_html}</ul>
    </div>
  </div>
</section>
"""
            )
        return f"""
<section class="detail-panel area-section">
  <h3>Area Inspection</h3>
  <div class="area-stack">
    {"".join(cards)}
  </div>
</section>
"""

    def build_image_slots() -> str:
        top_files = [str(item.get("path", "")) for item in (diff.get("top_files") or [])[:3]]
        changed_docs_local = [str(path) for path in (payload.get("changed_docs") or [])[:3]]
        related_outputs = [
            ("상세 Markdown", markdown_path),
            ("상세 HTML", markdown_path.with_suffix(".html")),
            ("스타트업 대시보드", markdown_path.parents[1] / "dashboard" / markdown_path.name.replace("-jira-status.md", "-startup-dashboard.html")),
        ]

        def render_link_group(items: list[tuple[str, Path | str]]) -> str:
            rows = []
            for label, value in items:
                target = value if isinstance(value, Path) else Path(str(value))
                link_html = file_link(str(target))
                if link_html:
                    rows.append(f"<li>{escape(label)}: {link_html}</li>")
            return "".join(rows) or "<li>자동 링크 가능한 파일 없음</li>"

        evidence_specs = [
            {
                "title": "증빙 1. 변경 전후 화면",
                "purpose": "UI, 대시보드, 리포트 레이아웃 변경이 있으면 Before / After 비교 캡처를 붙입니다.",
                "targets": ["시작 대시보드", "리포트 HTML", "주요 화면 변경점"],
                "sources": changed_docs_local[:1] or top_files[:1] or ["관련 화면 또는 HTML 출력물"],
                "links": related_outputs[:2],
            },
            {
                "title": "증빙 2. 실행 결과 확인",
                "purpose": "스크립트 실행 성공, 자동화 성공, 핵심 산출물 생성 여부를 캡처합니다.",
                "targets": ["실행 로그", "생성된 Markdown/HTML", "자동 커밋 상태"],
                "sources": top_files[:2] or ["reports/dashboard", "reports/jira", "reports/automation_status"],
                "links": related_outputs,
            },
            {
                "title": "증빙 3. 구조 또는 흐름 증빙",
                "purpose": "아키텍처 변화나 작업 흐름이 핵심이면 흐름도, Mermaid, 파일 트리 캡처를 붙입니다.",
                "targets": ["Architecture Delta", "Change Impact Map", "Area Inspection"],
                "sources": top_files[1:3] or ["핵심 영향 파일", "주요 변경 영역"],
                "links": [(f"근거 파일 {idx + 1}", item) for idx, item in enumerate(top_files[:2])],
            },
        ]
        slots = []
        for spec in evidence_specs:
            target_html = "".join(f"<li>{escape(item)}</li>" for item in spec["targets"])
            source_html = "".join(f"<li><code>{escape(item)}</code></li>" for item in spec["sources"])
            link_html = render_link_group(list(spec.get("links") or []))
            slots.append(
                f"""
    <div class="image-slot">
      <span>{escape(spec['title'])}</span>
      <small>{escape(spec['purpose'])}</small>
      <div class="evidence-meta">
        <strong>추천 캡처 대상</strong>
        <ul>{target_html}</ul>
      </div>
      <div class="evidence-meta">
        <strong>근거 파일/영역</strong>
        <ul>{source_html}</ul>
      </div>
      <div class="evidence-meta">
        <strong>바로 열기 링크</strong>
        <ul>{link_html}</ul>
      </div>
      <div class="evidence-placeholder">여기에 스크린샷, 차트, 비교 이미지를 배치</div>
    </div>
"""
            )
        return """
<section class="detail-panel image-panel">
  <h3>시각 증빙 패널</h3>
  <p class="mini-meta">결과 보고서에 바로 붙일 수 있는 증빙 위치입니다. 아래 추천 대상을 기준으로 화면, 로그, 구조 변경 캡처를 채웁니다.</p>
  <div class="image-slots">
""" + "".join(slots) + """
  </div>
</section>
"""

    def build_jira_plan_extras() -> str:
        remaining = list(sections.get("remaining") or [])
        in_progress = list(sections.get("in_progress") or [])
        completed = list(sections.get("completed") or [])
        validations = list(sections.get("validation") or [])
        rows = []
        timeline = []
        owners = ["Backend", "Frontend", "QA", "Docs", "DevOps", "Owner"]
        work_items = [(item, "진행 중") for item in in_progress[:3]] + [(item, "잔여") for item in remaining[:3]] + [(item, "완료") for item in completed[:2]]
        for idx, (item, phase) in enumerate(work_items[:6]):
            priority = "High" if phase == "잔여" and idx == 0 else ("Medium" if phase in {"잔여", "진행 중"} else "Low")
            owner = owners[idx % len(owners)]
            dod = validations[idx % len(validations)] if validations else "Validation needed"
            timeline.append(
                f"""
<div class="timeline-step">
  <div class="timeline-marker">{idx + 1}</div>
  <div class="timeline-copy">
    <strong>{escape(str(item))}</strong>
    <span>{escape(phase)} · {priority} priority · {escape(str(dod))}</span>
  </div>
</div>
"""
            )
            rows.append(
                f"""
<tr>
  <td>{idx + 1}</td>
  <td>{escape(str(item))}</td>
  <td>{escape(phase)}</td>
  <td>{priority}</td>
  <td>{owner}</td>
  <td>{escape(str(dod))}</td>
</tr>
"""
            )
        if not rows:
            return ""
        return f"""
<section class="detail-panel">
  <h3>실행 흐름 타임라인</h3>
  <div class="timeline">{"".join(timeline)}</div>
</section>
<section class="detail-panel">
  <h3>작업 할당 및 상태 표</h3>
  <div class="table-wrap">
    <table>
      <thead>
        <tr><th>#</th><th>Work Item</th><th>Status</th><th>Priority</th><th>Owner</th><th>Definition of Done</th></tr>
      </thead>
      <tbody>
        {"".join(rows)}
      </tbody>
    </table>
  </div>
</section>
"""

    section_blocks: list[str] = []
    if ai_team:
        section_blocks.extend(
            [
                list_block(f"Gemini 구조 분석 ({ai_team_mode})", list(ai_team.get("structure") or [])),
                list_block(f"Gemini 품질 분석 ({ai_team_mode})", list(ai_team.get("quality") or [])),
                list_block(f"Gemini 기능 영향 ({ai_team_mode})", list(ai_team.get("feature") or [])),
                list_block(f"Gemini Jira 전략 ({ai_team_mode})", list(ai_team.get("jira_strategy") or [])),
            ]
        )
    if report_type == "daily":
        section_blocks.extend(
            [
                list_block("요약", list(sections.get("summary") or [])),
                list_block("완료 및 변경", list(sections.get("completed") or [])),
                list_block("오늘 집중", list(sections.get("focus") or [])),
                list_block("리스크", list(sections.get("risks") or [])),
                list_block("다음 액션", list(sections.get("next_actions") or [])),
            ]
        )
    elif report_type == "plan":
        section_blocks.extend(
            [
                list_block("계획 요약", list(sections.get("summary") or [])),
                list_block("우선 작업", list(sections.get("priority_actions") or [])),
                list_block("중기 작업", list(sections.get("mid_term_actions") or [])),
                list_block("리스크", list(sections.get("risks") or [])),
                list_block("메모", list(sections.get("notes") or [])),
            ]
        )
    elif report_type == "weekly":
        section_blocks.extend(
            [
                list_block("주간 요약", list(sections.get("summary") or [])),
                list_block("하이라이트", list(sections.get("highlights") or [])),
                list_block("변경 영역", list(sections.get("areas") or [])),
                list_block("리스크", list(sections.get("risks") or [])),
                list_block("다음 주", list(sections.get("next_week") or [])),
            ]
        )
    elif report_type == "monthly":
        section_blocks.extend(
            [
                list_block("월간 요약", list(sections.get("summary") or [])),
                list_block("하이라이트", list(sections.get("highlights") or [])),
                list_block("변경 영역", list(sections.get("areas") or [])),
                list_block("리스크", list(sections.get("risks") or [])),
                list_block("다음 달", list(sections.get("next_month") or [])),
            ]
        )
    elif report_type == "jira":
        section_blocks.extend(
            [
                list_block("상위 작업", [f"이름: {sections.get('task_name', '-')}", f"목표: {sections.get('task_goal', '-')}", *list(sections.get("scope") or [])]),
                list_block(
                    "스프린트 현황",
                    [
                        f"완료: {(sections.get('status_summary') or {}).get('completed_count', len(list(sections.get('completed') or [])))}",
                        f"진행 중: {(sections.get('status_summary') or {}).get('in_progress_count', len(list(sections.get('in_progress') or [])))}",
                        f"잔여: {(sections.get('status_summary') or {}).get('remaining_count', len(list(sections.get('remaining') or [])))}",
                    ],
                ),
                list_block("완료된 작업", list(sections.get("completed") or [])),
                list_block("진행 중인 작업", list(sections.get("in_progress") or [])),
                list_block("남은 작업", list(sections.get("remaining") or [])),
                list_block("완료 조건", list(sections.get("validation") or [])),
                list_block("리스크 및 확인 필요 사항", list(sections.get("risks") or [])),
            ]
        )

    source_insights = list(payload.get("source_insights") or [])
    if source_insights:
        section_blocks.insert(0, list_block("소스 기반 핵심 변경", source_insights))
    auto_commit_items = build_auto_commit_status_items(payload.get("auto_commit_status") or {})
    if auto_commit_items:
        section_blocks.insert(1 if source_insights else 0, list_block("자동 커밋/푸시 상태", auto_commit_items))

    primary_facet_html = "".join(
        f'<span class="facet facet-primary"><strong>{escape(str(item.get("name", "")))}</strong><em>{escape(str(item.get("reason", "")))}</em></span>'
        for item in primary_facets
    )
    supporting_facet_html = "".join(
        f'<span class="facet facet-support"><strong>{escape(str(item.get("name", "")))}</strong><em>{escape(str(item.get("reason", "")))}</em></span>'
        for item in supporting_facets
    )
    if not primary_facet_html and not supporting_facet_html:
        supporting_facet_html = "".join(
            f'<span class="facet facet-support"><strong>{escape(str(item.get("name", "")))}</strong><em>{escape(str(item.get("reason", "")))}</em></span>'
            for item in facets
        ) or '<span class="facet facet-support"><strong>유지보수</strong><em>추가 분류 근거가 부족해 기본 태그를 사용했습니다.</em></span>'
    commit_html = "".join(
        f"<li><code>{escape(str(item.get('hash', '')))}</code> {escape(str(item.get('subject', '')))} <span>{escape(str(item.get('author', '')))}</span></li>"
        for item in commits[:10]
    ) or "<li>No commits</li>"
    docs_html = "".join(f"<li><code>{escape(str(path))}</code></li>" for path in changed_docs[:10]) or "<li>No changed docs</li>"
    top_file_html = "".join(
        f"<li><code>{escape(str(item.get('path', '')))}</code><span>+{int(item.get('added', 0))} / -{int(item.get('deleted', 0))}</span></li>"
        for item in (diff.get("top_files") or [])[:8]
    ) or "<li>No impacted files</li>"
    extra_html = build_image_slots()
    extra_html += build_area_inspection()
    if report_type == "jira":
        extra_html += build_jira_plan_extras()

    return f"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(title)}</title>
  <style>
{DESIGN_CSS}
    /* --- Detail-report overrides --- */
    .grid {{ grid-template-columns:1.2fr .8fr; }}
    .detail-panel li.checklist-item {{ list-style:none; margin-left:-20px; }}
    .detail-panel li span {{ color:var(--muted); margin-left:8px; font-size:12px; }}
  </style>
</head>
<body>
  <a href="#main-content" class="skip-link">Skip to content</a>
  <div class="wrap" id="main-content">
    <section class="hero">
      <h1>{escape(title)}</h1>
      <p>{escape(str(sections.get("summary") if isinstance(sections.get("summary"), str) else "Git, GitHub, 변경 통계, Jira 구조, 시각화를 포함한 상세 HTML 리포트입니다."))}</p>
      <div class="meta">
        <div><span>Repository</span><strong>{escape(str(payload.get("repository", "")))}</strong></div>
        <div><span>Profile</span><strong>{escape(str(payload.get("domain_profile_name", "")))}</strong></div>
        <div><span>Work Type</span><strong>{escape(work_type_label(str(payload.get("work_type", ""))))}</strong></div>
        <div><span>Commits</span><strong>{int(payload.get("commit_count", 0))}</strong></div>
        <div><span>Files</span><strong>{int(payload.get("changed_file_count", 0))}</strong></div>
        <div><span>Mode</span><strong>{escape(mode)}</strong></div>
      </div>
    </section>
    <div class="actions">
      <a href="{escape(markdown_path.as_uri())}">Source Markdown</a>
    </div>
    <div class="facet-groups">
      <section class="facet-group">
        <h3>Primary Change Facets</h3>
        <div class="facet-strip">{primary_facet_html or '<span class="facet facet-primary"><strong>핵심 변경</strong><em>주요 변경 성격이 아직 분리되지 않았습니다.</em></span>'}</div>
      </section>
      <section class="facet-group">
        <h3>Supporting Change Facets</h3>
        <div class="facet-strip">{supporting_facet_html or '<span class="facet facet-support"><strong>보조 변경 없음</strong><em>이번 리포트는 핵심 변경 중심으로 정리되었습니다.</em></span>'}</div>
      </section>
    </div>
    <div class="chart-grid">
      <section class="chart-wrap chart-large">
        <h3>Top Change Areas</h3>
        {svg_area_bars(areas[:5])}
      </section>
      <section class="chart-wrap chart-large">
        <h3>Architecture Delta</h3>
        {svg_architecture_delta(areas[:4], diff.get("top_files") or [])}
      </section>
      <section class="chart-wrap chart-large">
        <h3>Code Structure Map</h3>
        {svg_structure_map(diff.get("top_files") or [])}
      </section>
      <section class="chart-wrap chart-large">
        <h3>Change Impact Map</h3>
        {svg_change_impact_map(areas[:4], diff.get("top_files") or [], commits[:4])}
      </section>
    </div>
    <div class="content-stack">
      {"".join(section_blocks)}
    </div>
    <div class="grid">
      <section class="detail-panel">
        <h3>Recent Commits</h3>
        <ul>{commit_html}</ul>
      </section>
      <section class="detail-panel">
        <h3>Change Metrics</h3>
        <ul>
          <li>Added Lines <span>{int(diff.get("total_added", 0))}</span></li>
          <li>Deleted Lines <span>{int(diff.get("total_deleted", 0))}</span></li>
        </ul>
      </section>
    </div>
    <div class="grid">
      <section class="detail-panel">
        <h3>Top Impacted Files</h3>
        <ul>{top_file_html}</ul>
      </section>
      <section class="detail-panel">
        <h3>Documentation Footprint</h3>
        <ul>{docs_html}</ul>
      </section>
    </div>
    {extra_html}
  </div>
  <script>
    (function () {{
      const storagePrefix = "jira-checklist:";
      document.querySelectorAll(".check-input[data-checklist-id]").forEach((input) => {{
        const key = storagePrefix + input.dataset.checklistId;
        try {{
          input.checked = window.localStorage.getItem(key) === "1";
        }} catch (error) {{}}
        input.addEventListener("change", () => {{
          try {{
            window.localStorage.setItem(key, input.checked ? "1" : "0");
          }} catch (error) {{}}
        }});
      }});
    }})();
  </script>
</body>
</html>"""


def svg_area_bars(areas: list[dict[str, Any]]) -> str:
    if not areas:
        return "<p>No area data</p>"
    width = 960
    bar_height = 34
    gap = 18
    max_count = max(int(item.get("count", 0)) for item in areas) or 1
    height = len(areas) * (bar_height + gap) + 36
    parts = [f'<svg viewBox="0 0 {width} {height}" class="chart" role="img" aria-label="Area chart"><title>Area distribution chart</title>']
    y = 12
    for idx, item in enumerate(areas[:6]):
        label = escape(str(item.get("area", "")))
        count = int(item.get("count", 0))
        bar_width = int((count / max_count) * 620)
        color = SVG_PALETTE[idx % len(SVG_PALETTE)]
        parts.append(f'<text x="0" y="{y + 22}" font-size="16" fill="{SVG_TEXT_DARK}">{label}</text>')
        parts.append(f'<rect x="240" y="{y}" rx="10" ry="10" width="{bar_width}" height="{bar_height}" fill="{color}"></rect>')
        parts.append(f'<text x="{250 + bar_width}" y="{y + 22}" font-size="14" fill="{SVG_TEXT_DARKER}">{count}</text>')
        y += bar_height + gap
    parts.append("</svg>")
    return "".join(parts)


def svg_flow(areas: list[dict[str, Any]]) -> str:
    primary = escape(str(areas[0]["area"])) if areas else "Core Area"
    secondary = escape(str(areas[1]["area"])) if len(areas) > 1 else "Support Area"
    p = SVG_PALETTE
    return f"""
<svg viewBox="0 0 1100 240" class="flow" role="img" aria-label="Change flow">
  <title>Change flow diagram</title>
  <defs>
    <marker id="arrow" markerWidth="10" markerHeight="10" refX="9" refY="3" orient="auto">
      <path d="M0,0 L0,6 L9,3 z" fill="{SVG_STROKE}"></path>
    </marker>
  </defs>
  <rect x="20" y="90" width="210" height="60" rx="16" fill="{p[0]}"></rect>
  <text x="125" y="126" text-anchor="middle" fill="{SVG_TEXT_LIGHT}" font-size="18">Git / GitHub Activity</text>
  <rect x="320" y="24" width="220" height="60" rx="16" fill="{p[1]}"></rect>
  <text x="430" y="60" text-anchor="middle" fill="{SVG_TEXT_LIGHT}" font-size="18">{primary}</text>
  <rect x="320" y="146" width="220" height="60" rx="16" fill="{p[2]}"></rect>
  <text x="430" y="182" text-anchor="middle" fill="{SVG_TEXT_DARK}" font-size="18">{secondary}</text>
  <rect x="650" y="90" width="190" height="60" rx="16" fill="{p[3]}"></rect>
  <text x="745" y="126" text-anchor="middle" fill="{SVG_TEXT_DARK}" font-size="18">Analysis / AI</text>
  <rect x="910" y="90" width="170" height="60" rx="16" fill="{p[4]}"></rect>
  <text x="995" y="126" text-anchor="middle" fill="{SVG_TEXT_LIGHT}" font-size="18">Reports</text>
  <line x1="230" y1="120" x2="320" y2="54" stroke="{SVG_STROKE}" stroke-width="4" marker-end="url(#arrow)"></line>
  <line x1="230" y1="120" x2="320" y2="176" stroke="{SVG_STROKE}" stroke-width="4" marker-end="url(#arrow)"></line>
  <line x1="540" y1="54" x2="650" y2="120" stroke="{SVG_STROKE}" stroke-width="4" marker-end="url(#arrow)"></line>
  <line x1="540" y1="176" x2="650" y2="120" stroke="{SVG_STROKE}" stroke-width="4" marker-end="url(#arrow)"></line>
  <line x1="840" y1="120" x2="910" y2="120" stroke="{SVG_STROKE}" stroke-width="4" marker-end="url(#arrow)"></line>
</svg>
"""



def svg_structure_map(top_files: list[dict[str, Any]]) -> str:
    if not top_files:
        return "<p>No structure data</p>"
    roots = []
    for item in top_files[:6]:
        path = str(item.get("path", "")).replace("\\", "/")
        roots.append(path.split("/"))
    width = 1040
    height = 90 + len(roots) * 36
    parts = [f'<svg viewBox="0 0 {width} {height}" class="chart" role="img" aria-label="Structure map"><title>Repository structure map</title>']
    parts.append(f'<rect x="20" y="20" width="180" height="48" rx="14" fill="{SVG_BG_DARK}"></rect>')
    parts.append(f'<text x="110" y="50" text-anchor="middle" fill="{SVG_TEXT_LIGHT}" font-size="18">Repository</text>')
    y = 56
    for idx, parts_list in enumerate(roots, start=1):
        area = escape(parts_list[0] if parts_list else "root")
        leaf = escape("/".join(parts_list[1:]) if len(parts_list) > 1 else area)
        box_y = y + (idx - 1) * 36
        parts.append(f'<line x1="200" y1="44" x2="320" y2="{box_y}" stroke="{SVG_STROKE}" stroke-width="2.5"></line>')
        parts.append(f'<rect x="320" y="{box_y-18}" width="190" height="30" rx="10" fill="{SVG_PALETTE[1]}"></rect>')
        parts.append(f'<text x="415" y="{box_y+2}" text-anchor="middle" fill="{SVG_TEXT_LIGHT}" font-size="14">{area}</text>')
        parts.append(f'<line x1="510" y1="{box_y-3}" x2="600" y2="{box_y-3}" stroke="{SVG_STROKE}" stroke-width="2.5"></line>')
        parts.append(f'<rect x="600" y="{box_y-18}" width="380" height="30" rx="10" fill="{SVG_PALETTE[3]}"></rect>')
        parts.append(f'<text x="790" y="{box_y+2}" text-anchor="middle" fill="{SVG_TEXT_DARK}" font-size="13">{leaf}</text>')
    parts.append('</svg>')
    return ''.join(parts)


def svg_action_roadmap(areas: list[dict[str, Any]], commits: list[dict[str, Any]]) -> str:
    steps = []
    for idx, item in enumerate(areas[:4], start=1):
        steps.append((f'{item.get("area", "area")} 점검', f'{int(item.get("count", 0))} files'))
    if not steps:
        for idx, item in enumerate(commits[:4], start=1):
            steps.append((f'Commit {idx}', str(item.get('subject', ''))))
    width = 1040
    height = 190
    parts = [f'<svg viewBox="0 0 {width} {height}" class="flow" role="img" aria-label="Action roadmap"><title>Action roadmap</title>']
    x = 30
    for idx, (title, subtitle) in enumerate(steps):
        color = SVG_PALETTE[idx % len(SVG_PALETTE)]
        text_c = svg_text_color_for(color)
        parts.append(f'<rect x="{x}" y="56" width="210" height="74" rx="18" fill="{color}"></rect>')
        parts.append(f'<text x="{x+105}" y="87" text-anchor="middle" fill="{text_c}" font-size="18">{escape(title)}</text>')
        parts.append(f'<text x="{x+105}" y="110" text-anchor="middle" fill="{text_c}" font-size="12">{escape(subtitle)}</text>')
        if idx < len(steps) - 1:
            parts.append(f'<line x1="{x+210}" y1="93" x2="{x+250}" y2="93" stroke="{SVG_STROKE}" stroke-width="4"></line>')
            parts.append(f'<polygon points="{x+250},93 {x+238},86 {x+238},100" fill="{SVG_STROKE}"></polygon>')
        x += 250
    parts.append('</svg>')
    return ''.join(parts)


def svg_architecture_delta(areas: list[dict[str, Any]], top_files: list[dict[str, Any]]) -> str:
    primary = escape(str(areas[0]["area"])) if areas else "Primary Area"
    secondary = escape(str(areas[1]["area"])) if len(areas) > 1 else "Secondary Area"
    tertiary = escape(str(areas[2]["area"])) if len(areas) > 2 else "Output Area"
    lead_file = escape(str((top_files[0] or {}).get("path", "core/module.py"))) if top_files else "core/module.py"
    support_file = escape(str((top_files[1] or {}).get("path", "support/module.py"))) if len(top_files) > 1 else "support/module.py"
    p, t = SVG_PALETTE, SVG_SUBTITLE_TINTS
    return f"""
<svg viewBox="0 0 1100 320" class="flow" role="img" aria-label="Architecture delta">
  <title>Architecture delta</title>
  <defs>
    <marker id="arch-arrow" markerWidth="10" markerHeight="10" refX="9" refY="3" orient="auto">
      <path d="M0,0 L0,6 L9,3 z" fill="{SVG_STROKE}"></path>
    </marker>
  </defs>
  <rect x="30" y="120" width="180" height="72" rx="18" fill="{SVG_BG_DARK}"></rect>
  <text x="120" y="150" text-anchor="middle" fill="{SVG_TEXT_LIGHT}" font-size="18">Repository</text>
  <text x="120" y="174" text-anchor="middle" fill="{t[1]}" font-size="13">Change Set</text>
  <rect x="290" y="28" width="250" height="80" rx="18" fill="{p[1]}"></rect>
  <text x="415" y="60" text-anchor="middle" fill="{SVG_TEXT_LIGHT}" font-size="20">{primary}</text>
  <text x="415" y="84" text-anchor="middle" fill="{t[1]}" font-size="12">{lead_file}</text>
  <rect x="290" y="120" width="250" height="80" rx="18" fill="{p[2]}"></rect>
  <text x="415" y="152" text-anchor="middle" fill="{SVG_TEXT_DARK}" font-size="20">{secondary}</text>
  <text x="415" y="176" text-anchor="middle" fill="{SVG_TEXT_MUTED}" font-size="12">{support_file}</text>
  <rect x="290" y="212" width="250" height="80" rx="18" fill="{p[3]}"></rect>
  <text x="415" y="244" text-anchor="middle" fill="{SVG_TEXT_DARK}" font-size="20">{tertiary}</text>
  <text x="415" y="268" text-anchor="middle" fill="{SVG_TEXT_ACCENT}" font-size="12">Derived output / docs / UI</text>
  <rect x="640" y="74" width="190" height="78" rx="18" fill="{p[5]}"></rect>
  <text x="735" y="106" text-anchor="middle" fill="{SVG_TEXT_LIGHT}" font-size="18">Structure</text>
  <text x="735" y="130" text-anchor="middle" fill="{t[5]}" font-size="13">Module boundary</text>
  <rect x="640" y="178" width="190" height="78" rx="18" fill="{p[4]}"></rect>
  <text x="735" y="210" text-anchor="middle" fill="{SVG_TEXT_LIGHT}" font-size="18">Validation</text>
  <text x="735" y="234" text-anchor="middle" fill="{t[4]}" font-size="13">Risk / quality check</text>
  <rect x="900" y="120" width="160" height="72" rx="18" fill="{p[0]}"></rect>
  <text x="980" y="150" text-anchor="middle" fill="{SVG_TEXT_LIGHT}" font-size="18">Report Pack</text>
  <text x="980" y="174" text-anchor="middle" fill="{SVG_SUB_ON_DARK}" font-size="12">Daily / Weekly / Jira</text>
  <line x1="210" y1="156" x2="290" y2="68" stroke="{SVG_STROKE}" stroke-width="4" marker-end="url(#arch-arrow)"></line>
  <line x1="210" y1="156" x2="290" y2="160" stroke="{SVG_STROKE}" stroke-width="4" marker-end="url(#arch-arrow)"></line>
  <line x1="210" y1="156" x2="290" y2="252" stroke="{SVG_STROKE}" stroke-width="4" marker-end="url(#arch-arrow)"></line>
  <line x1="540" y1="68" x2="640" y2="113" stroke="{SVG_STROKE}" stroke-width="4" marker-end="url(#arch-arrow)"></line>
  <line x1="540" y1="160" x2="640" y2="113" stroke="{SVG_STROKE}" stroke-width="4" marker-end="url(#arch-arrow)"></line>
  <line x1="540" y1="252" x2="640" y2="217" stroke="{SVG_STROKE}" stroke-width="4" marker-end="url(#arch-arrow)"></line>
  <line x1="830" y1="113" x2="900" y2="156" stroke="{SVG_STROKE}" stroke-width="4" marker-end="url(#arch-arrow)"></line>
  <line x1="830" y1="217" x2="900" y2="156" stroke="{SVG_STROKE}" stroke-width="4" marker-end="url(#arch-arrow)"></line>
</svg>
"""


def svg_change_impact_map(areas: list[dict[str, Any]], top_files: list[dict[str, Any]], commits: list[dict[str, Any]]) -> str:
    if not areas and not top_files and not commits:
        return "<p>No impact data</p>"
    nodes = []
    for idx, item in enumerate(areas[:3], start=1):
        nodes.append((f"Area {idx}", str(item.get("area", "area")), f'{int(item.get("count", 0))} files'))
    for idx, item in enumerate(top_files[:2], start=len(nodes) + 1):
        nodes.append((f"File {idx}", str(item.get("path", "")), f'+{int(item.get("added", 0))} / -{int(item.get("deleted", 0))}'))
    width = 1100
    height = 320
    _is = SVG_IMPACT_STROKE
    imp_colors = [SVG_PALETTE[1], SVG_PALETTE[2], SVG_PALETTE[3], SVG_PALETTE[0], SVG_PALETTE[5]]
    parts = [f'<svg viewBox="0 0 {width} {height}" class="flow" role="img" aria-label="Change impact map"><title>Change impact map</title>']
    parts.append(f'<defs><marker id="impact-arrow" markerWidth="10" markerHeight="10" refX="9" refY="3" orient="auto"><path d="M0,0 L0,6 L9,3 z" fill="{_is}"></path></marker></defs>')
    parts.append(f'<rect x="30" y="126" width="190" height="70" rx="18" fill="{_is}"></rect>')
    parts.append(f'<text x="125" y="156" text-anchor="middle" fill="{SVG_TEXT_LIGHT}" font-size="18">Changed Sources</text>')
    parts.append(f'<text x="125" y="178" text-anchor="middle" fill="{SVG_SUB_ON_WARM}" font-size="12">Evidence from git diff</text>')
    x_positions = [320, 320, 320, 630, 630]
    y_positions = [24, 116, 208, 70, 186]
    for idx, node in enumerate(nodes[:5]):
        title, label, meta = node
        x = x_positions[idx]
        y = y_positions[idx]
        fill = imp_colors[idx % len(imp_colors)]
        text_fill = svg_text_color_for(fill)
        meta_fill = SVG_META_LIGHT if text_fill == SVG_TEXT_LIGHT else SVG_TEXT_MUTED
        parts.append(f'<rect x="{x}" y="{y}" width="230" height="74" rx="18" fill="{fill}"></rect>')
        parts.append(f'<text x="{x+115}" y="{y+28}" text-anchor="middle" fill="{text_fill}" font-size="16">{escape(title)}</text>')
        parts.append(f'<text x="{x+115}" y="{y+48}" text-anchor="middle" fill="{text_fill}" font-size="13">{escape(label[:34])}</text>')
        parts.append(f'<text x="{x+115}" y="{y+64}" text-anchor="middle" fill="{meta_fill}" font-size="11">{escape(meta)}</text>')
    parts.append(f'<rect x="920" y="126" width="150" height="70" rx="18" fill="{SVG_BG_DARK}"></rect>')
    parts.append(f'<text x="995" y="156" text-anchor="middle" fill="{SVG_TEXT_LIGHT}" font-size="18">Impacted Output</text>')
    parts.append(f'<text x="995" y="178" text-anchor="middle" fill="{SVG_SUB_ON_DARK}" font-size="12">UI / API / Docs / Jira</text>')
    for target_y in (61, 153, 245):
        parts.append(f'<line x1="220" y1="161" x2="320" y2="{target_y}" stroke="{_is}" stroke-width="4" marker-end="url(#impact-arrow)"></line>')
    parts.append(f'<line x1="550" y1="61" x2="630" y2="107" stroke="{_is}" stroke-width="4" marker-end="url(#impact-arrow)"></line>')
    parts.append(f'<line x1="550" y1="153" x2="630" y2="107" stroke="{_is}" stroke-width="4" marker-end="url(#impact-arrow)"></line>')
    parts.append(f'<line x1="550" y1="245" x2="630" y2="223" stroke="{_is}" stroke-width="4" marker-end="url(#impact-arrow)"></line>')
    parts.append(f'<line x1="860" y1="107" x2="920" y2="161" stroke="{_is}" stroke-width="4" marker-end="url(#impact-arrow)"></line>')
    parts.append(f'<line x1="860" y1="223" x2="920" y2="161" stroke="{_is}" stroke-width="4" marker-end="url(#impact-arrow)"></line>')
    parts.append('</svg>')
    return ''.join(parts)

def svg_sprint_gantt(tasks: list[dict[str, Any]], sprint: dict[str, Any], today: date | None = None) -> str:
    """Render a Gantt chart SVG for sprint tasks, grouped by Epic (큰틀).

    Each Epic gets a horizontal swimlane (band header + its tasks) so the
    Gantt mirrors the Jira Live Board grouping. Epic order matches the
    Live Board: task count desc → epic_key asc → "No Epic" last.
    """
    # sprint param kept for API compatibility (callers pass it positionally) but
    # the chart now derives its time range from actual task dates below.
    del sprint
    if today is None:
        today = date.today()

    # Only parent tasks with dates
    gantt_tasks = [t for t in tasks if t.get("start") and t.get("end")]
    if not gantt_tasks:
        return ""

    # Group by Epic
    epic_groups: dict[str, dict[str, Any]] = {}
    for t in gantt_tasks:
        ek = t.get("epic_key") or "_no_epic"
        if ek not in epic_groups:
            epic_groups[ek] = {"epic_summary": t.get("epic_summary", ""), "tasks": []}
        epic_groups[ek]["tasks"].append(t)

    # Within each Epic, sort by start date asc
    for g in epic_groups.values():
        g["tasks"].sort(key=lambda t: t.get("start", ""))

    def _epic_sort_key(item: tuple[str, dict[str, Any]]) -> tuple[int, int, str]:
        ek, g = item
        is_no_epic = 1 if ek == "_no_epic" else 0
        return (is_no_epic, -len(g["tasks"]), ek)

    sorted_groups = sorted(epic_groups.items(), key=_epic_sort_key)

    # Determine time range from actual task dates (tighter than full sprint)
    task_dates = []
    for t in gantt_tasks:
        try:
            task_dates.append(date.fromisoformat(t["start"]))
            task_dates.append(date.fromisoformat(t["end"]))
        except (ValueError, TypeError):
            pass
    if task_dates:
        range_start = min(task_dates) - timedelta(days=3)
        range_end = max(max(task_dates), today) + timedelta(days=7)
    else:
        range_start = today - timedelta(days=14)
        range_end = today + timedelta(days=30)

    total_days = max((range_end - range_start).days, 1)

    row_h = 32
    epic_h = 28       # Epic header band height
    gap_h = 6         # gap after each Epic group
    header_h = 40
    left_margin = 320
    right_margin = 20
    chart_w = 1000
    bar_area = chart_w - left_margin - right_margin

    body_h = 0
    for _, g in sorted_groups:
        body_h += epic_h + len(g["tasks"]) * row_h + gap_h
    svg_h = header_h + body_h + 14

    parts = [f'<div class="gantt-wrap"><svg viewBox="0 0 {chart_w} {svg_h}" role="img" aria-label="Sprint Gantt Chart">']
    parts.append(f'<title>Sprint Gantt Chart</title>')

    # Header: weekly markers only
    current = range_start
    while current <= range_end:
        x = left_margin + int(((current - range_start).days / total_days) * bar_area)
        if current.weekday() == 0:  # Monday
            parts.append(f'<text x="{x}" y="16" class="gantt-header">{current.strftime("%m/%d")}</text>')
            parts.append(f'<line x1="{x}" y1="22" x2="{x}" y2="{svg_h - 10}" stroke="var(--line)" stroke-width="0.5"/>')
        current += timedelta(days=1)

    # Today line (togglable)
    if range_start <= today <= range_end:
        today_x = left_margin + int(((today - range_start).days / total_days) * bar_area)
        parts.append(f'<g id="gantt-today-group"><line x1="{today_x}" y1="22" x2="{today_x}" y2="{svg_h - 10}" class="gantt-today"/>')
        parts.append(f'<text x="{today_x}" y="{svg_h - 2}" class="gantt-date" text-anchor="middle">Today</text></g>')

    # Epic swimlanes + task bars
    status_cls_map = {"done": "done", "in_progress": "in-progress", "pending": "pending"}
    y_cursor = header_h
    for epic_key, group in sorted_groups:
        # Epic header band — full chart width
        if epic_key == "_no_epic":
            badge = "No Epic"
            summary_text = "큰틀(Epic) 미연결"
            band_cls = "gantt-epic-band no-epic"
        else:
            badge = escape(epic_key)
            summary_text = escape(group["epic_summary"]) if group["epic_summary"] else badge
            band_cls = "gantt-epic-band"
        count = len(group["tasks"])
        parts.append(f'<rect x="0" y="{y_cursor}" width="{chart_w}" height="{epic_h}" class="{band_cls}"/>')
        parts.append(f'<text x="10" y="{y_cursor + 19}" class="gantt-epic-key">{badge}</text>')
        parts.append(f'<text x="92" y="{y_cursor + 19}" class="gantt-epic-summary">{summary_text[:70]}</text>')
        parts.append(f'<text x="{chart_w - right_margin}" y="{y_cursor + 19}" class="gantt-epic-count" text-anchor="end">{count}개</text>')
        y_cursor += epic_h

        for task in group["tasks"]:
            key = escape(task.get("key", ""))
            title = escape(task.get("title", ""))[:28]
            try:
                t_start = date.fromisoformat(task["start"])
                t_end = date.fromisoformat(task["end"])
            except (ValueError, TypeError):
                y_cursor += row_h
                continue

            st = task.get("status", "pending")
            cls = status_cls_map.get(st, "pending")
            if t_end < today and st != "done":
                cls = "overdue"

            bar_x = left_margin + max(0, int(((t_start - range_start).days / total_days) * bar_area))
            bar_w = max(8, int(((t_end - t_start).days / total_days) * bar_area))

            parts.append(f'<text x="{left_margin - 8}" y="{y_cursor + 18}" class="gantt-label" text-anchor="end">{key} {title}</text>')
            parts.append(f'<rect x="{bar_x}" y="{y_cursor + 6}" width="{bar_w}" height="{row_h - 12}" class="gantt-bar {cls}"/>')
            parts.append(f'<text x="{bar_x + 4}" y="{y_cursor + 20}" class="gantt-date">{task["start"][5:]} ~ {task["end"][5:]}</text>')
            y_cursor += row_h

        y_cursor += gap_h

    parts.append('</svg>')
    parts.append('<div style="text-align:right;padding:6px 12px;">')
    parts.append('<button class="jira-btn" id="gantt-today-toggle" onclick="toggleGanttToday()">Today OFF</button>')
    parts.append('</div></div>')
    return ''.join(parts)


def html_jira_live_board(project_config: dict[str, Any] | None = None) -> str:
    """Render an interactive Jira task board with action buttons.

    Fetches live data from Jira if configured, otherwise returns empty string.
    The board includes comment, complete, and add-subtask buttons that call
    the local jira_proxy server (localhost:18923).
    """
    try:
        from workflow.task_provider import get_task_provider
        provider = get_task_provider(project_config)
        if not hasattr(provider, 'add_comment'):
            return ""
        data = provider.get_tasks()
    except Exception as exc:
        # Silent fail used to hide ImportError, JIRA_TOKEN expiry, network
        # errors, etc. — board just vanished from the portfolio. Log to stderr
        # so scheduler.log captures the cause; caller still gets safe empty.
        import sys, traceback
        proj_name = (project_config or {}).get("name", "?")
        print(f"[html_jira_live_board:{proj_name}] {exc!r}", file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        return ""

    tasks = data.get("tasks", [])
    if not tasks:
        return ""

    sprint = data.get("sprint", {})
    sprint_name = escape(sprint.get("name", ""))
    sprint_period = ""
    if sprint.get("start") and sprint.get("end"):
        sprint_period = f'{sprint["start"]} ~ {sprint["end"]}'

    status_cls = {"done": "done", "in_progress": "in-progress", "pending": "pending"}
    status_label = {"done": "Done", "in_progress": "In Progress", "pending": "To Do"}

    today = date.today()

    # Group sprint tasks by Epic (큰틀) so the board renders "Epic → its tasks"
    # structure instead of a flat list. Tasks without an Epic Link fall into a
    # "No Epic" bucket so they're still visible.
    raw_groups: dict[str, dict[str, Any]] = {}
    for task in tasks:
        ek = task.get("epic_key") or "_no_epic"
        if ek not in raw_groups:
            raw_groups[ek] = {"epic_summary": task.get("epic_summary", ""), "tasks": []}
        raw_groups[ek]["tasks"].append(task)

    # Sort: epics with more sprint tasks first (활성 영역 우선), then epic_key asc.
    # "No Epic" always last so attached work stays visually grouped.
    def _epic_sort_key(item: tuple[str, dict[str, Any]]) -> tuple[int, int, str]:
        ek, g = item
        is_no_epic = 1 if ek == "_no_epic" else 0
        return (is_no_epic, -len(g["tasks"]), ek)

    sorted_groups = sorted(raw_groups.items(), key=_epic_sort_key)

    rows: list[str] = []
    for epic_key, group in sorted_groups:
        group_tasks = group["tasks"]
        if epic_key == "_no_epic":
            rows.append(
                '<div class="epic-group no-epic"><div class="epic-header">'
                '<span class="epic-key">No Epic</span>'
                '<span class="epic-summary">큰틀(Epic) 미연결</span>'
                f'<span class="epic-count">{len(group_tasks)}개</span>'
                '</div>'
            )
        else:
            es_html = escape(group["epic_summary"]) if group["epic_summary"] else escape(epic_key)
            rows.append(
                '<div class="epic-group"><div class="epic-header">'
                f'<span class="epic-key">{escape(epic_key)}</span>'
                f'<span class="epic-summary">{es_html}</span>'
                f'<span class="epic-count">{len(group_tasks)}개</span>'
                '</div>'
            )

        for task in group_tasks:
            key = escape(task.get("key", ""))
            title = escape(task.get("title", ""))
            st = task.get("status", "pending")
            cls = status_cls.get(st, "pending")
            label = status_label.get(st, "To Do")
            t_start = task.get("start", "")
            t_end = task.get("end", "")

            # Date display with overdue check + inline editor toggle.
            # The pencil emoji is the click affordance even when start/end are empty.
            overdue_cls = ""
            date_label = "—"
            if t_start and t_end:
                try:
                    if date.fromisoformat(t_end) < today and st != "done":
                        overdue_cls = " overdue"
                except ValueError:
                    pass
                date_label = f"{t_start[5:]} ~ {t_end[5:]}"
            date_html = (
                f'<span class="jira-date{overdue_cls}" data-start="{t_start}" data-end="{t_end}" '
                f'onclick="jiraEditDates(this)" title="시작/종료 날짜 변경">'
                f'{date_label}</span>'
            )

            actions = ""
            if st == "in_progress":
                actions = f'''<button class="jira-btn complete" onclick="jiraComplete('{key}')">Complete</button>'''
            actions += f'''<button class="jira-btn" onclick="jiraComment('{key}')">Comment</button>'''
            actions += f'''<button class="jira-btn add" onclick="jiraAddSub('{key}')">+ Sub</button>'''

            rows.append(f'''<div class="jira-task" data-key="{key}">
  <span class="jira-key">{key}</span>
  <span class="jira-summary">{title}</span>
  {date_html}
  <span class="jira-task-actions">
    <span class="jira-status {cls}">{label}</span>
    {actions}
  </span>
</div>''')

            for sub in task.get("subtasks", []):
                skey = escape(sub.get("key", ""))
                stitle = escape(sub.get("title", ""))
                sst = sub.get("status", "pending")
                scls = status_cls.get(sst, "pending")
                slabel = status_label.get(sst, "To Do")
                ss_start = sub.get("start", "")
                ss_end = sub.get("end", "")

                s_overdue = ""
                s_label = "—"
                if ss_start and ss_end:
                    try:
                        if date.fromisoformat(ss_end) < today and sst != "done":
                            s_overdue = " overdue"
                    except ValueError:
                        pass
                    s_label = f"{ss_start[5:]} ~ {ss_end[5:]}"
                sub_date_html = (
                    f'<span class="jira-date{s_overdue}" data-start="{ss_start}" data-end="{ss_end}" '
                    f'onclick="jiraEditDates(this)" title="시작/종료 날짜 변경">'
                    f'{s_label}</span>'
                )

                sub_actions = ""
                if sst == "in_progress":
                    sub_actions = f'''<button class="jira-btn complete" onclick="jiraComplete('{skey}')">Complete</button>'''
                sub_actions += f'''<button class="jira-btn" onclick="jiraComment('{skey}')">Comment</button>'''

                rows.append(f'''<div class="jira-task subtask" data-key="{skey}">
  <span class="jira-key">{skey}</span>
  <span class="jira-summary">{stitle}</span>
  {sub_date_html}
  <span class="jira-task-actions">
    <span class="jira-status {scls}">{slabel}</span>
    {sub_actions}
  </span>
</div>''')

        rows.append('</div>')  # close .epic-group

    # Count all items including subtasks
    all_items = []
    for t in tasks:
        all_items.append(t)
        all_items.extend(t.get("subtasks", []))
    done_count = sum(1 for t in all_items if t.get("status") == "done")
    in_prog = sum(1 for t in all_items if t.get("status") == "in_progress")
    pending = sum(1 for t in all_items if t.get("status") == "pending")

    gantt_html = svg_sprint_gantt(tasks, sprint, today)

    # project_key drives /api/jira/issue/create routing — without this, every
    # board on the multi-project portfolio would create into the proxy's
    # default project (APPL).
    project_key = ""
    if project_config and isinstance(project_config.get("jira"), dict):
        project_key = (project_config["jira"].get("project_key") or "").strip()
    pk_attr = escape(project_key)
    # The provider's sprint dict carries name/start/end only; the configured
    # sprint_id is what the 계획 작성 modal pre-fills.
    sprint_id_cfg = ""
    if project_config and isinstance(project_config.get("jira"), dict):
        sprint_id_cfg = str(project_config["jira"].get("sprint_id") or "")
    sprint_attr = escape(str(sprint.get("id") or sprint_id_cfg))

    return f'''
{gantt_html}
<div class="jira-board" id="jira-live-board" data-project-key="{pk_attr}">
  <div class="jira-board-header">
    <div>
      <h3>Jira Sprint Board</h3>
      <span class="sprint-meta">{sprint_name} &middot; {sprint_period}</span>
    </div>
    <div class="jira-board-actions">
      <span class="jira-status done">{done_count} Done</span>
      <span class="jira-status in-progress">{in_prog} In Progress</span>
      <span class="jira-status pending">{pending} To Do</span>
      <button class="jira-btn new-issue" onclick="jiraNewEpic('{pk_attr}')" title="새 에픽(큰틀) 생성">+ 새 에픽</button>
      <button class="jira-btn new-issue" onclick="jiraNewTask('{pk_attr}')" title="새 작업 생성">+ 새 작업</button>
      <button class="jira-btn new-issue" onclick="jiraNewPlan('{pk_attr}', '{sprint_attr}')" title="큰 단위 작업 + 부작업을 한 번에 검토·등록">+ 계획 작성</button>
    </div>
  </div>
  {"".join(rows)}
  <div class="jira-board-footer">
    <button class="jira-btn" onclick="jiraRefresh()">Refresh</button>
  </div>
</div>
<div id="jira-toast" class="jira-toast"></div>
'''


JIRA_BOARD_SCRIPT = """
<script>
(function() {
  const API = (location.port === '18923') ? location.origin : 'http://localhost:18923';

  // HTML escape for safe interpolation into innerHTML / attributes / onclick().
  // Matches Python's html.escape(..., quote=True).
  const escHtml = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) =>
    ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

  window.jiraToast = function(msg) {
    const el = document.getElementById('jira-toast');
    el.textContent = msg;
    el.classList.add('show');
    setTimeout(() => el.classList.remove('show'), 2500);
  };

  window.jiraComplete = function(key) {
    const overlay = document.createElement('div');
    overlay.className = 'jira-modal-overlay';
    overlay.innerHTML = `
      <div class="jira-modal">
        <h4>${key} - 완료 처리</h4>
        <div class="field-group">
          <label class="field-label" for="jira-modal-text">댓글 (Comment)</label>
          <textarea id="jira-modal-text" rows="3" placeholder="완료 보고 댓글을 작성하세요..."></textarea>
        </div>
        <div class="field-group">
          <label class="field-label" for="jira-modal-desc">설명 (Description) — 비워두면 변경 안 함</label>
          <textarea id="jira-modal-desc" rows="3" placeholder="이슈 설명을 갱신하려면 입력하세요 (선택)"></textarea>
        </div>
        <div class="modal-actions">
          <button class="jira-btn" onclick="this.closest('.jira-modal-overlay').remove()">취소</button>
          <button class="jira-btn complete" onclick="jiraDoComplete('${key}', this)">종료 요청</button>
        </div>
      </div>`;
    document.body.appendChild(overlay);
    overlay.querySelector('textarea').focus();
  };

  window.jiraDoComplete = function(key, btn) {
    const text = document.getElementById('jira-modal-text').value;
    const desc = document.getElementById('jira-modal-desc').value;
    if (!text.trim()) { jiraToast('댓글을 입력하세요'); return; }
    btn.disabled = true;
    btn.textContent = '처리 중...';
    fetch(API + '/api/issue/' + key + '/complete', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({comment: text, description: desc})
    }).then(r => r.json()).then(d => {
      btn.closest('.jira-modal-overlay').remove();
      if (d.ok) {
        const suffix = desc.trim() ? ' (설명 포함)' : '';
        jiraToast(key + ' → 종료 요청 완료' + suffix); _afterAction();
        const row = document.querySelector('[data-key="' + key + '"]');
        if (row) {
          const st = row.querySelector('.jira-status');
          if (st) { st.className = 'jira-status done'; st.textContent = 'Done'; }
        }
      } else {
        const reasons = [];
        if (d.comment_ok === false) reasons.push('완료처리' + (d.comment_error ? ' — ' + d.comment_error : ''));
        if (d.description_ok === false) reasons.push('설명' + (d.description_error ? ' — ' + d.description_error : ''));
        jiraToast(key + ' 실패: ' + (reasons.join(' / ') || d.error || 'unknown'));
      }
    }).catch(e => { btn.closest('.jira-modal-overlay').remove(); jiraToast('프록시 서버 미실행 (python scripts/jira_proxy.py) (localhost:18923)'); });
  };

  window.jiraComment = function(key) {
    const overlay = document.createElement('div');
    overlay.className = 'jira-modal-overlay';
    overlay.innerHTML = `
      <div class="jira-modal">
        <h4>${key} - 댓글 / 설명</h4>
        <div class="field-group">
          <label class="field-label" for="jira-modal-text">댓글 (Comment)</label>
          <textarea id="jira-modal-text" rows="3" placeholder="진행 상황이나 메모 — 댓글로 추가됩니다"></textarea>
        </div>
        <div class="field-group">
          <label class="field-label" for="jira-modal-desc">설명 (Description) — 비워두면 변경 안 함</label>
          <textarea id="jira-modal-desc" rows="3" placeholder="이슈 본문 설명을 갱신하려면 입력하세요 (선택)"></textarea>
        </div>
        <div class="modal-actions">
          <button class="jira-btn" onclick="this.closest('.jira-modal-overlay').remove()">취소</button>
          <button class="jira-btn" onclick="jiraDoComment('${key}', this)">작성</button>
        </div>
      </div>`;
    document.body.appendChild(overlay);
    overlay.querySelector('textarea').focus();
  };

  window.jiraDoComment = function(key, btn) {
    const text = document.getElementById('jira-modal-text').value;
    const desc = document.getElementById('jira-modal-desc').value;
    if (!text.trim() && !desc.trim()) { jiraToast('댓글 또는 설명 중 하나는 입력하세요'); return; }
    btn.disabled = true;
    fetch(API + '/api/issue/' + key + '/comment', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({comment: text, description: desc})
    }).then(r => r.json()).then(d => {
      btn.closest('.jira-modal-overlay').remove();
      if (d.ok) {
        const parts = [];
        if (text.trim()) parts.push('댓글');
        if (desc.trim()) parts.push('설명');
        jiraToast(key + ' ' + parts.join('+') + ' 반영 완료');
        _afterAction();
      } else {
        const reasons = [];
        if (d.comment_ok === false) reasons.push('댓글' + (d.comment_error ? ' — ' + d.comment_error : ''));
        if (d.description_ok === false) reasons.push('설명' + (d.description_error ? ' — ' + d.description_error : ''));
        jiraToast(key + ' 실패: ' + (reasons.join(' / ') || 'unknown'));
      }
    }).catch(() => { btn.closest('.jira-modal-overlay').remove(); jiraToast('프록시 서버 미실행 (python scripts/jira_proxy.py)'); });
  };

  window.jiraAddSub = function(parentKey) {
    const overlay = document.createElement('div');
    overlay.className = 'jira-modal-overlay';
    overlay.innerHTML = `
      <div class="jira-modal">
        <h4>${parentKey} - 부작업 추가</h4>
        <div class="field-group">
          <label class="field-label" for="jira-modal-text">제목 (Summary)</label>
          <input id="jira-modal-text" type="text" placeholder="부작업 제목을 입력하세요...">
        </div>
        <div class="field-group">
          <label class="field-label" for="jira-modal-desc">설명 (Description) — 선택</label>
          <textarea id="jira-modal-desc" rows="3" placeholder="부작업 본문 설명 (선택)"></textarea>
        </div>
        <div class="modal-actions">
          <button class="jira-btn" onclick="this.closest('.jira-modal-overlay').remove()">취소</button>
          <button class="jira-btn add" onclick="jiraDoAdd('${parentKey}', this)">생성</button>
        </div>
      </div>`;
    document.body.appendChild(overlay);
    overlay.querySelector('input').focus();
  };

  window.jiraDoAdd = function(parentKey, btn) {
    const text = document.getElementById('jira-modal-text').value;
    const desc = document.getElementById('jira-modal-desc').value;
    if (!text.trim()) { jiraToast('제목을 입력하세요'); return; }
    btn.disabled = true;
    fetch(API + '/api/issue/create', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({parent_key: parentKey, summary: text, description: desc})
    }).then(r => r.json()).then(d => {
      btn.closest('.jira-modal-overlay').remove();
      if (d.ok) {
        const suffix = desc.trim() ? ' (설명 포함)' : '';
        jiraToast(d.key + ' 생성 완료 (' + parentKey + ' 하위)' + suffix);
        _afterAction();
      } else { jiraToast('실패: ' + (d.error || 'unknown')); }
    }).catch(() => { btn.closest('.jira-modal-overlay').remove(); jiraToast('프록시 서버 미실행 (python scripts/jira_proxy.py)'); });
  };

  // --- Epic / Task creation at project root ---------------------------
  // The +Sub flow above creates a subtask under an existing parent. These
  // two flows create top-level issues: 'Epic' (큰틀) and 'Task' (작업).
  // Tasks can optionally roll up under an Epic via the Epic Link customfield,
  // which the backend auto-detects on first use. Task creation under an Epic
  // inherits required customfields (주간보고 사항 etc.) from the parent Epic.

  function _datesFieldHtml() {
    // data-field attributes (not IDs) so multiple create modals can coexist
    // without colliding on document-level getElementById lookups.
    return `
        <div class="field-group">
          <label class="field-label">시작일 ~ 종료일 (선택)</label>
          <div class="field-row">
            <input type="date" data-field="start" placeholder="YYYY-MM-DD">
            <span class="field-dash">~</span>
            <input type="date" data-field="end" placeholder="YYYY-MM-DD">
          </div>
        </div>`;
  }

  // Attach overlay-click and Escape to close. We only close when the click
  // target IS the overlay itself (not bubbled from inside the modal) so that
  // clicking inputs/buttons doesn't dismiss user input.
  function _wireModalDismiss(overlay) {
    const escHandler = function(ev) {
      if (ev.key === 'Escape') overlay.remove();
    };
    document.addEventListener('keydown', escHandler);
    // Replace remove() so every dismiss path (overlay click, Cancel button,
    // successful create, programmatic close) unhooks the listener. Avoids
    // accumulating dangling keydown handlers across many open/close cycles.
    const origRemove = overlay.remove.bind(overlay);
    overlay.remove = function() {
      document.removeEventListener('keydown', escHandler);
      origRemove();
    };
    overlay.addEventListener('click', function(ev) {
      if (ev.target === overlay) overlay.remove();
    });
  }

  // Surface backend errors inline (modal stays open, inputs preserved) instead
  // of via the auto-dismissing toast — Jira's 400 messages are long and the
  // user otherwise loses both the reason and the typed values.
  function _setCreateError(overlay, msg) {
    let box = overlay.querySelector('.jira-create-error');
    if (!box) {
      box = document.createElement('div');
      box.className = 'jira-create-error';
      box.style.cssText = 'margin: 0 0 10px; padding: 8px 10px; background: var(--err-bg,#fee); color: var(--err-ink,#900); border: 1px solid var(--err-ink,#900); border-radius: 6px; font-size: 12px; white-space: pre-wrap; word-break: break-word;';
      const actions = overlay.querySelector('.modal-actions');
      if (actions) actions.parentElement.insertBefore(box, actions);
    }
    box.textContent = msg;
  }

  // Scope-aware field reader. Multiple create modals can coexist (e.g. user
  // opens "+ 새 에픽" then "+ 새 작업" without closing the first), so we must
  // not use document.getElementById which returns whichever instance was
  // mounted first. Always query within the overlay that hosts the button.
  function _field(overlay, name) {
    return overlay.querySelector('[data-field="' + name + '"]');
  }
  function _val(overlay, name) {
    const el = _field(overlay, name);
    return el ? (el.value || '') : '';
  }

  window.jiraNewEpic = function(projectKey) {
    const overlay = document.createElement('div');
    overlay.className = 'jira-modal-overlay';
    overlay.dataset.projectKey = projectKey || '';
    overlay.innerHTML = `
      <div class="jira-modal">
        <h4>새 에픽 (큰틀) 생성${projectKey ? ' — ' + projectKey : ''}</h4>
        <div class="field-group">
          <label class="field-label">제목 (Summary)</label>
          <input type="text" data-field="summary" placeholder="에픽 제목을 입력하세요...">
        </div>
        <div class="field-group">
          <label class="field-label">설명 (Description) — 선택</label>
          <textarea rows="3" data-field="desc" placeholder="에픽 본문 설명 (선택)"></textarea>
        </div>
        ${_datesFieldHtml()}
        <div class="modal-actions">
          <button class="jira-btn" onclick="this.closest('.jira-modal-overlay').remove()">취소</button>
          <button class="jira-btn add" onclick="jiraDoCreate('epic', this)">생성</button>
        </div>
      </div>`;
    document.body.appendChild(overlay);
    _wireModalDismiss(overlay);
    _field(overlay, 'summary').focus();
  };

  window.jiraNewTask = function(projectKey) {
    const overlay = document.createElement('div');
    overlay.className = 'jira-modal-overlay';
    overlay.dataset.projectKey = projectKey || '';
    overlay.innerHTML = `
      <div class="jira-modal">
        <h4>새 작업 생성${projectKey ? ' — ' + projectKey : ''}</h4>
        <div class="field-group">
          <label class="field-label">상위 큰틀 (Epic) <span class="hint" style="font-weight:500;text-transform:none;color:var(--muted);">— 선택 시 일정·주간보고 사항 자동 상속</span></label>
          <select data-field="epic"><option value="">(큰틀 없음)</option></select>
        </div>
        <div class="field-group">
          <label class="field-label">제목 (Summary)</label>
          <input type="text" data-field="summary" placeholder="작업 제목을 입력하세요...">
        </div>
        <div class="field-group">
          <label class="field-label">설명 (Description) — 선택</label>
          <textarea rows="3" data-field="desc" placeholder="작업 본문 설명 (선택)"></textarea>
        </div>
        <div class="field-group">
          <label class="field-label">주간보고 사항 <span class="hint" style="font-weight:500;text-transform:none;color:var(--muted);">— Yes/No 필수. 비우면 부모 큰틀에서 상속</span></label>
          <select data-field="report">
            <option value="">(부모 큰틀에서 상속)</option>
            <option value="yes">Yes — 주간보고에 포함</option>
            <option value="no">No — 주간보고 제외</option>
          </select>
        </div>
        ${_datesFieldHtml()}
        <div class="modal-actions">
          <button class="jira-btn" onclick="this.closest('.jira-modal-overlay').remove()">취소</button>
          <button class="jira-btn add" onclick="jiraDoCreate('task', this)">생성</button>
        </div>
      </div>`;
    document.body.appendChild(overlay);
    _wireModalDismiss(overlay);
    // Populate the Epic dropdown for THIS overlay's project, asynchronously.
    const url = API + '/api/jira/epics' + (projectKey ? ('?project=' + encodeURIComponent(projectKey)) : '');
    fetch(url).then(r => r.json()).then(d => {
      const sel = _field(overlay, 'epic');
      if (!sel) return;
      (d.epics || []).forEach(e => {
        const opt = document.createElement('option');
        opt.value = e.key;
        opt.textContent = e.key + ' — ' + (e.summary || '');
        sel.appendChild(opt);
      });
    }).catch(() => { /* silent — dropdown stays as "(에픽 없음)" */ });
    _field(overlay, 'summary').focus();
  };

  window.jiraDoCreate = function(kind, btn) {
    const overlay = btn.closest('.jira-modal-overlay');
    const projectKey = overlay.dataset.projectKey || '';
    const summary = _val(overlay, 'summary');
    const desc = _val(overlay, 'desc');
    const start = _val(overlay, 'start');
    const end = _val(overlay, 'end');
    const epicKey = (kind === 'task') ? _val(overlay, 'epic') : '';
    const reportRequired = (kind === 'task') ? _val(overlay, 'report') : '';
    if (!summary.trim()) { _setCreateError(overlay, '제목은 필수입니다.'); return; }
    if (start && end && start > end) { _setCreateError(overlay, '시작일이 종료일보다 늦을 수 없습니다.'); return; }
    btn.disabled = true;
    btn.textContent = '생성 중...';
    fetch(API + '/api/jira/issue/create', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({type: kind, summary, description: desc, start, end, epic_key: epicKey, project_key: projectKey, report_required: reportRequired})
    }).then(r => r.json()).then(d => {
      if (d.ok) {
        overlay.remove();
        const kindLabel = kind === 'epic' ? '에픽' : '작업';
        const epicSuffix = (kind === 'task' && epicKey) ? ' (' + epicKey + ' 하위)' : '';
        const pkSuffix = projectKey ? (' [' + projectKey + ']') : '';
        jiraToast(d.key + ' ' + kindLabel + ' 생성 완료' + epicSuffix + pkSuffix);
        _afterAction();
      } else {
        // Keep modal open so user can fix the issue (typically a missing
        // required customfield like 주간보고 사항) without re-typing.
        _setCreateError(overlay, '생성 실패 — ' + (d.error || 'unknown'));
        btn.disabled = false;
        btn.textContent = '생성';
      }
    }).catch(() => {
      _setCreateError(overlay, '프록시 서버 미실행 (python scripts/jira_proxy.py)');
      btn.disabled = false;
      btn.textContent = '생성';
    });
  };

  window.jiraRefresh = function() {
    const btn = document.querySelector('.jira-board-footer .jira-btn');
    if (btn) { btn.disabled = true; btn.textContent = '갱신 중...'; }
    fetch(API + '/api/sprint/tasks')
      .then(r => r.json())
      .then(data => {
        const board = document.getElementById('jira-live-board');
        if (!board) { location.reload(); return; }
        const tasks = data.tasks || [];
        const sprint = data.sprint || {};
        const statusCls = {done:'done', in_progress:'in-progress', pending:'pending'};
        const statusLabel = {done:'Done', in_progress:'In Progress', pending:'To Do'};
        const today = new Date().toISOString().slice(0,10);

        // Count all items including subtasks
        let allItems = [];
        tasks.forEach(t => { allItems.push(t); (t.subtasks||[]).forEach(s => allItems.push(s)); });
        const doneC = allItems.filter(i => i.status==='done').length;
        const progC = allItems.filter(i => i.status==='in_progress').length;
        const todoC = allItems.filter(i => i.status==='pending').length;

        // Rebuild header counts
        // Only the count chips are replaced — the "+ 새 에픽 / + 새 작업 / + 계획 작성"
        // buttons live in the same container and must survive a refresh.
        const header = board.querySelector('.jira-board-actions');
        if (header) {
          header.querySelectorAll('.jira-status').forEach(el => el.remove());
          const chips = document.createElement('span');
          chips.innerHTML =
            `<span class="jira-status done">${doneC} Done</span>` +
            `<span class="jira-status in-progress">${progC} In Progress</span>` +
            `<span class="jira-status pending">${todoC} To Do</span>`;
          header.prepend(...chips.childNodes);
        }

        // Drop both old task rows AND old epic-group wrappers — we rebuild
        // both so the swimlanes stay in sync with current data.
        board.querySelectorAll('.jira-task').forEach(r => r.remove());
        board.querySelectorAll('.epic-group').forEach(g => g.remove());
        const footer = board.querySelector('.jira-board-footer');

        const renderDate = (start, end, isDone) => {
          const sEsc = escHtml(start || '');
          const eEsc = escHtml(end || '');
          const label = (start && end) ? `${escHtml(start.slice(5))} ~ ${escHtml(end.slice(5))}` : '—';
          const overdue = (start && end && end < today && !isDone) ? ' overdue' : '';
          return `<span class="jira-date${overdue}" data-start="${sEsc}" data-end="${eEsc}" onclick="jiraEditDates(this)" title="시작/종료 날짜 변경">${label}</span>`;
        };

        const renderTaskRow = (task, isSubtask) => {
          const st = task.status || 'pending';
          const cls = statusCls[st] || 'pending';
          const label = statusLabel[st] || 'To Do';
          const keyEsc = escHtml(task.key || '');
          const titleEsc = escHtml(task.title || '');
          const dateHtml = renderDate(task.start || '', task.end || '', st === 'done');
          let actions = '';
          if (st === 'in_progress') actions += `<button class="jira-btn complete" onclick="jiraComplete('${keyEsc}')">Complete</button>`;
          actions += `<button class="jira-btn" onclick="jiraComment('${keyEsc}')">Comment</button>`;
          if (!isSubtask) actions += `<button class="jira-btn add" onclick="jiraAddSub('${keyEsc}')">+ Sub</button>`;
          const row = document.createElement('div');
          row.className = isSubtask ? 'jira-task subtask' : 'jira-task';
          row.dataset.key = task.key || '';
          row.innerHTML = `<span class="jira-key">${keyEsc}</span>` +
            `<span class="jira-summary">${titleEsc}</span>${dateHtml}` +
            `<span class="jira-task-actions"><span class="jira-status ${cls}">${label}</span>${actions}</span>`;
          return row;
        };

        // Group tasks by Epic (큰틀) — mirrors the server-side render so the
        // swimlane layout survives refresh.
        const epicGroups = {};
        tasks.forEach(t => {
          const ek = t.epic_key || '_no_epic';
          if (!epicGroups[ek]) epicGroups[ek] = {epic_summary: t.epic_summary || '', tasks: []};
          epicGroups[ek].tasks.push(t);
        });
        const sortedEpics = Object.keys(epicGroups).sort((a, b) => {
          const aNo = a === '_no_epic' ? 1 : 0;
          const bNo = b === '_no_epic' ? 1 : 0;
          if (aNo !== bNo) return aNo - bNo;
          const ac = epicGroups[a].tasks.length;
          const bc = epicGroups[b].tasks.length;
          if (ac !== bc) return bc - ac;
          return a.localeCompare(b);
        });

        sortedEpics.forEach(ek => {
          const g = epicGroups[ek];
          const isNoEpic = ek === '_no_epic';
          const wrap = document.createElement('div');
          wrap.className = 'epic-group' + (isNoEpic ? ' no-epic' : '');
          const summaryText = isNoEpic ? '큰틀(Epic) 미연결' : (g.epic_summary || ek);
          const keyLabel = isNoEpic ? 'No Epic' : ek;
          const hdr = document.createElement('div');
          hdr.className = 'epic-header';
          hdr.innerHTML = `<span class="epic-key">${escHtml(keyLabel)}</span>` +
            `<span class="epic-summary">${escHtml(summaryText)}</span>` +
            `<span class="epic-count">${g.tasks.length}개</span>`;
          wrap.appendChild(hdr);
          g.tasks.forEach(task => {
            wrap.appendChild(renderTaskRow(task, false));
            (task.subtasks || []).forEach(sub => wrap.appendChild(renderTaskRow(sub, true)));
          });
          board.insertBefore(wrap, footer);
        });

        // Refresh the Gantt chart in place. The server returns a freshly
        // rendered SVG so date changes (made via the inline editor) are reflected.
        if (typeof data.gantt_html === 'string') {
          const ganttWrap = document.querySelector('.gantt-wrap');
          if (data.gantt_html) {
            if (ganttWrap) {
              ganttWrap.outerHTML = data.gantt_html;
            } else {
              // Server has a chart but the page didn't render one — insert before board.
              board.insertAdjacentHTML('beforebegin', data.gantt_html);
            }
            // Re-apply saved Today-line visibility — the page-load IIFE only
            // runs once, so a fresh SVG would otherwise show Today regardless.
            const saved = localStorage.getItem('gantt-today-visible');
            if (saved === '0') {
              const g = document.getElementById('gantt-today-group');
              const tBtn = document.getElementById('gantt-today-toggle');
              if (g) g.style.display = 'none';
              if (tBtn) tBtn.textContent = 'Today ON';
            }
          } else if (ganttWrap) {
            // No tasks with dates anymore — drop the chart.
            ganttWrap.remove();
          }
        }

        if (btn) { btn.disabled = false; btn.textContent = 'Refresh'; }
        jiraToast('Sprint Board 갱신 완료');
      })
      .catch(() => {
        if (btn) { btn.disabled = false; btn.textContent = 'Refresh'; }
        jiraToast('갱신 실패 — 프록시 서버 확인');
      });
  };

  // Auto-refresh board after complete/comment actions
  window._afterAction = function() { setTimeout(jiraRefresh, 1000); setTimeout(function(){ if(window.suggRefresh) suggRefresh(); }, 1500); };

  // --- Inline date editor (.jira-date click → two date inputs + save/cancel)
  window.jiraEditDates = function(span) {
    if (!span || span.classList.contains('editing')) return;
    const row = span.closest('.jira-task');
    if (!row) return;
    const key = row.dataset.key;
    const start = span.dataset.start || '';
    const end = span.dataset.end || '';
    span._original = span.innerHTML;
    span.classList.add('editing');
    span.removeAttribute('onclick');
    span.removeAttribute('title');
    span.innerHTML =
      `<input type="date" class="jira-date-input start" value="${start}" onclick="event.stopPropagation()">` +
      `<span class="jira-date-dash">~</span>` +
      `<input type="date" class="jira-date-input end" value="${end}" onclick="event.stopPropagation()">` +
      `<button class="jira-btn jira-date-save" onclick="event.stopPropagation(); jiraSaveDates('${key}', this.parentElement)">저장</button>` +
      `<button class="jira-btn jira-date-cancel" onclick="event.stopPropagation(); jiraCancelDates(this.parentElement)">취소</button>`;
    const first = span.querySelector('.jira-date-input.start');
    if (first) first.focus();
  };

  window.jiraCancelDates = function(span) {
    span.innerHTML = span._original || '—';
    span.classList.remove('editing');
    span.setAttribute('onclick', 'jiraEditDates(this)');
    span.setAttribute('title', '시작/종료 날짜 변경');
  };

  window.jiraSaveDates = function(key, span) {
    const startInput = span.querySelector('.jira-date-input.start');
    const endInput = span.querySelector('.jira-date-input.end');
    if (!startInput || !endInput) return;
    const start = startInput.value || '';
    const end = endInput.value || '';
    if (start && end && start > end) { jiraToast('시작일이 종료일보다 늦을 수 없습니다'); return; }
    const saveBtn = span.querySelector('.jira-date-save');
    if (saveBtn) { saveBtn.disabled = true; saveBtn.textContent = '저장 중…'; }
    fetch(API + '/api/issue/' + key + '/dates', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({start, end})
    }).then(r => r.json()).then(d => {
      if (d.ok) {
        const today = new Date().toISOString().slice(0, 10);
        const row = span.closest('.jira-task');
        const status = row && row.querySelector('.jira-status');
        const isDone = !!(status && status.classList.contains('done'));
        span.dataset.start = start;
        span.dataset.end = end;
        span.innerHTML = (start && end) ? `${start.slice(5)} ~ ${end.slice(5)}` : '—';
        span.classList.remove('editing', 'overdue');
        if (start && end && end < today && !isDone) span.classList.add('overdue');
        span.setAttribute('onclick', 'jiraEditDates(this)');
        span.setAttribute('title', '시작/종료 날짜 변경');
        jiraToast(key + ' 날짜 저장 완료');
        // Trigger board + gantt refresh so the chart visualises the new dates
        // without the user having to click Refresh manually. Same pattern as
        // jiraComplete / jiraDoComplete after a successful action.
        if (typeof _afterAction === 'function') _afterAction();
      } else {
        jiraToast(key + ' 저장 실패: ' + (d.error || 'unknown'));
        if (saveBtn) { saveBtn.disabled = false; saveBtn.textContent = '저장'; }
      }
    }).catch(() => {
      jiraToast('프록시 서버 미실행 (localhost:18923)');
      if (saveBtn) { saveBtn.disabled = false; saveBtn.textContent = '저장'; }
    });
  };

  // Gantt Today line toggle
  window.toggleGanttToday = function() {
    const g = document.getElementById('gantt-today-group');
    const btn = document.getElementById('gantt-today-toggle');
    if (!g) return;
    const visible = g.style.display !== 'none';
    g.style.display = visible ? 'none' : '';
    btn.textContent = visible ? 'Today ON' : 'Today OFF';
    localStorage.setItem('gantt-today-visible', visible ? '0' : '1');
  };
  // Restore saved state (default: visible)
  (function() {
    const saved = localStorage.getItem('gantt-today-visible');
    if (saved === '0') {
      const g = document.getElementById('gantt-today-group');
      const btn = document.getElementById('gantt-today-toggle');
      if (g) { g.style.display = 'none'; }
      if (btn) { btn.textContent = 'Today ON'; }
    }
  })();

  // ---- 계획 작성 (plan composer) --------------------------------------------
  // Big manager-facing tasks, each with 0..n subtasks, previewed through
  // POST /api/jira/plan {apply:false} and only written on an explicit second
  // click that echoes the previewed total back (the proxy refuses a mismatch).
  // The proxy's fetch shim attaches X-Proxy-Token, so no header work here.
  function _planTaskHtml(idx) {
    return `
      <div class="plan-task" data-task>
        <div class="plan-task-head">
          <span class="plan-task-no">작업 ${idx}</span>
          <input type="text" data-pf="summary" placeholder="작업 제목 (관리자가 한눈에 볼 큰 단위)">
          <input type="date" data-pf="start" title="시작일"><span class="field-dash">~</span><input type="date" data-pf="end" title="종료일">
          <button class="jira-btn" type="button" onclick="_planRemove(this, '[data-task]')" title="이 작업 삭제">✕</button>
        </div>
        <textarea rows="3" data-pf="description" placeholder="본문 — 한 줄에 하나씩 적으면 Jira 에 * 항목으로 들어갑니다"></textarea>
        <input type="text" data-pf="done_note" placeholder="완료 코멘트 (이미 끝난 작업이면 어떻게 끝났는지 — 비우면 코멘트 없음)">
        <div class="plan-subs" data-subs></div>
        <button class="jira-btn add" type="button" onclick="_planAddSub(this)">+ 부작업</button>
      </div>`;
  }
  function _planSubHtml() {
    return `
      <div class="plan-sub" data-sub>
        <div class="plan-task-head">
          <span class="plan-sub-mark">└</span>
          <input type="text" data-pf="summary" placeholder="부작업 제목">
          <input type="date" data-pf="start" title="시작일"><span class="field-dash">~</span><input type="date" data-pf="end" title="종료일">
          <button class="jira-btn" type="button" onclick="_planRemove(this, '[data-sub]')" title="이 부작업 삭제">✕</button>
        </div>
        <input type="text" data-pf="description" placeholder="부작업 설명 (선택)">
        <input type="text" data-pf="done_note" placeholder="완료 코멘트 (선택)">
      </div>`;
  }
  window._planRemove = function(btn, selector) {
    const overlay = btn.closest('.jira-modal-overlay');
    btn.closest(selector).remove();
    overlay.querySelectorAll('[data-task] .plan-task-no').forEach((n, i) => { n.textContent = '작업 ' + (i + 1); });
    _planInvalidate(overlay);
  };
  window._planAddTask = function(btn) {
    const overlay = btn.closest('.jira-modal-overlay');
    const list = overlay.querySelector('[data-plan-tasks]');
    list.insertAdjacentHTML('beforeend', _planTaskHtml(list.querySelectorAll('[data-task]').length + 1));
    _planInvalidate(overlay);
    list.lastElementChild.querySelector('[data-pf="summary"]').focus();
  };
  window._planAddSub = function(btn) {
    const subs = btn.closest('[data-task]').querySelector('[data-subs]');
    subs.insertAdjacentHTML('beforeend', _planSubHtml());
    _planInvalidate(btn.closest('.jira-modal-overlay'));
    subs.lastElementChild.querySelector('[data-pf="summary"]').focus();
  };
  // Own fields only: a task's [data-pf] lookup must not descend into its subtasks.
  function _pf(root, name) {
    const el = [...root.querySelectorAll('[data-pf="' + name + '"]')]
      .find(e => e.closest('[data-task],[data-sub]') === root);
    return el ? (el.value || '').trim() : '';
  }
  const _bullets = (text) => text.split('\\n').map(l => l.trim()).filter(Boolean)
    .map(l => '* ' + l.replace(/^[*-]\\s*/, '')).join('\\n');
  function _planCollect(overlay) {
    const epic = _val(overlay, 'epic');
    const tasks = [];
    overlay.querySelectorAll('[data-task]').forEach(t => {
      const subtasks = [];
      t.querySelectorAll('[data-sub]').forEach(sb => subtasks.push({
        summary: _pf(sb, 'summary'), description: _pf(sb, 'description'),
        start: _pf(sb, 'start'), end: _pf(sb, 'end'), done_note: _pf(sb, 'done_note')
      }));
      tasks.push({
        epic, summary: _pf(t, 'summary'), description: _bullets(_pf(t, 'description')),
        start: _pf(t, 'start'), end: _pf(t, 'end'), done_note: _pf(t, 'done_note'), subtasks
      });
    });
    return {epics: {}, tasks};
  }
  function _planInvalidate(overlay) {
    // Any edit after a preview makes it stale — register stays disabled until
    // the user previews again (the proxy also refuses a mismatched total).
    overlay.dataset.previewTotal = '';
    overlay.dataset.previewFingerprint = '';
    if (overlay.dataset.done) return;
    const reg = overlay.querySelector('[data-plan-register]');
    if (reg) { reg.disabled = true; reg.textContent = 'Jira 등록 (먼저 미리보기)'; }
  }
  function _planRenderPreview(overlay, d) {
    const box = overlay.querySelector('[data-plan-preview]');
    const p = d.preview || {tasks: 0, subtasks: 0, total: 0, notes: 0, lines: []};
    const reusedN = p.reused || 0;
    let html = `<div class="plan-preview-head">등록 예정: 작업 ${p.tasks}건 · 부작업 ${p.subtasks}건 · 합계 ${p.total}건` +
      (reusedN ? ` <span class="plan-note">신규 ${p.new} · 기존 재사용 ${reusedN}</span>` : '') +
      ` · 완료 코멘트 ${p.notes}건 <span class="hint">(새로 만드는 항목은 '할 일')</span></div>`;
    if (reusedN) html += `<div class="plan-hint">기존 항목은 다시 만들지 않고 그대로 씁니다 (본문·날짜·코멘트도 바꾸지 않음).</div>`;
    if (d.errors && d.errors.length) html += '<ul class="plan-errors">' + d.errors.map(e => '<li>' + escHtml(e) + '</li>').join('') + '</ul>';
    if (d.created) {
      html += '<ul class="plan-preview-lines">' + d.created.map(c =>
        `<li class="${c.kind === '부작업' ? 'sub' : 'task'} ${(c.key && !c.status_error) ? 'ok' : 'fail'}"><span class="plan-kind">${c.key ? escHtml(c.key) : '실패'}</span><span>${escHtml(c.summary)}</span>${c.reused ? '<span class="plan-note">기존' + (c.status_kept ? ' · 상태 유지' : '') + '</span>' : ''}${c.status ? '<span class="plan-note">' + escHtml(c.status) + '</span>' : ''}${c.error || c.status_error ? '<span class="plan-note fail">' + escHtml(c.error || c.status_error) + '</span>' : ''}</li>`
      ).join('') + '</ul>';
    } else {
      html += '<ul class="plan-preview-lines">' + (p.lines || []).map(l =>
        `<li class="${l.kind === '부작업' ? 'sub' : 'task'}${l.existing_key ? ' reused' : ''}"><span class="plan-kind">${escHtml(l.kind)}</span><span class="plan-period">${escHtml(l.start || '—')} ~ ${escHtml(l.end || '—')}</span><span>${escHtml(l.summary)}</span>${l.existing_key ? '<span class="plan-note">기존 ' + escHtml(l.existing_key) + '</span>' : ''}${l.note && !l.existing_key ? '<span class="plan-note">코멘트</span>' : ''}</li>`
      ).join('') + '</ul>';
    }
    box.innerHTML = html;
    box.hidden = false;
  }
  window.jiraPlanPreview = function(btn) {
    const overlay = btn.closest('.jira-modal-overlay');
    const plan = _planCollect(overlay);
    btn.disabled = true; btn.textContent = '검토 중...';
    fetch(API + '/api/jira/plan', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({plan, apply: false, project_key: overlay.dataset.projectKey || ''})
    }).then(r => r.json()).then(d => {
      _planRenderPreview(overlay, d);
      const reg = overlay.querySelector('[data-plan-register]');
      if (d.ok) {
        overlay.dataset.previewTotal = String(d.preview.total);
        overlay.dataset.previewFingerprint = d.preview.fingerprint || '';
        reg.disabled = false;
        reg.textContent = d.preview.reused ? ('Jira 등록 (신규 ' + d.preview.new + '건 · 기존 ' + d.preview.reused + '건)') : ('Jira 등록 (' + d.preview.total + '건)');
      } else { _planInvalidate(overlay); }
    }).catch(() => _setCreateError(overlay, '프록시 서버 미실행 (python scripts/jira_proxy.py)'))
      .finally(() => { btn.disabled = false; btn.textContent = '미리보기'; });
  };
  window.jiraPlanRegister = function(btn) {
    const overlay = btn.closest('.jira-modal-overlay');
    const total = parseInt(overlay.dataset.previewTotal || '0', 10);
    if (!total) { _setCreateError(overlay, '먼저 미리보기로 검토하세요.'); return; }
    const retry = !!overlay.dataset.done;
    const sprintId = _val(overlay, 'sprint').trim();
    const autoStatus = !!(_field(overlay, 'auto_status') || {}).checked;
    if (!confirm((retry ? '실패분만 다시 등록합니다 (이미 만들어진 항목은 재사용). ' : '') + 'Jira 에 ' + total + '건을 등록합니다' + (sprintId ? ' (스프린트 ' + sprintId + ' 포함)' : '') + (autoStatus ? '\\n종료일이 지난 항목은 종료 요청, 진행 중 기간은 진행 중으로 바로 넘깁니다.' : '') + '.\\n이 작업은 되돌릴 수 없습니다. 진행할까요?')) return;
    const plan = _planCollect(overlay);
    const idle = 'Jira 등록 (' + total + '건)';
    btn.disabled = true; btn.textContent = '등록 중...';
    fetch(API + '/api/jira/plan', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({plan, apply: true, confirm_total: total, confirm_fingerprint: overlay.dataset.previewFingerprint || '', auto_status: autoStatus, sprint_id: sprintId || null, project_key: overlay.dataset.projectKey || ''})
    }).then(r => r.json()).then(d => {
      _planRenderPreview(overlay, d);
      if (d.applied) {
        const okCount = (d.created || []).filter(c => c.key && !c.status_error).length;
        const reused = d.reused || 0;
        jiraToast(okCount + '건 반영' + (reused ? ' (기존 ' + reused + '건 재사용)' : '') + (d.failed ? ' · 실패 ' + d.failed + '건' : ''));
        // Editing is over either way: the plan content is what the run record
        // is keyed on, so the form is frozen and only the outcome is shown.
        overlay.dataset.done = '1';
        overlay.querySelectorAll('input, textarea, select, .plan-body .jira-btn, .plan-toolbar .jira-btn').forEach(el => { el.disabled = true; });
        const pv = [...overlay.querySelectorAll('.modal-actions .jira-btn')].find(b => b.textContent.trim() === '미리보기');
        if (pv) pv.disabled = true;
        if (d.failed) {
          // Same fingerprint, same run record: the retry re-sends the plan and the
          // server reuses everything that already exists, creating only the gaps.
          btn.disabled = false;
          btn.textContent = '실패분 다시 등록 (' + d.failed + '건)';
          _setCreateError(overlay, d.failed + '건이 실패했습니다. 다시 등록하면 이미 만들어진 항목은 재사용되고 실패분만 새로 만듭니다.');
        } else {
          btn.textContent = '등록됨 (' + okCount + '건)';
        }
        _afterAction();
      } else {
        _setCreateError(overlay, (d.errors || ['등록 실패']).join('\\n'));
        btn.disabled = false; btn.textContent = idle;
      }
    }).catch(() => { _setCreateError(overlay, '프록시 서버 미실행 (python scripts/jira_proxy.py)'); btn.disabled = false; btn.textContent = idle; });
  };
  window.jiraPlanImport = function(btn) {
    // Paste a draft JSON (same shape as reports/.tmp_jira_draft_*.json) to fill the form.
    const overlay = btn.closest('.jira-modal-overlay');
    const ta = overlay.querySelector('[data-plan-json]');
    if (ta.hidden) { ta.hidden = false; ta.focus(); btn.textContent = 'JSON 적용'; return; }
    let data;
    try { data = JSON.parse(ta.value); } catch (e) { _setCreateError(overlay, 'JSON 파싱 실패 — ' + e.message); return; }
    const list = overlay.querySelector('[data-plan-tasks]');
    const sel = _field(overlay, 'epic');
    const set = (root, name, v) => { const el = [...root.querySelectorAll('[data-pf="' + name + '"]')].find(e => e.closest('[data-task],[data-sub]') === root); if (el) el.value = v || ''; };
    list.innerHTML = '';
    (data.tasks || []).forEach((t, i) => {
      list.insertAdjacentHTML('beforeend', _planTaskHtml(i + 1));
      const node = list.lastElementChild;
      set(node, 'summary', t.summary); set(node, 'start', t.start); set(node, 'end', t.end);
      set(node, 'description', String(t.description || '').split('\\n').map(l => l.replace(/^\\*\\s*/, '')).join('\\n'));
      set(node, 'done_note', t.done_note);
      if (t.epic && sel) {
        if (![...sel.options].some(o => o.value === t.epic)) { const o = document.createElement('option'); o.value = t.epic; o.textContent = t.epic; sel.appendChild(o); }
        sel.value = t.epic;
      }
      const subs = node.querySelector('[data-subs]');
      (t.subtasks || []).forEach(sb => {
        subs.insertAdjacentHTML('beforeend', _planSubHtml());
        const sn = subs.lastElementChild;
        set(sn, 'summary', sb.summary); set(sn, 'description', sb.description); set(sn, 'start', sb.start); set(sn, 'end', sb.end); set(sn, 'done_note', sb.done_note);
      });
    });
    ta.hidden = true; btn.textContent = 'JSON 붙여넣기';
    const epics = new Set((data.tasks || []).map(t => t.epic).filter(Boolean));
    if (epics.size > 1) _setCreateError(overlay, '초안에 큰틀이 ' + epics.size + '개 섞여 있습니다 (' + [...epics].join(', ') + '). 이 화면은 큰틀 하나에만 등록하므로 위 선택값이 전체에 적용됩니다.');
    _planInvalidate(overlay);
  };
  window.jiraNewPlan = function(projectKey, sprintId) {
    const overlay = document.createElement('div');
    overlay.className = 'jira-modal-overlay';
    overlay.dataset.projectKey = projectKey || '';
    overlay.innerHTML = `
      <div class="jira-modal desc-modal plan-modal">
        <h4>계획 작성${projectKey ? ' — ' + escHtml(projectKey) : ''} <span class="desc-modal-key">큰 단위 작업 + 부작업 · 미리보기 후 등록</span></h4>
        <div class="plan-toolbar">
          <div class="field-group">
            <label class="field-label">상위 큰틀 (Epic)</label>
            <select data-field="epic"><option value="">(선택하세요)</option></select>
          </div>
          <div class="field-group">
            <label class="field-label">스프린트 id (선택)</label>
            <input type="text" data-field="sprint" value="${escHtml(sprintId || '')}" placeholder="예: 152">
          </div>
          <label class="plan-toggle" title="종료일이 지난 항목은 종료 요청(완료 코멘트 포함), 오늘이 기간 안이면 진행 중으로 등록 직후 전환">
            <input type="checkbox" data-field="auto_status"> 날짜 기준 상태 반영
          </label>
          <div class="plan-toolbar-btns">
            <button class="jira-btn" type="button" onclick="jiraPlanImport(this)">JSON 붙여넣기</button>
            <button class="jira-btn add" type="button" onclick="_planAddTask(this)">+ 작업</button>
          </div>
        </div>
        <textarea data-plan-json rows="6" hidden placeholder='{"tasks": [{"epic": "APPL-373", "summary": "...", "description": "* ...", "start": "2026-09-08", "end": "2026-10-15", "subtasks": [...]}]}'></textarea>
        <div class="plan-body">
          <div data-plan-tasks class="plan-tasks"></div>
          <div data-plan-preview class="plan-preview" hidden></div>
        </div>
        <div class="modal-actions">
          <button class="jira-btn" type="button" onclick="this.closest('.jira-modal-overlay').remove()">닫기</button>
          <button class="jira-btn" type="button" onclick="jiraPlanPreview(this)">미리보기</button>
          <button class="jira-btn complete" type="button" data-plan-register disabled onclick="jiraPlanRegister(this)">Jira 등록 (먼저 미리보기)</button>
        </div>
      </div>`;
    document.body.appendChild(overlay);
    _wireModalDismiss(overlay);
    overlay.addEventListener('input', () => _planInvalidate(overlay));
    overlay.querySelector('[data-plan-tasks]').insertAdjacentHTML('beforeend', _planTaskHtml(1));
    const url = API + '/api/jira/epics' + (projectKey ? ('?project=' + encodeURIComponent(projectKey)) : '');
    fetch(url).then(r => r.json()).then(d => {
      const sel = _field(overlay, 'epic'); if (!sel) return;
      (d.epics || []).forEach(e => {
        const dup = [...sel.options].find(o => o.value === e.key);
        if (dup) { dup.textContent = e.key + ' — ' + (e.summary || ''); return; }
        const o = document.createElement('option'); o.value = e.key; o.textContent = e.key + ' — ' + (e.summary || ''); sel.appendChild(o);
      });
    }).catch(() => {});
  };
})();
</script>
"""


def html_jira_suggestions_panel(suggestions: list[dict[str, Any]], panel_date: str = "") -> str:
    """Render an interactive suggestion review panel for auto-generated Jira actions.

    panel_date stamps the panel (data-date) so approve/reject can target the exact
    suggestions file the cards came from — otherwise the proxy resolves the newest file
    and a stale tab can re-fire a Jira write across the date boundary.
    """
    if not suggestions:
        return ""

    # Include 'failed' so a transient-hiccup card stays visible for retry (the approve
    # idempotency guard only blocks 'approved').
    pending = [s for s in suggestions if s.get("status") in ("pending", "failed")]
    if not pending:
        return ""

    high_count = sum(1 for s in pending if s.get("confidence") == "high")
    quality_ready_count = sum(
        1 for s in pending
        if s.get("type") == "create_task" and bool(s.get("auto_apply_eligible"))
    )
    type_icons = {
        "comment": "Comment", "complete": "Complete", "add_subtask": "+ Sub",
        "transition": "Start", "create_task": "New Task",
    }

    # Group pending by Epic (큰틀) so the review panel mirrors the Gantt/Live
    # board layout. Suggestions without an epic_key fall into a "No Epic" bucket.
    raw_groups: dict[str, dict[str, Any]] = {}
    for s in pending:
        ek = s.get("epic_key") or "_no_epic"
        if ek not in raw_groups:
            raw_groups[ek] = {"epic_summary": s.get("epic_summary", ""), "items": []}
        raw_groups[ek]["items"].append(s)

    def _epic_sort_key(item: tuple[str, dict[str, Any]]) -> tuple[int, int, str]:
        ek, g = item
        is_no_epic = 1 if ek == "_no_epic" else 0
        return (is_no_epic, -len(g["items"]), ek)

    sorted_groups = sorted(raw_groups.items(), key=_epic_sort_key)

    def _render_card(s: dict[str, Any]) -> str:
        sid = escape(s.get("id", ""))
        key = escape(s.get("task_key", ""))
        stype = s.get("type", "comment")
        is_create = stype == "create_task"
        project_key = escape(s.get("project_key", ""))
        epic_key = escape(s.get("epic_key", ""))
        dedupe_marker = escape(s.get("dedupe_marker", ""))
        proposal_revision = escape(s.get("proposal_revision", ""))
        report_required = escape(s.get("report_required", "yes"))
        display_key = key or project_key or "NEW"
        title = escape(s.get("title", ""))
        subtitle = escape(s.get("subtitle", ""))
        text = escape(s.get("suggested_text", ""))
        desc_text = escape(s.get("suggested_description", ""))
        reason = escape(s.get("reason", ""))
        conf = s.get("confidence", "medium")
        evidence_type = escape(s.get("evidence_type", ""))
        quality_score = int(s.get("quality_score") or 0)
        quality_grade = str(s.get("quality_grade") or "draft")
        quality_grade_escaped = escape(quality_grade)
        blocking_reasons = [
            escape(str(item)) for item in (s.get("blocking_reasons") or []) if str(item).strip()
        ]
        quality_eligible = bool(s.get("auto_apply_eligible")) if is_create else True
        quality_class = (
            "ready" if quality_eligible
            else "review" if quality_grade == "manual"
            else "draft"
        )
        quality_panel = ""
        if is_create:
            blocker_html = ""
            if blocking_reasons:
                blocker_html = '<ul class="quality-blockers">' + "".join(
                    f"<li>{item}</li>" for item in blocking_reasons
                ) + "</ul>"
            quality_panel = f'''
  <div class="quality-panel">
    <div class="quality-meta">
      <span><strong>근거 유형</strong> {evidence_type or '미분류'}</span>
      <span><strong>품질 등급</strong> {quality_grade_escaped}</span>
      <span><strong>자동 적용</strong> {'가능' if quality_eligible else '차단'}</span>
    </div>{blocker_html}
  </div>'''
        icon_label = type_icons.get(stype, "Action")
        collapsed = ' suggestion-collapsed' if conf == "low" else ""
        quality_blocked_class = " quality-blocked" if is_create and not quality_eligible else ""
        comment_label = (
            "부작업 제목" if stype == "add_subtask"
            else "작업 제목 (Summary)" if is_create
            else "댓글 (Comment)"
        )
        desc_label = (
            "부작업 본문 (Description)" if stype == "add_subtask"
            else "작업 설명 (Description)" if is_create
            else "설명 (Description)"
        )
        desc_hint = "" if stype in ("add_subtask", "create_task") else '<span class="hint">— 비워두면 변경 안 함</span>'
        subtitle_html = f'<div class="suggestion-subtitle">{subtitle}</div>' if subtitle else ""
        dates_html = ""
        if stype in ("add_subtask", "create_task"):
            ps = escape((s.get("start") or "") if is_create else (s.get("parent_start") or ""))
            pe = escape((s.get("end") or "") if is_create else (s.get("parent_end") or ""))
            hint = (
                "— 신규 작업 계획 일정"
                if is_create
                else "— 부모 작업 일정 미리 채움" if (ps or pe)
                else "— 비워두면 부모 작업 일정 상속"
            )
            dates_html = f'''
  <div class="suggestion-dates">
    <label class="suggestion-field-label">시작/종료일 <span class="hint">{hint}</span></label>
    <div class="suggestion-date-row">
      <input type="date" class="jira-date-input" id="start-{sid}" value="{ps}">
      <span class="jira-date-dash">~</span>
      <input type="date" class="jira-date-input" id="end-{sid}" value="{pe}">
    </div>
  </div>'''

        approve_disabled = " disabled" if is_create and not quality_eligible else ""
        approve_title = (
            ' title="품질 필수조건을 통과해야 승인할 수 있습니다"'
            if is_create and not quality_eligible else ""
        )
        approve_text = "보완 필요" if is_create and not quality_eligible else "승인"
        return f'''<div class="jira-suggestion{collapsed}{quality_blocked_class}" data-sid="{sid}" data-key="{key}" data-type="{stype}" data-project="{project_key}" data-epic="{epic_key}" data-marker="{dedupe_marker}" data-revision="{proposal_revision}" data-report-required="{report_required}" data-quality-eligible="{'true' if quality_eligible else 'false'}">
  <div class="suggestion-head">
    <span class="jira-key">{display_key}</span>
    <span class="suggestion-type {stype}">{icon_label}</span>
    <span class="confidence {conf}">{conf}</span>
    {f'<span class="quality-score {quality_class}">{quality_score}/100</span>' if is_create else ''}
    <span class="suggestion-spacer"></span>
    <strong class="suggestion-title">{title}</strong>
  </div>
  {subtitle_html}
  <div class="suggestion-reason">{reason}</div>
  {quality_panel}
  <div class="suggestion-fields">
    <div>
      <label class="suggestion-field-label" for="text-{sid}">{comment_label}</label>
      <textarea class="suggestion-text" id="text-{sid}">{text}</textarea>
    </div>
    <div>
      <div class="suggestion-field-head">
        <label class="suggestion-field-label" for="desc-{sid}">{desc_label}{desc_hint}</label>
        <span class="suggestion-desc-tools">
          <button type="button" class="jira-btn suggestion-edit-toggle" onclick="suggToggleDesc('{sid}')">원문 편집</button>
          <button type="button" class="jira-btn suggestion-expand" onclick="suggExpandDesc('{sid}')">크게 보기</button>
        </span>
      </div>
      <div class="desc-preview suggestion-preview" id="descpv-{sid}"></div>
      <textarea class="suggestion-description" id="desc-{sid}" hidden>{desc_text}</textarea>
    </div>
  </div>{dates_html}
  <div class="suggestion-actions">
    <button class="jira-btn approve" onclick="suggApprove('{sid}')"{approve_disabled}{approve_title}>{approve_text}</button>
    <button class="jira-btn reject" onclick="suggReject('{sid}')">거절</button>
  </div>
</div>'''

    rows: list[str] = []
    for epic_key, group in sorted_groups:
        items = group["items"]
        low_in_group = sum(1 for s in items if s.get("confidence") == "low")
        low_pill = f'<span class="epic-low-pill">{low_in_group} 낮음</span>' if low_in_group else ''
        if epic_key == "_no_epic":
            rows.append(
                '<div class="epic-group no-epic suggestion-epic"><div class="epic-header">'
                '<span class="epic-key">No Epic</span>'
                '<span class="epic-summary">큰틀(Epic) 미연결</span>'
                f'<span class="epic-count">{len(items)}건</span>{low_pill}'
                '</div>'
            )
        else:
            es_html = escape(group["epic_summary"]) if group["epic_summary"] else escape(epic_key)
            rows.append(
                '<div class="epic-group suggestion-epic"><div class="epic-header">'
                f'<span class="epic-key">{escape(epic_key)}</span>'
                f'<span class="epic-summary">{es_html}</span>'
                f'<span class="epic-count">{len(items)}건</span>{low_pill}'
                '</div>'
            )
        for s in items:
            rows.append(_render_card(s))
        rows.append('</div>')

    low_count = sum(1 for s in pending if s.get("confidence") == "low")
    toggle = ""
    if low_count:
        toggle = f'<button class="suggestion-toggle" onclick="suggToggleLow()">낮은 확신 {low_count}건 더 보기</button>'

    return f'''
<div class="jira-suggestions" id="jira-suggestions-panel" data-date="{escape(panel_date)}">
  <div class="jira-suggestions-header">
    <div>
      <h3>Jira 제안 리뷰</h3>
      <span class="sprint-meta">{len(pending)}건 대기 &middot; {quality_ready_count}건 품질 통과 &middot; {high_count}건 높은 확신</span>
    </div>
    <div class="jira-board-actions">
      <button class="jira-btn approve" onclick="suggBatchApprove()">품질 통과 전체 승인</button>
      <button class="jira-btn" id="sugg-refresh-btn" onclick="suggRefresh()">Refresh</button>
    </div>
  </div>
  <div id="jira-suggestions-body">{"".join(rows)}</div>
  {toggle}
</div>
'''


REGENERATE_BAR_HTML = """
<div class="regen-bar" id="regen-bar">
  <span class="regen-label">리포트 재생성</span>
  <span class="regen-help">멀티 프로젝트 리포트(대시보드/제안/Jira 상태)를 새로 만듭니다. 평소 5–15분 정도 걸려요.</span>
  <button class="regen-btn ghost" id="proxy-restart-btn" onclick="proxyRestart()" title="jira_proxy 코드 변경을 새 프로세스로 반영">프록시 재시작</button>
  <button class="regen-btn" id="regen-btn" onclick="regenStart()">재생성 시작</button>
  <div class="regen-progress" id="regen-progress"><div class="regen-progress-fill"></div></div>
  <div class="regen-status" id="regen-status"></div>
</div>
"""

REGENERATE_SCRIPT = """
<script>
(function() {
  const API = (location.port === '18923') ? location.origin : 'http://localhost:18923';
  const POLL_MS = 4000;
  // Track which finished-run we have already shown toast/reload for, keyed by
  // started_at — without this, a completed lock file makes every page open
  // toast + reload in an infinite cycle.
  const SEEN_KEY = 'regen-seen-started-at';
  let pollTimer = null;

  function fmtElapsed(s) {
    s = Math.max(0, Math.floor(s || 0));
    const m = Math.floor(s / 60);
    const r = s % 60;
    return m > 0 ? `${m}분 ${r}초` : `${r}초`;
  }

  function setUi(state) {
    const btn = document.getElementById('regen-btn');
    const bar = document.getElementById('regen-progress');
    const status = document.getElementById('regen-status');
    if (!btn || !bar || !status) return;
    if (state.running) {
      btn.disabled = true;
      btn.textContent = '생성 중…';
      bar.classList.add('active');
      status.textContent = `진행 중 · 경과 ${fmtElapsed(state.elapsed_s)} · pid ${state.pid || '?'}`;
    } else {
      btn.disabled = false;
      btn.textContent = '재생성 시작';
      bar.classList.remove('active');
      const seenAt = localStorage.getItem(SEEN_KEY);
      const thisRun = String(state.started_at || '');
      // Only show finished status for runs the user actually initiated this
      // session (or hasn't yet acknowledged). Older completed runs render blank.
      if (thisRun && thisRun === seenAt && state.exit_code !== undefined && state.exit_code !== null) {
        const ok = state.exit_code === 0;
        status.textContent = (ok ? '✓ 완료' : '✗ 실패') +
          ` · 소요 ${fmtElapsed(state.elapsed_s)} · exit ${state.exit_code}`;
      } else {
        status.textContent = '';
      }
    }
  }

  // A finished regeneration reloads the page to show the new data, but never
  // while a dialog is open: 크게 보기 can hold several minutes of unsaved
  // Description edits, and a silent reload would discard them. Wait it out.
  function reloadWhenIdle() {
    const editorOpen = () => !!document.querySelector('.jira-modal-overlay');
    if (!editorOpen()) {
      setTimeout(() => location.reload(), 1500);
      return;
    }
    const status = document.getElementById('regen-status');
    if (status) status.textContent = '✓ 완료 — 편집 창을 닫으면 새로고침됩니다';
    const timer = setInterval(() => {
      if (editorOpen()) return;
      clearInterval(timer);
      location.reload();
    }, 1000);
  }

  function poll() {
    fetch(API + '/api/regenerate/status')
      .then(r => r.json())
      .then(state => {
        setUi(state);
        if (state.running) {
          pollTimer = setTimeout(poll, POLL_MS);
          return;
        }
        if (state.exit_code === undefined || state.exit_code === null) return;
        // Has the user already seen this finished run? Only act once.
        const seenAt = localStorage.getItem(SEEN_KEY);
        const thisRun = String(state.started_at || '');
        if (!thisRun || thisRun === seenAt) return;
        // First sighting of completion → ack, toast, reload
        localStorage.setItem(SEEN_KEY, thisRun);
        if (typeof jiraToast === 'function') {
          jiraToast(state.exit_code === 0 ? '리포트 재생성 완료 — 새 데이터 불러오는 중' : '재생성 실패: exit ' + state.exit_code);
        }
        // Re-render now that SEEN_KEY matches, so status shows the result
        setUi(state);
        if (state.exit_code === 0) {
          reloadWhenIdle();
        }
      })
      .catch(() => {
        const status = document.getElementById('regen-status');
        if (status) status.textContent = '프록시 연결 실패 — python scripts/jira_proxy.py';
      });
  }

  window.regenStart = function() {
    const btn = document.getElementById('regen-btn');
    if (btn) { btn.disabled = true; btn.textContent = '시작 중…'; }
    fetch(API + '/api/regenerate', {method: 'POST'})
      .then(r => r.json().then(d => ({status: r.status, body: d})))
      .then(({status, body}) => {
        if (status === 200 && body.ok) {
          if (typeof jiraToast === 'function') jiraToast('리포트 재생성 시작');
          // Clear seen-marker so when this run completes we'll show its result
          localStorage.removeItem(SEEN_KEY);
          setUi(body.state);
          if (pollTimer) clearTimeout(pollTimer);
          pollTimer = setTimeout(poll, POLL_MS);
        } else {
          const msg = (body && body.error) || '시작 실패';
          if (typeof jiraToast === 'function') jiraToast(msg);
          if (body && body.state) setUi(body.state); else setUi({running: false});
        }
      })
      .catch(() => {
        if (typeof jiraToast === 'function') jiraToast('프록시 미실행 — python scripts/jira_proxy.py');
        setUi({running: false});
      });
  };

  window.proxyRestart = function() {
    const btn = document.getElementById('proxy-restart-btn');
    if (btn) { btn.disabled = true; btn.textContent = '재시작 중…'; }
    if (typeof jiraToast === 'function') jiraToast('프록시 재시작 요청');

    // Poll /status until it answers, then re-enable the button. Used both as
    // the success path and as a fallback when the response was lost to the
    // race between writing the body and closing the socket.
    const startPoll = () => {
      const deadline = Date.now() + 15000;
      const check = () => {
        fetch(API + '/api/regenerate/status', {cache: 'no-store'})
          .then(r => r.ok ? r.json() : Promise.reject())
          .then(() => {
            if (btn) { btn.disabled = false; btn.textContent = '프록시 재시작'; }
            if (typeof jiraToast === 'function') jiraToast('프록시 재시작 완료 — 새 토큰 적용 위해 새로고침');
            // The restarted proxy has a new CSRF token; reload so the served page picks
            // it up (writes from the stale page would otherwise 403).
            setTimeout(() => location.reload(), 1200);
          })
          .catch(() => {
            if (Date.now() < deadline) {
              setTimeout(check, 500);
            } else {
              if (btn) { btn.disabled = false; btn.textContent = '프록시 재시작'; }
              if (typeof jiraToast === 'function') jiraToast('프록시 응답 없음 — 수동 확인 필요');
            }
          });
      };
      setTimeout(check, 1000);
    };

    fetch(API + '/api/proxy/restart', {method: 'POST'})
      .then(r => r.json())
      .then(body => {
        // Honest failure path: spawn explicitly failed in the parent — don't
        // mislead the user with a "restart complete" toast a second later.
        if (body && body.ok === false) {
          if (btn) { btn.disabled = false; btn.textContent = '프록시 재시작'; }
          if (typeof jiraToast === 'function') jiraToast('재시작 실패: ' + (body.error || '자식 프로세스 spawn 실패'));
          return;
        }
        startPoll();
      })
      .catch(() => {
        // Response lost to race (server closed socket mid-flight) — fall back
        // to liveness polling; if the new process binds, this still succeeds.
        startPoll();
      });
  };

  // On load, check whether a job is already running (e.g. user reopened the page)
  poll();
})();
</script>
"""


JIRA_SUGGESTIONS_SCRIPT = """
<script>
(function() {
  const API = (location.port === '18923') ? location.origin : 'http://localhost:18923';

  // HTML escape for safe interpolation into innerHTML / attributes / onclick().
  // Matches Python's html.escape(..., quote=True) behavior including single quote.
  const escHtml = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) =>
    ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

  // ── 크게 보기 (expand Description) ────────────────────────────────────────
  // The suggestions panel is rendered independently of the live board, so this
  // block keeps its own dismiss helper rather than borrowing _wireModalDismiss
  // (the portfolio dashboard can emit the panel without the board script).
  function _wireDescDismiss(overlay) {
    const escHandler = function(ev) { if (ev.key === 'Escape') overlay.remove(); };
    document.addEventListener('keydown', escHandler);
    const origRemove = overlay.remove.bind(overlay);
    overlay.remove = function() {
      document.removeEventListener('keydown', escHandler);
      origRemove();
    };
    overlay.addEventListener('click', function(ev) {
      if (ev.target === overlay) overlay.remove();
    });
  }

  // [label|url] → anchor for http(s) only; anything else stays literal text so a
  // javascript:/data: URL in an LLM-authored body can never become a live link.
  // *bold* is handled here too: a work-breakdown bullet leads with a bold step
  // title (`* *1. 제목* — 설명`), which would otherwise read as stray asterisks.
  function _wikiInline(line, host) {
    const re = /\\[([^\\]|]+)\\|([^\\]]+)\\]|\\*([^*\\n]+)\\*/g;
    let last = 0;
    let m;
    while ((m = re.exec(line)) !== null) {
      if (m.index > last) host.appendChild(document.createTextNode(line.slice(last, m.index)));
      if (m[3] !== undefined) {
        const b = document.createElement('strong');
        b.textContent = m[3];
        host.appendChild(b);
        last = re.lastIndex;
        continue;
      }
      const url = m[2].trim();
      if (/^https?:\\/\\//i.test(url)) {
        const a = document.createElement('a');
        a.href = url;
        a.target = '_blank';
        a.rel = 'noopener noreferrer';
        a.textContent = m[1];
        host.appendChild(a);
      } else {
        host.appendChild(document.createTextNode(m[1]));
      }
      last = re.lastIndex;
    }
    if (last < line.length) host.appendChild(document.createTextNode(line.slice(last)));
  }

  // Read-only render of the Jira wiki body (h2. headings, * bullets, {noformat}).
  // Built with createElement/textContent only — never innerHTML — so the preview
  // cannot be turned into an injection surface by generated content.
  function _renderWiki(src, host) {
    while (host.firstChild) host.removeChild(host.firstChild);
    const text = String(src == null ? '' : src);
    if (!text.trim()) {
      const empty = document.createElement('div');
      empty.className = 'desc-preview-empty';
      empty.textContent = '설명이 비어 있습니다.';
      host.appendChild(empty);
      return;
    }
    let list = null;
    let fence = null;
    text.split(/\\r?\\n/).forEach(function(raw) {
      const line = raw.replace(/\\s+$/, '');
      if (fence) {
        if (line.indexOf('{noformat}') !== -1) { fence = null; return; }
        fence.appendChild(document.createTextNode(line + '\\n'));
        return;
      }
      // The dedupe marker is emitted as a single-line {noformat}…{noformat}.
      const single = line.match(/^\\{noformat\\}(.*)\\{noformat\\}$/);
      if (single) {
        list = null;
        const pre = document.createElement('pre');
        pre.textContent = single[1];
        host.appendChild(pre);
        return;
      }
      if (line.trim() === '{noformat}') {
        list = null;
        fence = document.createElement('pre');
        host.appendChild(fence);
        return;
      }
      const head = line.match(/^h[1-6]\\.\\s*(.*)$/);
      if (head) {
        list = null;
        const h = document.createElement('h5');
        h.textContent = head[1];
        host.appendChild(h);
        return;
      }
      const bullet = line.match(/^\\s*[*-]\\s+(.*)$/);
      if (bullet) {
        if (!list) { list = document.createElement('ul'); host.appendChild(list); }
        const li = document.createElement('li');
        _wikiInline(bullet[1], li);
        list.appendChild(li);
        return;
      }
      if (!line.trim()) { list = null; return; }
      list = null;
      const p = document.createElement('p');
      _wikiInline(line, p);
      host.appendChild(p);
    });
  }

  window.suggExpandDesc = function(sid) {
    const source = document.getElementById('desc-' + sid);
    if (!source) return;
    const card = document.querySelector('[data-sid="' + sid + '"]');
    const labelEl = card ? card.querySelector('label[for="desc-' + sid + '"]') : null;
    const title = labelEl ? labelEl.textContent.split('—')[0].trim() : '설명 (Description)';
    const keyLabel = card ? (card.dataset.key || card.dataset.project || 'NEW') : '';

    const overlay = document.createElement('div');
    overlay.className = 'jira-modal-overlay';
    overlay.innerHTML = `
      <div class="jira-modal desc-modal">
        <h4>${escHtml(title)}<span class="desc-modal-key">${escHtml(keyLabel)}</span></h4>
        <div class="desc-modal-tabs">
          <button type="button" class="jira-btn desc-tab active" data-mode="edit">편집</button>
          <button type="button" class="jira-btn desc-tab" data-mode="preview">미리보기</button>
        </div>
        <textarea class="desc-modal-text" spellcheck="false"></textarea>
        <div class="desc-preview" hidden></div>
        <div class="modal-actions">
          <button type="button" class="jira-btn desc-cancel">취소</button>
          <button type="button" class="jira-btn approve desc-save">적용</button>
        </div>
      </div>`;
    document.body.appendChild(overlay);

    const ta = overlay.querySelector('.desc-modal-text');
    const preview = overlay.querySelector('.desc-preview');
    ta.value = source.value;

    overlay.querySelectorAll('.desc-tab').forEach(function(btn) {
      btn.addEventListener('click', function() {
        const isPreview = btn.dataset.mode === 'preview';
        overlay.querySelectorAll('.desc-tab').forEach(function(b) {
          b.classList.toggle('active', b === btn);
        });
        if (isPreview) _renderWiki(ta.value, preview);
        ta.hidden = isPreview;
        preview.hidden = !isPreview;
      });
    });

    overlay.querySelector('.desc-cancel').addEventListener('click', function() { overlay.remove(); });
    overlay.querySelector('.desc-save').addEventListener('click', function() {
      // Re-resolve by id instead of reusing `source`: suggRefresh may have rebuilt
      // the card while the modal was open, detaching the original textarea.
      const target = document.getElementById('desc-' + sid);
      if (target) target.value = ta.value;
      window.suggRenderDesc(sid);
      overlay.remove();
    });
    _wireDescDismiss(overlay);
    ta.focus();
  };

  // The card body reads as rendered wiki by default; the raw markup sits behind
  // 원문 편집. The textarea is only hidden, never detached — suggApprove and the
  // 크게 보기 modal both read its value, and a hidden field still carries one.
  window.suggRenderDesc = function(sid) {
    const ta = document.getElementById('desc-' + sid);
    const pv = document.getElementById('descpv-' + sid);
    if (ta && pv) _renderWiki(ta.value, pv);
  };

  window.suggRenderAllDesc = function(root) {
    (root || document).querySelectorAll('.suggestion-preview').forEach(function(pv) {
      const ta = document.getElementById('desc-' + pv.id.slice('descpv-'.length));
      if (ta) _renderWiki(ta.value, pv);
    });
  };

  window.suggToggleDesc = function(sid) {
    const ta = document.getElementById('desc-' + sid);
    const pv = document.getElementById('descpv-' + sid);
    if (!ta || !pv) return;
    const toEdit = ta.hidden;
    // Leaving edit mode re-renders, so the preview can never show a stale body.
    if (!toEdit) _renderWiki(ta.value, pv);
    ta.hidden = !toEdit;
    pv.hidden = toEdit;
    const card = document.querySelector('[data-sid="' + sid + '"]');
    const btn = card ? card.querySelector('.suggestion-edit-toggle') : null;
    if (btn) btn.textContent = toEdit ? '미리보기' : '원문 편집';
    if (toEdit) ta.focus();
  };

  // Recompute the Epic header (count + 낮음 pill) and "done" class after
  // approve / reject. Keeps the swimlane status truthful without waiting
  // for the auto-refresh (which can take ~1.5s).
  window._suggUpdateEpicState = function(card) {
    const wrap = card && card.closest ? card.closest('.epic-group') : null;
    if (!wrap) return;
    const all = wrap.querySelectorAll('.jira-suggestion');
    const remaining = Array.from(all).filter(c => !c.classList.contains('applied'));
    const countEl = wrap.querySelector('.epic-count');
    if (countEl) countEl.textContent = remaining.length + '건';
    const remainingLow = remaining.filter(c => {
      const conf = c.querySelector('.confidence');
      return conf && conf.classList.contains('low');
    });
    let pill = wrap.querySelector('.epic-low-pill');
    if (remainingLow.length > 0) {
      if (!pill && countEl) {
        pill = document.createElement('span');
        pill.className = 'epic-low-pill';
        countEl.insertAdjacentElement('afterend', pill);
      }
      if (pill) pill.textContent = remainingLow.length + ' 낮음';
    } else if (pill) {
      pill.remove();
    }
    if (remaining.length === 0) wrap.classList.add('epic-group-done');
  };

  window.suggApprove = function(sid) {
    const card = document.querySelector('[data-sid="' + sid + '"]');
    if (!card) return;
    const key = card.dataset.key;
    const type = card.dataset.type;
    const projectKey = card.dataset.project || '';
    const epicKey = card.dataset.epic || '';
    const dedupeMarker = card.dataset.marker || '';
    const proposalRevision = card.dataset.revision || '';
    const reportRequired = card.dataset.reportRequired || 'yes';
    const qualityEligible = card.dataset.qualityEligible !== 'false';
    const targetLabel = key || projectKey || 'NEW';
    const text = document.getElementById('text-' + sid).value;
    const descEl = document.getElementById('desc-' + sid);
    const desc = descEl ? descEl.value : '';
    if (type === 'add_subtask' && !text.trim()) {
      jiraToast(targetLabel + ' 부작업 제목이 비어 있습니다');
      return;
    }
    if (type === 'create_task' && (!projectKey.trim() || !text.trim())) {
      jiraToast(targetLabel + ' 신규 작업의 프로젝트 키와 제목은 필수입니다');
      return;
    }
    if (type === 'create_task' && !qualityEligible) {
      jiraToast(targetLabel + ' 품질 필수조건을 먼저 보완하세요');
      return;
    }
    if (!text.trim() && !desc.trim()) {
      jiraToast(targetLabel + ' 댓글 또는 설명을 입력하세요');
      return;
    }
    // add_subtask/create_task 일정은 함께 전송한다. 신규 Task는 계획 일정이
    // 필수이고, 부작업은 둘 다 비우면 백엔드가 부모 일정을 상속한다.
    let start = '', end = '';
    if (type === 'add_subtask' || type === 'create_task') {
      const sEl = document.getElementById('start-' + sid);
      const eEl = document.getElementById('end-' + sid);
      start = sEl ? (sEl.value || '') : '';
      end = eEl ? (eEl.value || '') : '';
      if (type === 'create_task' && (!start || !end)) {
        jiraToast(targetLabel + ' 신규 작업의 시작일과 종료일은 필수입니다');
        return;
      }
      if (start && end && start > end) {
        jiraToast(targetLabel + ' 시작일이 종료일보다 늦을 수 없습니다');
        return;
      }
    }
    const btn = card.querySelector('.approve');
    btn.disabled = true;
    btn.textContent = '처리 중...';

    const actionLabel = {comment:'댓글', complete:'완료처리', transition:'상태전환', add_subtask:'부작업', create_task:'신규 작업'}[type] || '액션';
    // Send the panel's date so the proxy targets the EXACT file these cards came from
    // (else it resolves the newest file → a stale tab can re-fire a Jira write).
    const _panel = document.getElementById('jira-suggestions-panel');
    const panelDate = _panel ? (_panel.dataset.date || '') : '';

    fetch(API + '/api/suggestions/' + sid + '/approve', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        task_key: key, type: type, text: text, comment: text, summary: text,
        description: desc, start: start, end: end, date: panelDate,
        project_key: projectKey, epic_key: epicKey, issue_type: 'Task',
        issuetype: 'Task', dedupe_marker: dedupeMarker,
        proposal_revision: proposalRevision,
        report_required: reportRequired
      })
    }).then(r => r.json()).then(d => {
      if (d.ok && d.status_persisted !== false) {
        card.classList.add('applied');
        btn.textContent = '완료';
        _suggUpdateEpicState(card);
        const parts = [];
        if (text.trim()) parts.push(actionLabel);
        if (desc.trim()) parts.push('설명');
        jiraToast(targetLabel + ' 승인 완료 (' + (parts.join('+') || '액션') + ')');
        _afterAction();
      } else if (d.ok && d.status_persisted === false) {
        // Jira write succeeded but the audit row wasn't found — warn so the user
        // doesn't re-click (which would double-write). Do NOT grey it.
        btn.disabled = false; btn.textContent = '승인';
        jiraToast(targetLabel + ' Jira 반영됨 but 상태 저장 실패 — 재클릭 금지(중복 방지), 새로고침 필요');
      } else {
        btn.textContent = '실패';
        const reasons = [];
        if (d.comment_ok === false) {
          reasons.push(actionLabel + (d.comment_error ? ' — ' + d.comment_error : ''));
        }
        if (d.description_ok === false) {
          reasons.push('설명' + (d.description_error ? ' — ' + d.description_error : ''));
        }
        jiraToast(targetLabel + ' 실패: ' + (reasons.join(' / ') || d.error || 'unknown'));
      }
    }).catch(() => { btn.textContent = '연결 실패'; jiraToast(key + ' 프록시 서버 미실행'); });
  };

  window.suggReject = function(sid) {
    const card = document.querySelector('[data-sid="' + sid + '"]');
    if (!card) return;
    const _panel = document.getElementById('jira-suggestions-panel');
    const panelDate = _panel ? (_panel.dataset.date || '') : '';
    fetch(API + '/api/suggestions/' + sid + '/reject', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({date: panelDate})
    }).then(r => r.json()).then(d => {
      // Only grey the card if the reject actually persisted (a row was found); else the
      // card would silently reappear after a regen.
      if (d && d.ok) {
        card.classList.add('applied');
        card.querySelector('.reject').textContent = '거절됨';
        _suggUpdateEpicState(card);
        jiraToast(card.dataset.key + ' 제안 거절');
      } else {
        jiraToast(card.dataset.key + ' 대상 제안을 찾지 못했습니다 (파일/날짜 불일치)');
      }
    }).catch(() => { jiraToast('프록시 서버 미실행 (python scripts/jira_proxy.py)'); });
  };

  window.suggBatchApprove = function() {
    // Batch actions are deliberately limited to create_task proposals.  That path is
    // protected by the durable outbox + Jira marker reconciliation; legacy comment,
    // subtask and workflow mutations remain individual-review actions until they use
    // the same exactly-once apply service.
    const cards = Array.from(document.querySelectorAll(
      '.jira-suggestion:not(.applied):not(.suggestion-collapsed)'
    )).filter(card => {
      const conf = card.querySelector('.confidence');
      const type = card.dataset.type || '';
      const qualityEligible = card.dataset.qualityEligible === 'true';
      return conf && conf.classList.contains('high') && type === 'create_task' && qualityEligible;
    });
    if (!cards.length) {
      jiraToast('일괄 승인 가능한 높은 확신의 신규 Task 제안이 없습니다');
      return;
    }
    if (!window.confirm(`검토한 ${cards.length}건을 Jira에 반영할까요?`)) return;
    cards.forEach(card => {
      const sid = card.dataset.sid;
      suggApprove(sid);
    });
  };

  window.suggRefresh = function() {
    // The portfolio panel is server-rendered & merged across projects with namespaced
    // ids; a single-file GET /api/suggestions would collapse it to ONE project and
    // rewrite ids to bare. Approvals already grey their own card (suggApprove) and
    // update the epic state, so refresh is unnecessary there — skip it.
    if (window.__JIRA_PORTFOLIO__) return;
    fetch(API + '/api/suggestions')
      .then(r => r.json())
      .then(data => {
        const panel = document.getElementById('jira-suggestions-panel');
        if (!panel) return;
        const body = document.getElementById('jira-suggestions-body');
        if (!body) return;
        const suggestions = data.suggestions || [];
        const typeIcons = {comment:'Comment', complete:'Complete', add_subtask:'+ Sub', transition:'Start', create_task:'New Task'};

        // Update header counts
        const meta = panel.querySelector('.sprint-meta');
        const highCount = suggestions.filter(s => s.confidence === 'high').length;
        const qualityReadyCount = suggestions.filter(
          s => s.type === 'create_task' && s.auto_apply_eligible === true
        ).length;
        if (meta) meta.textContent = suggestions.length + '건 대기 · ' + qualityReadyCount
          + '건 품질 통과 · ' + highCount + '건 높은 확신';

        // Group by Epic (큰틀): mirror the server-side render so refresh keeps swimlanes.
        const groups = {};
        suggestions.forEach(s => {
          const ek = s.epic_key || '_no_epic';
          if (!groups[ek]) groups[ek] = {epic_summary: s.epic_summary || '', items: []};
          groups[ek].items.push(s);
        });
        const sortedEpics = Object.keys(groups).sort((a, b) => {
          const aNo = a === '_no_epic' ? 1 : 0;
          const bNo = b === '_no_epic' ? 1 : 0;
          if (aNo !== bNo) return aNo - bNo;
          const ac = groups[a].items.length;
          const bc = groups[b].items.length;
          if (ac !== bc) return bc - ac;
          return a.localeCompare(b);
        });

        const renderCard = (s) => {
          const collapsed = s.confidence === 'low' ? ' suggestion-collapsed' : '';
          const card = document.createElement('div');
          const isSub = s.type === 'add_subtask';
          const isCreate = s.type === 'create_task';
          const qualityEligible = isCreate ? s.auto_apply_eligible === true : true;
          card.className = 'jira-suggestion' + collapsed + (isCreate && !qualityEligible ? ' quality-blocked' : '');
          // dataset uses textContent semantics under the hood — safe from XSS.
          card.dataset.sid = s.id || '';
          card.dataset.key = s.task_key || '';
          card.dataset.type = s.type || '';
          card.dataset.project = s.project_key || '';
          card.dataset.epic = s.epic_key || '';
          card.dataset.marker = s.dedupe_marker || '';
          card.dataset.revision = s.proposal_revision || '';
          card.dataset.reportRequired = s.report_required || 'yes';
          card.dataset.qualityEligible = qualityEligible ? 'true' : 'false';
          const commentLabel = isSub ? '부작업 제목' : (isCreate ? '작업 제목 (Summary)' : '댓글 (Comment)');
          const descLabel = isSub ? '부작업 본문 (Description)' : (isCreate ? '작업 설명 (Description)' : '설명 (Description)');
          const descHint = (isSub || isCreate) ? '' : '<span class="hint">— 비워두면 변경 안 함</span>';
          const subtitleHtml = s.subtitle ? `<div class="suggestion-subtitle">${escHtml(s.subtitle)}</div>` : '';
          const psv = escHtml(isCreate ? (s.start || '') : (s.parent_start || ''));
          const pev = escHtml(isCreate ? (s.end || '') : (s.parent_end || ''));
          const dateHint = isCreate ? '— 신규 작업 계획 일정' : ((s.parent_start || s.parent_end) ? '— 부모 작업 일정 미리 채움' : '— 비워두면 부모 작업 일정 상속');
          const sidEsc = escHtml(s.id || '');
          const datesHtml = (isSub || isCreate) ? `
            <div class="suggestion-dates">
              <label class="suggestion-field-label">시작/종료일 <span class="hint">${dateHint}</span></label>
              <div class="suggestion-date-row">
                <input type="date" class="jira-date-input" id="start-${sidEsc}" value="${psv}">
                <span class="jira-date-dash">~</span>
                <input type="date" class="jira-date-input" id="end-${sidEsc}" value="${pev}">
              </div>
            </div>` : '';
          const typeEsc = escHtml(s.type || '');
          const confEsc = escHtml(s.confidence || '');
          const qualityScore = Number.isFinite(Number(s.quality_score)) ? Number(s.quality_score) : 0;
          const qualityGrade = String(s.quality_grade || 'draft');
          const qualityClass = qualityEligible ? 'ready' : (qualityGrade === 'manual' ? 'review' : 'draft');
          const blockerItems = Array.isArray(s.blocking_reasons) ? s.blocking_reasons : [];
          const blockersHtml = blockerItems.length ? '<ul class="quality-blockers">'
            + blockerItems.map(reason => `<li>${escHtml(reason)}</li>`).join('') + '</ul>' : '';
          const qualityHtml = isCreate ? `
            <div class="quality-panel">
              <div class="quality-meta">
                <span><strong>근거 유형</strong> ${escHtml(s.evidence_type || '미분류')}</span>
                <span><strong>품질 등급</strong> ${escHtml(qualityGrade)}</span>
                <span><strong>자동 적용</strong> ${qualityEligible ? '가능' : '차단'}</span>
              </div>${blockersHtml}
            </div>` : '';
          const qualityBadge = isCreate
            ? `<span class="quality-score ${qualityClass}">${qualityScore}/100</span>` : '';
          const approveDisabled = isCreate && !qualityEligible ? ' disabled title="품질 필수조건을 통과해야 승인할 수 있습니다"' : '';
          const approveText = isCreate && !qualityEligible ? '보완 필요' : '승인';
          card.innerHTML = `
            <div class="suggestion-head">
              <span class="jira-key">${escHtml(s.task_key || s.project_key || 'NEW')}</span>
              <span class="suggestion-type ${typeEsc}">${escHtml(typeIcons[s.type]||'Action')}</span>
              <span class="confidence ${confEsc}">${confEsc}</span>
              ${qualityBadge}
              <span class="suggestion-spacer"></span>
              <strong class="suggestion-title">${escHtml(s.title)}</strong>
            </div>
            ${subtitleHtml}
            <div class="suggestion-reason">${escHtml(s.reason)}</div>
            ${qualityHtml}
            <div class="suggestion-fields">
              <div>
                <label class="suggestion-field-label" for="text-${sidEsc}">${commentLabel}</label>
                <textarea class="suggestion-text" id="text-${sidEsc}">${escHtml(s.suggested_text||'')}</textarea>
              </div>
              <div>
                <div class="suggestion-field-head">
                  <label class="suggestion-field-label" for="desc-${sidEsc}">${descLabel}${descHint}</label>
                  <span class="suggestion-desc-tools">
                    <button type="button" class="jira-btn suggestion-edit-toggle" onclick="suggToggleDesc('${sidEsc}')">원문 편집</button>
                    <button type="button" class="jira-btn suggestion-expand" onclick="suggExpandDesc('${sidEsc}')">크게 보기</button>
                  </span>
                </div>
                <div class="desc-preview suggestion-preview" id="descpv-${sidEsc}"></div>
                <textarea class="suggestion-description" id="desc-${sidEsc}" hidden>${escHtml(s.suggested_description||'')}</textarea>
              </div>
            </div>${datesHtml}
            <div class="suggestion-actions">
              <button class="jira-btn approve" onclick="suggApprove('${sidEsc}')"${approveDisabled}>${approveText}</button>
              <button class="jira-btn reject" onclick="suggReject('${sidEsc}')">거절</button>
            </div>`;
          return card;
        };

        // Rebuild Epic groups + cards
        body.innerHTML = '';
        sortedEpics.forEach(ek => {
          const g = groups[ek];
          const wrap = document.createElement('div');
          wrap.className = 'epic-group suggestion-epic' + (ek === '_no_epic' ? ' no-epic' : '');
          const hdr = document.createElement('div');
          hdr.className = 'epic-header';
          const isNoEpic = ek === '_no_epic';
          const summaryText = isNoEpic ? '큰틀(Epic) 미연결' : (g.epic_summary || ek);
          const keyLabel = isNoEpic ? 'No Epic' : ek;
          const lowCount = g.items.filter(s => s.confidence === 'low').length;
          const lowPillHtml = lowCount ? `<span class="epic-low-pill">${lowCount} 낮음</span>` : '';
          hdr.innerHTML = `<span class="epic-key">${escHtml(keyLabel)}</span>`
            + `<span class="epic-summary">${escHtml(summaryText)}</span>`
            + `<span class="epic-count">${g.items.length}건</span>`
            + lowPillHtml;
          wrap.appendChild(hdr);
          g.items.forEach(s => wrap.appendChild(renderCard(s)));
          body.appendChild(wrap);
        });
        // Rebuilt cards start with an empty preview node — fill them before the
        // toast, so a refresh never leaves a blank body where the text used to be.
        window.suggRenderAllDesc(body);

        jiraToast('제안 리뷰 갱신 완료 (' + suggestions.length + '건)');
      })
      .catch(() => { jiraToast('제안 갱신 실패 — 프록시 서버 확인'); });
  };

  window.suggToggleLow = function() {
    document.querySelectorAll('.suggestion-collapsed').forEach(el => {
      el.classList.remove('suggestion-collapsed');
    });
    const btn = document.querySelector('.suggestion-toggle');
    if (btn) btn.remove();
  };

  // Portfolio: hide the Refresh button — it can't safely re-fetch the merged
  // multi-project set (the GET endpoint returns a single file). The panel is complete
  // from the server render. (Single-project dashboards leave the button visible.)
  if (window.__JIRA_PORTFOLIO__) {
    var _rb = document.getElementById('sugg-refresh-btn');
    if (_rb) _rb.style.display = 'none';
  }

  // Server-rendered cards ship an empty preview node; fill them once at load.
  window.suggRenderAllDesc();
})();
</script>
"""


def html_task_board(plan_sections: dict[str, Any], result_sections: dict[str, Any]) -> str:
    task_name = escape(str(plan_sections.get("task_name") or result_sections.get("task_name") or "-"))
    task_goal = escape(str(plan_sections.get("task_goal") or "-"))
    subtasks = list(plan_sections.get("subtasks") or [])
    subtask_results = list(result_sections.get("subtask_results") or [])
    done_items = list(result_sections.get("done_items") or [])
    validations = list(plan_sections.get("validation") or result_sections.get("validation") or [])

    columns = []
    columns.append(
        f"""
<div class="task-box parent">
  <div class="task-label">Parent Task</div>
  <h4>{task_name}</h4>
  <p>{task_goal}</p>
</div>
"""
    )

    if subtasks:
        done_count = min(len(subtask_results) if subtask_results else len(done_items), len(subtasks))
        rows = []
        for idx, item in enumerate(subtasks[:6]):
            priority = "High" if idx == 0 else ("Medium" if idx < 3 else "Low")
            status = "Done" if idx < done_count else "Planned"
            dod = validations[idx % len(validations)] if validations else "Validation needed"
            rows.append(
                f"""
<li>
  <div class="subtask-row">
    <span class="check {'done' if status == 'Done' else ''}">{'✓' if status == 'Done' else '○'}</span>
    <div class="subtask-copy">
      <strong>{escape(str(item))}</strong>
      <span>Priority: {priority} / DoD: {escape(str(dod))}</span>
    </div>
    <span class="state {status.lower()}">{status}</span>
  </div>
</li>
"""
            )
        items = "".join(rows)
        columns.append(
            f"""
<div class="task-box child">
  <div class="task-label">Subtasks</div>
  <ul>{items}</ul>
</div>
"""
        )

    if subtask_results or done_items:
        result_items = subtask_results[:6] if subtask_results else done_items[:6]
        items = "".join(f"<li>{escape(str(item))}</li>" for item in result_items)
        columns.append(
            f"""
<div class="task-box result">
  <div class="task-label">Result</div>
  <ul>{items}</ul>
</div>
"""
        )

    return f"""
<div class="task-board">
  {''.join(columns)}
</div>
"""


def render_html_dashboard(today: date, cards: list[dict[str, Any]], project_configs: list[dict[str, Any]] | None = None, jira_suggestions: list[dict[str, Any]] | None = None) -> str:
    total_commits = sum(int(card["payload"].get("commit_count", 0)) for card in cards)
    total_files = sum(int(card["payload"].get("changed_file_count", 0)) for card in cards)
    total_added = sum(int((card["payload"].get("diff_summary") or {}).get("total_added", 0)) for card in cards)
    total_deleted = sum(int((card["payload"].get("diff_summary") or {}).get("total_deleted", 0)) for card in cards)
    # Build Jira live boards for projects that have jira config.
    # Dedup by (project_key, sprint_id, board_id): when multiple projects share
    # the same sprint (사내 Jira 의 단일 APPL 보드를 여러 프로젝트가 공유) the
    # board would otherwise render once per project, producing 6× duplicates.
    jira_boards_html = ""
    if project_configs:
        seen_boards: set[tuple[str, int, int]] = set()
        for pc in project_configs:
            jcfg = pc.get("jira") if isinstance(pc.get("jira"), dict) else None
            if not jcfg:
                continue
            board_key = (
                str(jcfg.get("project_key", "")),
                int(jcfg.get("sprint_id") or 0),
                int(jcfg.get("board_id") or 0),
            )
            if board_key in seen_boards:
                continue
            seen_boards.add(board_key)
            jira_boards_html += html_jira_live_board(pc)
    # Add suggestions panel below Jira board
    suggestions_html = html_jira_suggestions_panel(jira_suggestions or [], today.isoformat())
    jira_boards_html += suggestions_html
    card_html = []
    for card in cards:
        payload = card["payload"]
        sections = card.get("sections") or {}
        areas = payload.get("top_areas") or []
        commits = payload.get("recent_commits") or []
        changed_docs = payload.get("changed_docs") or []
        facets = payload.get("change_facets") or []
        primary_facets = payload.get("primary_change_facets") or []
        supporting_facets = payload.get("supporting_change_facets") or []
        diff = payload.get("diff_summary") or {}
        ai_team = sections.get("_ai_team") or {}
        ai_mode = str(sections.get("_ai_team_mode") or "fallback")
        primary_facet_html = "".join(
            f'<span class="facet-badge facet-badge-primary"><strong>{escape(str(item.get("name", "")))}</strong><em>{escape(str(item.get("reason", "")))}</em></span>'
            for item in primary_facets
        )
        supporting_facet_html = "".join(
            f'<span class="facet-badge facet-badge-support"><strong>{escape(str(item.get("name", "")))}</strong><em>{escape(str(item.get("reason", "")))}</em></span>'
            for item in supporting_facets
        )
        if not primary_facet_html and not supporting_facet_html:
            supporting_facet_html = "".join(
                f'<span class="facet-badge facet-badge-support"><strong>{escape(str(item.get("name", "")))}</strong><em>{escape(str(item.get("reason", "")))}</em></span>'
                for item in facets
            ) or '<span class="facet-badge facet-badge-support"><strong>유지보수</strong><em>추가 분류 근거가 부족해 기본 태그를 사용했습니다.</em></span>'
        ai_panel = ""
        if ai_team:
            ai_panel = f"""
  <div class="grid">
    <div class="panel">
      <h3>Gemini Structure / Quality</h3>
      <p class="mini-meta">Mode: {escape(ai_mode)}</p>
      <ul>{"".join(f"<li>{escape(str(x))}</li>" for x in (list(ai_team.get('structure') or [])[:2] + list(ai_team.get('quality') or [])[:2])) or "<li>No AI analysis</li>"}</ul>
    </div>
    <div class="panel">
      <h3>Gemini Feature / Jira</h3>
      <ul>{"".join(f"<li>{escape(str(x))}</li>" for x in (list(ai_team.get('feature') or [])[:2] + list(ai_team.get('jira_strategy') or [])[:2])) or "<li>No AI analysis</li>"}</ul>
    </div>
  </div>
"""
        tone = {
            "daily": "tone-daily",
            "plan": "tone-plan",
            "jira": "tone-jira",
            "weekly": "tone-weekly",
            "monthly": "tone-monthly",
        }.get(card["report_type"], "tone-default")
        is_jira_plan = card["report_type"] == "jira"
        board_html = ""
        if is_jira_plan:
            board_html = html_task_board(sections, sections)
        card_html.append(
            f"""
<section class="card {tone}">
  <div class="card-head">
    <div>
      <h2>{escape(card['title'])}</h2>
      <p class="meta">{escape(card['report_type']).upper()} · {escape(card['mode']).upper()} · {escape(work_type_label(str(payload.get('work_type', ''))))}</p>
    </div>
    <a class="file-link" href="{escape(card.get('html_path', card['path']).as_uri())}">Open Detail Report</a>
  </div>
  <div class="stats">
    <div><span>Commits</span><strong>{payload.get('commit_count', 0)}</strong></div>
    <div><span>Changed Files</span><strong>{payload.get('changed_file_count', 0)}</strong></div>
    <div><span>Added Lines</span><strong>{diff.get('total_added', 0)}</strong></div>
    <div><span>Deleted Lines</span><strong>{diff.get('total_deleted', 0)}</strong></div>
  </div>
  <div class="facet-group-inline">
    <div class="facet-strip">{primary_facet_html or '<span class="facet-badge facet-badge-primary"><strong>핵심 변경</strong><em>주요 변경 성격이 아직 분리되지 않았습니다.</em></span>'}</div>
    <div class="facet-strip">{supporting_facet_html or '<span class="facet-badge facet-badge-support"><strong>보조 변경 없음</strong><em>이번 리포트는 핵심 변경 중심으로 정리되었습니다.</em></span>'}</div>
  </div>
  {ai_panel}
  {board_html}
  <div class="grid">
    <div class="panel">
      <h3>Top Change Areas</h3>
      {svg_area_bars(areas[:5])}
    </div>
    <div class="panel">
      <h3>Architecture Delta</h3>
      {svg_architecture_delta(areas[:4], (payload.get("diff_summary") or {}).get("top_files") or [])}
    </div>
  </div>
  <div class="grid">
    <div class="panel">
      <h3>Recent Commits</h3>
      <ul>{"".join(f"<li><code>{escape(str(c.get('hash','')))}</code> {escape(str(c.get('subject','')))}</li>" for c in commits[:6]) or "<li>No commits</li>"}</ul>
    </div>
    <div class="panel">
      <h3>Documentation Footprint</h3>
      <ul>{"".join(f"<li><code>{escape(str(d))}</code></li>" for d in changed_docs[:6]) or "<li>No markdown docs changed</li>"}</ul>
    </div>
  </div>
</section>
"""
        )
    return f"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Startup Reports {today.isoformat()}</title>
  <style>
{DESIGN_CSS}
  </style>
</head>
  <body>
  <a href="#main-content" class="skip-link">Skip to content</a>
  <button class="theme-toggle" id="theme-toggle" onclick="toggleTheme()">Light</button>
  <div class="wrap" id="main-content">
    <header class="hero">
      <div class="hero-grid">
        <div>
          <div class="eyebrow">Executive Report View</div>
          <h1>Startup Report Dashboard</h1>
          <p>{today.isoformat()} generated reports with Git evidence, GitHub metadata, AI or fallback summaries, and presentation-ready visuals.</p>
        </div>
        <div class="hero-kpis">
          <div class="hero-kpi"><span>Total Commits</span><strong>{total_commits}</strong></div>
          <div class="hero-kpi"><span>Total Files</span><strong>{total_files}</strong></div>
          <div class="hero-kpi"><span>Added Lines</span><strong>{total_added}</strong></div>
          <div class="hero-kpi"><span>Deleted Lines</span><strong>{total_deleted}</strong></div>
        </div>
      </div>
    </header>
    {REGENERATE_BAR_HTML}
    {jira_boards_html}
    {"".join(card_html)}
  </div>
{JIRA_BOARD_SCRIPT if jira_boards_html else ""}
{JIRA_SUGGESTIONS_SCRIPT if suggestions_html else ""}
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


def make_payload(
    *,
    today: date,
    report_type: str,
    window: ReportWindow,
    repo_root: Path,
    branch: str,
    remote_url: str,
    upstream: str | None,
    sync_state: tuple[int, int] | None,
    commits: list[Commit],
    changed_files: list[str],
    uncommitted: list[str],
    profile_name: str,
) -> dict[str, Any]:
    github_meta = fetch_github_metadata(remote_url, branch, window, commits)
    jira_cfg = _project_jira_for_repo(repo_root)
    # A project may opt into commit/plan -> Jira task creation without sharing an
    # existing sprint.  In that mode (`suggest_existing: false`) we must not fetch all
    # Tasks in the Jira project and guess parents across unrelated Epics.
    jira_enabled = bool(jira_cfg) and bool(jira_cfg.get("suggest_existing", True))
    return build_context_payload(
        today=today,
        report_type=report_type,
        window=window,
        repo_root=repo_root,
        branch=branch,
        remote_url=remote_url,
        upstream=upstream,
        sync_state=sync_state,
        commits=commits,
        changed_files=changed_files,
        uncommitted=uncommitted,
        github_meta=github_meta,
        profile_name=profile_name,
        jira_enabled=jira_enabled,
    )


def build_week_window(today: date) -> ReportWindow:
    monday = today - timedelta(days=today.weekday())
    end = previous_business_day(today)
    # On Monday, end becomes previous Friday — use previous week's window
    if end < monday:
        monday = monday - timedelta(days=7)
    return ReportWindow(start=monday, end=end, label=f"{monday.isoformat()}_to_{end.isoformat()}")


def build_previous_month_window(today: date) -> ReportWindow:
    start, end = previous_month(today)
    return ReportWindow(start=start, end=end, label=start.strftime("%Y-%m"))


def default_domain_profile(repo_name: str) -> str:
    name = repo_name.lower()
    if "greencore" in name:
        return "desktop_app"
    if "autoreport" in name:
        return "reporting_automation"
    return "general_software"


def get_domain_profile(profile_name: str) -> dict[str, Any]:
    profiles = {
        "uds_quality": {
            "name": "UDS 품질 분석",
            "focus": [
                "UDS 생성 흐름",
                "품질 게이트와 validation",
                "테스트/회귀 검증",
                "소스 파싱 및 영향 분석",
            ],
        },
        "desktop_app": {
            "name": "데스크톱 애플리케이션 분석",
            "focus": [
                "기능 동작 변화",
                "UI/UX 흐름",
                "앱 구조와 배포 영향",
                "사용자 시나리오 검증",
            ],
        },
        "reporting_automation": {
            "name": "리포팅 자동화 분석",
            "focus": [
                "자동화 스케줄링",
                "리포트 생성 파이프라인",
                "HTML/Markdown 렌더링",
                "운영 안정성과 재시도",
            ],
        },
        "general_software": {
            "name": "일반 소프트웨어 분석",
            "focus": [
                "기능 변화",
                "구조 변경",
                "품질/테스트 영향",
                "작업 계획과 Jira 정리",
            ],
        },
    }
    return profiles.get(profile_name, profiles["general_software"])


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate startup daily/weekly/monthly reports.")
    parser.add_argument("--repo", default=".")
    parser.add_argument("--date", default=None, help="Reference date YYYY-MM-DD")
    parser.add_argument("--output-root", default=None, help="Optional output root directory")
    parser.add_argument("--profile", default=None, help="Optional domain profile for AI analysis")
    parser.add_argument("--ai", choices=AI_MODES, default=None,
                        help="AI 호출 정책: off(규칙만) / summary(새 커밋 있을 때만, 기본) / full")
    return parser.parse_args()


def main() -> int:
    # Load .env for Jira credentials and other config
    try:
        from dotenv import load_dotenv
        load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    except ImportError:
        pass

    args = parse_args()
    set_ai_mode(args.ai)
    repo_root = detect_repo_root(Path(args.repo).resolve())
    output_root = Path(args.output_root).resolve() if args.output_root else repo_root
    today = date.fromisoformat(args.date) if args.date else date.today()
    profile_name = str(args.profile or default_domain_profile(repo_root.name))
    branch = detect_branch(repo_root)
    remote_url = detect_remote_url(repo_root)
    upstream = detect_upstream(repo_root)
    sync_state = ahead_behind(repo_root, upstream)
    generated: list[Path] = []

    last_business_day = previous_business_day(today)
    daily_window = ReportWindow(last_business_day, last_business_day, last_business_day.isoformat())
    daily_commits = get_commits(repo_root, branch, daily_window.start, daily_window.end)
    daily_files = [path for path in get_changed_files(repo_root, branch, daily_window.start, daily_window.end) if is_relevant_path(path)]
    uncommitted = get_uncommitted(repo_root)

    base_payload = make_payload(
        today=today,
        report_type="daily",
        window=daily_window,
        repo_root=repo_root,
        branch=branch,
        remote_url=remote_url,
        upstream=upstream,
        sync_state=sync_state,
        commits=daily_commits,
        changed_files=daily_files,
        uncommitted=uncommitted,
        profile_name=profile_name,
    )

    cleanup_legacy_jira_outputs(output_root, today)

    output_specs = [
        ("daily", output_root / "reports" / "daily_brief" / f"{today.isoformat()}-daily-report.md"),
        ("plan", output_root / "reports" / "plans" / f"{today.isoformat()}-next-plan.md"),
        ("jira", output_root / "reports" / "jira" / f"{today.isoformat()}-jira-status.md"),
    ]
    dashboard_cards: list[dict[str, Any]] = []
    for report_type, path in output_specs:
        payload = dict(base_payload)
        payload["report_type"] = report_type
        text, mode, sections = generate_document(report_type, payload)
        write_text(path, text)
        html_path = path.with_suffix(".html")
        write_text(html_path, render_detail_html(report_type, sections, payload, mode, path))
        generated.append(path)
        generated.append(html_path)
        dashboard_cards.append({"report_type": report_type, "title": text.splitlines()[0].lstrip("# ").strip(), "path": path, "html_path": html_path, "payload": payload, "mode": mode, "sections": sections})

    if should_generate_weekly(today):
        week_window = build_week_window(today)
        weekly_dir = output_root / "reports" / "weekly_brief"
        monday = today - timedelta(days=today.weekday())
        week_already_exists = any(
            weekly_dir.glob(f"{(monday + timedelta(days=d)).isoformat()}-weekly-report.md")
            for d in range(7)
        ) if weekly_dir.exists() else False
        if not week_already_exists:
            weekly_commits = get_commits(repo_root, branch, week_window.start, week_window.end)
            weekly_files = [path for path in get_changed_files(repo_root, branch, week_window.start, week_window.end) if is_relevant_path(path)]
            weekly_payload = make_payload(
                today=today,
                report_type="weekly",
                window=week_window,
                repo_root=repo_root,
                branch=branch,
                remote_url=remote_url,
                upstream=upstream,
                sync_state=sync_state,
                commits=weekly_commits,
                changed_files=weekly_files,
                uncommitted=uncommitted,
                profile_name=profile_name,
            )
            weekly_path = output_root / "reports" / "weekly_brief" / f"{today.isoformat()}-weekly-report.md"
            weekly_text, weekly_mode, weekly_sections = generate_document("weekly", weekly_payload)
            write_text(weekly_path, weekly_text)
            weekly_html_path = weekly_path.with_suffix(".html")
            write_text(weekly_html_path, render_detail_html("weekly", weekly_sections, weekly_payload, weekly_mode, weekly_path))
            generated.append(weekly_path)
            generated.append(weekly_html_path)
            dashboard_cards.append({"report_type": "weekly", "title": weekly_text.splitlines()[0].lstrip("# ").strip(), "path": weekly_path, "html_path": weekly_html_path, "payload": weekly_payload, "mode": weekly_mode, "sections": weekly_sections})

    if should_generate_monthly(today):
        month_window = build_previous_month_window(today)
        monthly_path = output_root / "reports" / "monthly_brief" / f"{month_window.label}-monthly-report.md"
        if not monthly_path.exists():
            monthly_commits = get_commits(repo_root, branch, month_window.start, month_window.end)
            monthly_files = [path for path in get_changed_files(repo_root, branch, month_window.start, month_window.end) if is_relevant_path(path)]
            monthly_payload = make_payload(
                today=today,
                report_type="monthly",
                window=month_window,
                repo_root=repo_root,
                branch=branch,
                remote_url=remote_url,
                upstream=upstream,
                sync_state=sync_state,
                commits=monthly_commits,
                changed_files=monthly_files,
                uncommitted=uncommitted,
                profile_name=profile_name,
            )
            monthly_text, monthly_mode, monthly_sections = generate_document("monthly", monthly_payload)
            write_text(monthly_path, monthly_text)
            monthly_html_path = monthly_path.with_suffix(".html")
            write_text(monthly_html_path, render_detail_html("monthly", monthly_sections, monthly_payload, monthly_mode, monthly_path))
            generated.append(monthly_path)
            generated.append(monthly_html_path)
            dashboard_cards.append({"report_type": "monthly", "title": monthly_text.splitlines()[0].lstrip("# ").strip(), "path": monthly_path, "html_path": monthly_html_path, "payload": monthly_payload, "mode": monthly_mode, "sections": monthly_sections})

    # Auto-start Jira proxy server if not running
    try:
        import urllib.request
        urllib.request.urlopen("http://localhost:18923/api/sprint/tasks", timeout=2)
    except Exception:
        try:
            import subprocess
            proxy_script = Path(__file__).resolve().parent / "jira_proxy.py"
            if proxy_script.exists():
                subprocess.Popen(
                    [sys.executable, str(proxy_script)],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                print("Started jira_proxy.py (http://localhost:18923)")
        except Exception:
            pass

    # Load project configs for Jira board integration
    _project_configs = []
    try:
        _sp_path = Path(__file__).resolve().parent / "startup_projects.json"
        if _sp_path.exists():
            with open(_sp_path, encoding="utf-8") as _f:
                _project_configs = json.load(_f).get("projects", [])
    except Exception:
        pass

    # Generate Jira suggestions from matched tasks + the ACTUAL plan report. Keep the
    # Jira status sections separate: feeding only the Jira card here meant the planning
    # module never saw priority_actions/mid_term_actions/risks from the plan document.
    _jira_suggestions: list[dict[str, Any]] = []
    _plan_sections = next(
        (dict(card.get("sections") or {}) for card in dashboard_cards
         if card.get("report_type") == "plan"),
        {},
    )
    for card in dashboard_cards:
        if card["report_type"] == "jira":
            _jira_suggestions = generate_jira_suggestions(
                card["payload"],
                {
                    "plan": _plan_sections,
                    "jira": dict(card.get("sections") or {}),
                },
            )
            if _jira_suggestions:
                sugg_path = output_root / "reports" / "jira" / f"{today.isoformat()}-jira-suggestions.json"
                # Preserve approve/reject status across a regen so applied cards don't
                # resurface as pending (which would let a second approve double-write Jira).
                _jira_suggestions = merge_suggestion_status(_jira_suggestions, sugg_path)
                write_text_atomic(sugg_path, json.dumps(
                    {"date": today.isoformat(), "suggestions": _jira_suggestions},
                    ensure_ascii=False, indent=2,
                ))
                generated.append(sugg_path)
            break

    dashboard_path = output_root / "reports" / "dashboard" / f"{today.isoformat()}-startup-dashboard.html"
    write_text(dashboard_path, render_html_dashboard(today, dashboard_cards, _project_configs, _jira_suggestions))
    generated.append(dashboard_path)

    print("Generated reports:")
    for path in generated:
        print(path)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # pragma: no cover
        print(f"Failed to generate periodic reports: {exc}", file=sys.stderr)
        raise SystemExit(1)
