"""Lightweight local API server that proxies Jira operations for the HTML dashboard.

Usage:
    python scripts/jira_proxy.py

Listens on http://localhost:18923
"""
from __future__ import annotations

import json
import os
import re
import secrets
import socket
import subprocess
import sys
import time
from datetime import date
from glob import glob
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse, parse_qs
try:
    import quiet_subprocess  # Windows: git·cmd 실행 때 검은 창이 뜨지 않게
except ImportError:
    from scripts import quiet_subprocess
quiet_subprocess.install()

# Allow importing workflow module from project root
REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from dotenv import load_dotenv
load_dotenv(REPO_ROOT / ".env")

from workflow.jira_apply import (
    InvalidCreateTaskProposal,
    JiraApplyBlocked,
    JiraApplyFailed,
    JiraApplyService,
    JiraApplyUncertain,
    proposal_revision,
)
from workflow.jira_outbox import JiraOutbox
from workflow.jira_plan_register import (
    PlanRunStore, apply_status_by_dates, create_subtask, describe_plan, probe_existing, register_plan,
    validate_plan,
)
from workflow.task_provider import get_task_provider
from scripts import hub_routes

PORT = 18923
PROJECT_KEY_DEFAULT = "APPL"
provider = get_task_provider({"jira": {"project_key": "APPL", "sprint_id": 152}})


def _get_jira_apply_service() -> JiraApplyService:
    """Build the create-only service from the current provider and repo root.

    Constructing it per request reloads the durable outbox and converts a
    process-crash ``in_flight`` record to ``uncertain`` before any Jira retry.
    """

    return JiraApplyService(
        provider,
        JiraOutbox(REPO_ROOT / "reports" / "jira_outbox.json"),
    )

# CSRF defense: every POST here performs an irreversible REAL Jira write (signed by the
# user's PAT). The server is reachable by any page the user visits (localhost bind does
# not stop the browser delivering the request), so a per-process token gates writes. The
# proxy injects it into the dashboard HTML it serves; a cross-origin attacker page cannot
# read it, so a drive-by fetch is rejected. Regenerated each start → reload the page (no
# dashboard regeneration) to pick up a new token after a restart.
PROXY_TOKEN = secrets.token_urlsafe(24)


def _csrf_inject_script() -> str:
    """A <script> that exposes the per-process token and wraps fetch() to attach it to
    every POST automatically (so individual call sites don't each need editing)."""
    return (
        "<script>window.__PROXY_TOKEN__=" + json.dumps(PROXY_TOKEN) + ";"
        "(function(){var _f=window.fetch;window.fetch=function(u,o){o=o||{};"
        'if(String(o.method||"GET").toUpperCase()==="POST"){'
        'o.headers=Object.assign({},o.headers||{},{"X-Proxy-Token":window.__PROXY_TOKEN__||""});}'
        "return _f.call(this,u,o);};})();</script>"
    )

# --- Report regeneration state ---------------------------------------------
# A single in-flight regeneration is tracked via a lock file. The file is
# created when a job starts and updated/removed when it finishes.
REGEN_LOCK = REPO_ROOT / "reports" / ".regenerate.lock"
REGEN_LOG = REPO_ROOT / "reports" / ".regenerate.log"
REGEN_SCRIPT = REPO_ROOT / "scripts" / "generate_multi_project_reports.py"


def _regen_read_state() -> dict:
    """Return current regeneration state {running, started_at, elapsed_s, exit_code, ...}.

    If the recorded PID has died but no `exit_code` was recorded (e.g. proxy was
    restarted mid-job, so the watcher thread never ran), synthesize exit_code=-1
    so the UI can show "✗ 실패 (인터럽트)" instead of an empty completion state.
    """
    if not REGEN_LOCK.exists():
        return {"running": False}
    try:
        state = json.loads(REGEN_LOCK.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"running": False}
    pid = state.get("pid")
    started_at = state.get("started_at", 0)
    if not pid:
        return {"running": False}
    alive = _pid_alive(int(pid))
    if not alive:
        exit_code = state.get("exit_code")
        finished_at = state.get("finished_at")
        if exit_code is None:
            # Watcher never recorded the exit (proxy restart mid-job). Mark as
            # interrupted so the UI shows a real status rather than "running".
            exit_code = -1
            finished_at = finished_at or time.time()
        return {
            "running": False,
            "started_at": started_at,
            "finished_at": finished_at,
            "elapsed_s": (finished_at or time.time()) - started_at,
            "exit_code": exit_code,
            "log_tail": _read_log_tail(),
        }
    return {
        "running": True,
        "pid": pid,
        "started_at": started_at,
        "elapsed_s": time.time() - started_at,
    }


def _pid_alive(pid: int) -> bool:
    if os.name == "nt":
        try:
            out = subprocess.check_output(
                ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                stderr=subprocess.DEVNULL, text=True, timeout=5)
            return str(pid) in out
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except Exception:
        return False


def _read_log_tail(max_lines: int = 20) -> str:
    if not REGEN_LOG.exists():
        return ""
    try:
        lines = REGEN_LOG.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(lines[-max_lines:])
    except OSError:
        return ""


def _regen_start() -> tuple[bool, str, dict]:
    """Spawn the multi-project regeneration as a detached subprocess.

    Returns (started, error_message, state_after_attempt).
    Idempotent: if a job is already running, returns (False, reason, state).
    """
    state = _regen_read_state()
    if state.get("running"):
        return False, "이미 재생성 작업이 진행 중입니다", state
    REGEN_LOCK.parent.mkdir(parents=True, exist_ok=True)
    # Truncate previous log
    REGEN_LOG.write_text("", encoding="utf-8")
    log_handle = open(REGEN_LOG, "ab")
    try:
        # Detached: don't tie child's lifetime to this proxy.
        # `-u` makes Python unbuffered so log_tail reflects real-time progress.
        creationflags = 0
        if os.name == "nt":
            creationflags = subprocess.CREATE_NEW_PROCESS_GROUP | 0x00000008  # DETACHED_PROCESS
        proc = subprocess.Popen(
            [sys.executable, "-u", str(REGEN_SCRIPT)],
            cwd=str(REPO_ROOT),
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            creationflags=creationflags,
            close_fds=True,
        )
    except Exception as e:
        log_handle.close()
        return False, f"프로세스 시작 실패: {e}", {"running": False}

    started_at = time.time()
    # Write lock FIRST, then start the watcher. If watcher fires before the
    # main thread writes the lock, the watcher's exit_code update could be
    # lost when this thread overwrites it.
    REGEN_LOCK.write_text(json.dumps({
        "pid": proc.pid,
        "started_at": started_at,
    }), encoding="utf-8")

    import threading
    def _watch():
        rc = proc.wait()
        try:
            cur = json.loads(REGEN_LOCK.read_text(encoding="utf-8"))
        except Exception:
            cur = {"pid": proc.pid, "started_at": started_at}
        cur["exit_code"] = rc
        cur["finished_at"] = time.time()
        try:
            REGEN_LOCK.write_text(json.dumps(cur), encoding="utf-8")
        except OSError:
            pass
        try:
            log_handle.close()
        except Exception:
            pass
    threading.Thread(target=_watch, daemon=True).start()

    return True, "", {"running": True, "pid": proc.pid, "started_at": started_at, "elapsed_s": 0}


def _find_latest_dashboard() -> Path | None:
    """Find the most recent startup dashboard HTML.

    Sort by file basename (date in name) rather than full path so a legacy
    fallback location with newer-named files doesn't shadow the primary one.
    """
    patterns = [
        str(REPO_ROOT / "reports" / "projects" / "*" / "reports" / "dashboard" / "*-startup-dashboard.html"),
        str(Path("D:/Project/devops/Release_claude/reports/dashboard/*-startup-dashboard.html")),
    ]
    files = []
    for p in patterns:
        files.extend(glob(p))
    # Sort by (basename, path) reverse — newest date wins; primary path wins ties
    files.sort(key=lambda fp: (Path(fp).name, fp), reverse=True)
    return Path(files[0]) if files else None


def _find_suggestions_file(target_date: str | None = None) -> Path | None:
    """Find the most recent suggestions JSON file."""
    pattern = str(REPO_ROOT / "reports" / "projects" / "*" / "reports" / "jira" / "*-jira-suggestions.json")
    # Also check project-level output roots
    pattern2 = str(Path("D:/Project/devops/Release_claude/reports/jira/*-jira-suggestions.json"))
    files = sorted(glob(pattern) + glob(pattern2),
                   key=lambda fp: (Path(fp).name, fp), reverse=True)
    if target_date:
        for f in files:
            if target_date in f:
                return Path(f)
        return None
    return Path(files[0]) if files else None


def _find_project_suggestions_file(project: str, target_date: str | None = None) -> Path | None:
    """Resolve a SPECIFIC project's suggestions file. Portfolio cards carry a namespaced
    id '{project}-{stableid}', so an approve must update THAT project's file — not the
    newest file across all projects (the single-most-recent scan could flip an unrelated
    card on another project / another day). Falls back to the global scan when project
    is empty (single-project dashboard, bare id)."""
    if not project:
        return _find_suggestions_file(target_date)
    dirs = [REPO_ROOT / "reports" / "projects" / project / "reports" / "jira"]
    if project == "Release_claude":  # output-root variant (mirrors _find_suggestions_file)
        dirs.append(Path("D:/Project/devops/Release_claude/reports/jira"))
    files: list[str] = []
    for d in dirs:
        files.extend(glob(str(d / "*-jira-suggestions.json")))
    files.sort(key=lambda fp: (Path(fp).name, fp), reverse=True)
    if target_date:
        for f in files:
            if target_date in f:
                return Path(f)
        return None
    return Path(files[0]) if files else None


def _read_suggestions_path(path: Path | None) -> dict:
    """Load a specific suggestions file (vs _load_suggestions which globs for newest)."""
    if not path or not path.exists():
        return {"date": "", "suggestions": []}
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError) as exc:
        print(f"[jira_proxy] read failed for {path}: {exc!r}", file=sys.stderr)
        return {"date": "", "suggestions": []}


def _split_namespaced_id(sid: str) -> tuple[str, str]:
    """Portfolio ids are '{project}-{stableid}'; stable ids are 's'+hex (no '-'), so the
    last '-' cleanly separates project from raw id. A bare id (no '-') → project=''."""
    # New create-task proposal ids contain a dash themselves (``jtp-...``).
    # Preserve that raw id when the portfolio prepends a project namespace.
    if sid.startswith("jtp-"):
        return "", sid
    proposal_separator = sid.rfind("-jtp-")
    if proposal_separator > 0:
        return sid[:proposal_separator], sid[proposal_separator + 1:]
    if "-" in sid:
        project, _, raw = sid.rpartition("-")
        return project, raw
    return "", sid


def _valid_jira_key(k: str) -> bool:
    """A real Jira issue key (PROJ-123). The /api/issue/{key}/* handlers take key raw
    from the URL and interpolate it into the REST path, so reject malformed / empty /
    traversal values up front."""
    return bool(re.fullmatch(r"[A-Z][A-Z0-9]+-[0-9]+", k or ""))


def _load_suggestions(target_date: str | None = None) -> tuple[Path | None, dict]:
    path = _find_suggestions_file(target_date)
    if not path or not path.exists():
        return None, {"date": "", "suggestions": []}
    try:
        with open(path, encoding="utf-8") as f:
            return path, json.load(f)
    except (json.JSONDecodeError, OSError) as exc:
        # Don't silently pretend the sprint is empty: a torn/partial read (the file is
        # written non-atomically by the regenerator) would otherwise show "0 제안" and an
        # approve could write the empty dict back, wiping every pending suggestion.
        print(f"[jira_proxy] _load_suggestions failed for {path}: {exc!r}", file=sys.stderr)
        return path, {"date": "", "suggestions": []}


def _save_suggestions(path: Path, data: dict):
    # Atomic write (temp + os.replace) so a concurrent reader never sees a partial file
    # and a crash mid-write can't truncate the existing suggestions.
    import tempfile
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _last_error() -> str:
    """Read the most recent provider error message (empty string if none)."""
    return getattr(provider, "last_error", "") or ""


def _approval_source_mismatch(stored: dict, submitted: dict) -> str:
    """Reject identity changes while allowing optional legacy fields to be absent.

    The browser may edit presentation text, but it cannot reinterpret a stored
    suggestion as a different Jira action or point it at a different issue.
    Callers must use the returned stored values after this check.
    """

    fields = ["type", "task_key"]
    if str(stored.get("type") or "").strip() == "create_task":
        fields.extend(("project_key", "epic_key", "dedupe_marker"))
    for field in fields:
        if field not in submitted:
            return f"submitted approval is missing immutable field {field!r}"
        expected = str(stored.get(field) or "").strip()
        actual = str(submitted.get(field) or "").strip()
        if actual != expected:
            return (
                f"submitted {field} does not match the stored suggestion "
                f"({actual!r} != {expected!r})"
            )
    return ""


def _reviewed_create_task_proposal(stored: dict, submitted: dict) -> dict:
    """Merge validated editable values into a server-owned proposal copy."""

    required = ("text", "description", "start", "end", "report_required")
    missing = [field for field in required if field not in submitted]
    if missing:
        raise ValueError(
            "approval is missing reviewed fields; reload the dashboard: "
            + ", ".join(missing)
        )
    summary = str(submitted.get("text") or "").strip()
    description = str(submitted.get("description") or "")
    start = str(submitted.get("start") or "").strip()
    end = str(submitted.get("end") or "").strip()
    report_required = str(submitted.get("report_required") or "").strip().lower()
    if not summary:
        raise ValueError("create_task summary is required")
    if not start or not end or not _is_valid_date(start) or not _is_valid_date(end):
        raise ValueError("create_task start and end must use YYYY-MM-DD")
    if start > end:
        raise ValueError("create_task start cannot be after end")
    if report_required not in ("yes", "no"):
        raise ValueError("create_task report_required must be yes or no")
    reviewed = dict(stored)
    reviewed.update(
        suggested_text=summary,
        suggested_description=description,
        start=start,
        end=end,
        report_required=report_required,
    )
    return reviewed


def _is_valid_date(s: str) -> bool:
    """True if `s` is empty (means clear/skip) or a YYYY-MM-DD ISO date."""
    if not s:
        return True
    if len(s) != 10 or s[4] != "-" or s[7] != "-":
        return False
    try:
        date.fromisoformat(s)
        return True
    except ValueError:
        return False


def _json_response(handler: BaseHTTPRequestHandler, data: dict, status: int = 200):
    body = json.dumps(data, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Access-Control-Allow-Origin", "*")
    handler.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
    handler.send_header("Access-Control-Allow-Headers", "Content-Type")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _read_body(handler: BaseHTTPRequestHandler) -> dict:
    length = int(handler.headers.get("Content-Length", 0))
    if length == 0:
        return {}
    raw = handler.rfile.read(length)
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        print(f"[jira-proxy] bad request body: {e}")
        return {}


def _trusted_extension_origin(handler: BaseHTTPRequestHandler) -> bool:
    """Chrome/Edge 확장의 service worker 요청은 Origin 이 chrome-extension://<id> 로 온다.

    웹 페이지는 이 Origin 을 위조할 수 없으므로 CSRF 토큰 대신 허용한다.
    AUTOREPORT_EXTENSION_IDS(쉼표 구분)가 있으면 그 확장 ID 만 허용한다.
    """
    origin = (handler.headers.get("Origin") or "").strip()
    if not origin.startswith("chrome-extension://"):
        return False
    allowed = [x.strip() for x in os.environ.get("AUTOREPORT_EXTENSION_IDS", "").split(",") if x.strip()]
    return not allowed or origin.split("://", 1)[1].strip("/") in allowed


def _portal_suggestions() -> list[dict]:
    """옛 리포트 생성기의 Jira 제안은 더 만들지 않으므로 폰 포털에도 보내지 않는다 (남은 것은 포털에서 정리된다)."""
    return []


def _legacy_portal_suggestions() -> list[dict]:
    """Pending Jira suggestions across projects for the phone portal (newest file per project)."""
    projects = {p.name for p in (REPO_ROOT / "reports" / "projects").glob("*") if p.is_dir()}
    projects.add("Release_claude")
    entries: list[dict] = []
    for project in sorted(projects):
        path = _find_project_suggestions_file(project)
        if not path:
            continue
        data = _read_suggestions_path(path)
        for suggestion in data.get("suggestions", []) or []:
            if suggestion.get("status") in ("pending", "failed") and suggestion.get("id"):
                entries.append({"nsid": f"{project}-{suggestion['id']}", "project": project,
                                "date": str(data.get("date") or ""), "record": suggestion})
    return entries


def _portal_local_post(path: str, body: dict) -> tuple[int, dict]:
    """Call this proxy's own approve/reject route so phone approvals reuse every server-side check."""
    import urllib.error
    import urllib.request

    request = urllib.request.Request(
        f"http://127.0.0.1:{PORT}{path}",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Proxy-Token": PROXY_TOKEN},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            return response.status, json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read().decode("utf-8") or "{}")
        except Exception:
            return exc.code, {}


def _hub_ctx() -> "hub_routes.HubContext":
    return hub_routes.HubContext(
        json_response=_json_response,
        csrf_script=_csrf_inject_script,
        provider_getter=lambda: provider,
        suggestions_loader=_load_suggestions,
        last_error=_last_error,
    )


class ProxyHandler(BaseHTTPRequestHandler):

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        if hub_routes.handle_get(self, parsed, _hub_ctx()):
            return
        if parsed.path == "/api/sprint/tasks":
            qs = parse_qs(parsed.query)
            sprint_id = qs.get("sprint_id", [None])[0]
            p = provider
            if sprint_id is not None and not re.fullmatch(r"[0-9]+", sprint_id):
                _json_response(self, {"error": "sprint_id must be numeric"}, 400)
                return
            # Snapshot/restore the shared singleton's sprint_id instead of permanently
            # mutating it from a query string (the raw value was interpolated into the
            # Jira REST path → cross-request state leak + path injection). int() also
            # fixes the str/int drift vs the module default.
            old_sid = getattr(p, "sprint_id", None)
            try:
                if sprint_id and hasattr(p, "sprint_id"):
                    p.sprint_id = int(sprint_id)
                tasks = p.get_tasks()
            finally:
                if hasattr(p, "sprint_id") and old_sid is not None:
                    p.sprint_id = old_sid
            # Attach a freshly-rendered Gantt SVG so the client can replace the
            # chart in-place after task dates change. Lazy import keeps boot light.
            try:
                from scripts.generate_periodic_reports import svg_sprint_gantt
                sprint = tasks.get("sprint", {}) if isinstance(tasks, dict) else {}
                tasks["gantt_html"] = svg_sprint_gantt(tasks.get("tasks", []), sprint)
            except Exception:
                tasks["gantt_html"] = ""
            _json_response(self, tasks)

        elif parsed.path == "/api/jira/epics":
            # Populates the Epic dropdown when creating a Task at project root.
            # ?project=<KEY> overrides the proxy's default project so dashboards
            # rendering multiple boards (APPL, etc.) hit the right project.
            qs = parse_qs(parsed.query)
            project_key = qs.get("project", [""])[0]
            try:
                epics = (
                    provider.list_epics(project_key) if hasattr(provider, "list_epics") else []
                )
            except Exception as e:
                _json_response(self, {"epics": [], "error": str(e)}, 500)
                return
            _json_response(self, {"epics": epics})

        elif parsed.path == "/api/regenerate/status":
            _json_response(self, _regen_read_state())

        elif parsed.path == "/api/suggestions":
            qs = parse_qs(parsed.query)
            target_date = qs.get("date", [None])[0]
            _, data = _load_suggestions(target_date)
            # Include 'failed' so a transient-hiccup card reappears for retry (the
            # approve idempotency guard only short-circuits 'approved').
            pending = [s for s in data.get("suggestions", []) if s.get("status") in ("pending", "failed")]
            _json_response(self, {"date": data.get("date", ""), "suggestions": pending})

        elif parsed.path in ("/", "/dashboard", "/portfolio"):
            # 옛 정적 대시보드(9월에 생성이 멈춤)는 킴스 허브와 새 리포트 화면으로 넘긴다.
            self.send_response(302)
            self.send_header("Location", "/hub/report" if parsed.path == "/portfolio" else "/hub")
            self.send_header("Content-Length", "0")
            self.end_headers()

        else:
            _json_response(self, {"error": "not found"}, 404)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        body = _read_body(self)

        # CSRF guard: every POST is a state-changing / irreversible Jira-write action, so
        # require the per-process token the proxy injected into the dashboard. A
        # cross-origin attacker page can't read it → drive-by Jira mutation is rejected.
        # A stale page (old token after a restart) gets a clear "reload" message.
        token_ok = self.headers.get("X-Proxy-Token") == PROXY_TOKEN
        if not token_ok and not _trusted_extension_origin(self):
            _json_response(self, {"ok": False, "error": "forbidden — 페이지를 새로고침하세요 (토큰 만료/누락)"}, 403)
            return

        if hub_routes.handle_post(self, path, body, _hub_ctx(), token_ok=token_ok):
            return

        # POST /api/regenerate
        if path == "/api/regenerate":
            started, err, state = _regen_start()
            if started:
                _json_response(self, {"ok": True, "state": state})
            else:
                _json_response(self, {"ok": False, "error": err, "state": state}, 409)
            return

        # All /api/issue/{key}/<action> endpoints take key raw from the URL and
        # interpolate it into the Jira REST path — validate up front (mirrors the approve
        # handler's guard). /api/issue/create has no key segment and is exempt.
        if path.startswith("/api/issue/") and path != "/api/issue/create":
            _parts = path.split("/")
            _key = _parts[3] if len(_parts) > 3 else ""
            if not _valid_jira_key(_key):
                _json_response(self, {"ok": False, "error": f"task_key 형식이 올바르지 않습니다: {_key}"}, 400)
                return

        # POST /api/issue/{key}/comment
        if path.startswith("/api/issue/") and path.endswith("/comment"):
            key = path.split("/")[3]
            comment = body.get("comment", "")
            description = body.get("description", "")
            err_desc = err_comment = ""
            if description:
                ok_desc = provider.update_description(key, description)
                if not ok_desc: err_desc = _last_error()
            else:
                ok_desc = True
            if comment:
                ok_comment = provider.add_comment(key, comment)
                if not ok_comment: err_comment = _last_error()
            else:
                ok_comment = True
            _json_response(self, {"ok": ok_desc and ok_comment,
                                  "comment_ok": ok_comment, "description_ok": ok_desc,
                                  "comment_error": err_comment, "description_error": err_desc})

        # POST /api/issue/{key}/description
        elif path.startswith("/api/issue/") and path.endswith("/description"):
            key = path.split("/")[3]
            description = body.get("description", "")
            ok = provider.update_description(key, description)
            _json_response(self, {"ok": ok, "error": "" if ok else _last_error()})

        # POST /api/issue/{key}/complete
        elif path.startswith("/api/issue/") and path.endswith("/complete"):
            key = path.split("/")[3]
            comment = body.get("comment", "")
            description = body.get("description", "")
            err_desc = err_complete = ""
            if description:
                ok_desc = provider.update_description(key, description)
                if not ok_desc: err_desc = _last_error()
            else:
                ok_desc = True
            ok_complete = provider.complete_issue(key, comment)
            if not ok_complete: err_complete = _last_error()
            _json_response(self, {"ok": ok_desc and ok_complete,
                                  "comment_ok": ok_complete, "description_ok": ok_desc,
                                  "comment_error": err_complete, "description_error": err_desc})

        # POST /api/issue/{key}/dates  (body: start, end — both YYYY-MM-DD or empty to clear)
        elif path.startswith("/api/issue/") and path.endswith("/dates"):
            key = path.split("/")[3]
            start = (body.get("start") or "").strip()
            end = (body.get("end") or "").strip()
            if not _is_valid_date(start) or not _is_valid_date(end):
                _json_response(self, {"ok": False, "error": "날짜 형식은 YYYY-MM-DD 여야 합니다"}, 400)
                return
            if start and end and start > end:
                _json_response(self, {"ok": False, "error": "시작일이 종료일보다 늦을 수 없습니다"}, 400)
                return
            ok = provider.update_dates(key, start, end)
            err = _last_error() if not ok else ""
            _json_response(self, {"ok": ok, "key": key, "start": start, "end": end, "error": err})

        # POST /api/issue/{key}/transition
        elif path.startswith("/api/issue/") and path.endswith("/transition"):
            key = path.split("/")[3]
            status = body.get("status", "")
            comment = body.get("comment", "")
            description = body.get("description", "")
            err_desc = err_trans = ""
            if description:
                ok_desc = provider.update_description(key, description)
                if not ok_desc: err_desc = _last_error()
            else:
                ok_desc = True
            ok_trans = provider.transition_issue(key, status, comment)
            if not ok_trans: err_trans = _last_error()
            _json_response(self, {"ok": ok_desc and ok_trans,
                                  "comment_ok": ok_trans, "description_ok": ok_desc,
                                  "comment_error": err_trans, "description_error": err_desc})

        # POST /api/issue/create
        # Used by the Sprint Board "+ Sub" button. The suggestion-approve flow
        # has its own subtask path that already inherits required customfields
        # from the parent — this endpoint missed that, so the +Sub button 400'd
        # on tasks with required cf_10230/10900/11100.
        elif path == "/api/issue/create":
            parent_key = body.get("parent_key", "")
            summary = body.get("summary", "")
            description = body.get("description", "")
            if not parent_key or not summary:
                _json_response(self, {"error": "parent_key and summary required"}, 400)
                return
            try:
                new_key = create_subtask(provider, parent_key, summary, description)
                _json_response(self, {"ok": True, "key": new_key})
            except Exception as e:
                _json_response(self, {"ok": False, "error": str(e)}, 500)

        # POST /api/jira/issue/create  (creates Epic or Task at project root)
        # body: {type: "epic"|"task", summary, description, start, end, epic_key?}
        elif path == "/api/jira/issue/create":
            issuetype = (body.get("type") or "").strip()
            summary = (body.get("summary") or "").strip()
            description = body.get("description") or ""
            start = (body.get("start") or "").strip()
            end = (body.get("end") or "").strip()
            epic_key = (body.get("epic_key") or "").strip()
            if not summary:
                _json_response(self, {"ok": False, "error": "제목은 필수입니다"}, 400)
                return
            if issuetype.lower() not in ("epic", "task", "에픽", "작업"):
                _json_response(self, {"ok": False, "error": "type은 epic 또는 task여야 합니다"}, 400)
                return
            if not _is_valid_date(start) or not _is_valid_date(end):
                _json_response(self, {"ok": False, "error": "날짜 형식은 YYYY-MM-DD 여야 합니다"}, 400)
                return
            if start and end and start > end:
                _json_response(self, {"ok": False, "error": "시작일이 종료일보다 늦을 수 없습니다"}, 400)
                return
            project_key = (body.get("project_key") or "").strip()
            report_required = (body.get("report_required") or "").strip()
            try:
                new_key = (
                    provider.create_issue(
                        issuetype, summary, description, start, end, epic_key,
                        project_key=project_key,
                        report_required=report_required,
                    )
                    if hasattr(provider, "create_issue") else ""
                )
            except Exception as e:
                _json_response(self, {"ok": False, "error": str(e)}, 500)
                return
            if new_key:
                _json_response(self, {"ok": True, "key": new_key})
            else:
                err = _last_error() or "이슈 생성 실패"
                _json_response(self, {"ok": False, "error": err}, 500)

        # POST /api/jira/plan  — reviewed plan (tasks + subtasks) from the dashboard.
        # body: {plan: {epics, tasks[...]}, apply: bool, confirm_total: int, sprint_id?}
        # apply=false (default) validates and returns the preview only — no Jira call.
        # apply=true additionally requires confirm_total == the previewed total so a
        # stale preview (plan edited after previewing) is refused instead of written.
        elif path == "/api/jira/plan":
            plan, errors = validate_plan(body.get("plan"))
            if errors:
                _json_response(self, {"ok": False, "errors": errors, "preview": describe_plan(plan)}, 400)
                return
            project_key = (body.get("project_key") or "").strip() or PROJECT_KEY_DEFAULT
            if not re.fullmatch(r"[A-Z][A-Z0-9]+", project_key):
                _json_response(self, {"ok": False, "errors": [f"project_key 형식이 올바르지 않습니다: {project_key}"]}, 400)
                return
            # Run record: a retry of the same plan (same fingerprint) reuses what
            # the previous run created instead of registering it twice.
            store = PlanRunStore(REPO_ROOT / "reports" / "jira_plan_runs")
            # Read-only probe (run record + Jira exact-title search) so the preview
            # already says which lines will be reused instead of created.
            existing = probe_existing(plan, provider, project_key, store)
            preview = describe_plan(plan, existing)
            if not body.get("apply"):
                _json_response(self, {"ok": True, "applied": False, "preview": preview})
                return
            # The preview's fingerprint covers the whole normalized content, so an
            # edit that keeps the count (retitle, date move) is still refused.
            if (body.get("confirm_total") != preview["total"]
                    or body.get("confirm_fingerprint") != preview["fingerprint"]):
                _json_response(self, {"ok": False, "preview": preview,
                                      "errors": ["미리보기 이후 계획이 바뀌었습니다 — 다시 미리보기 하세요"]}, 409)
                return
            sprint_id = body.get("sprint_id") or None
            if sprint_id is not None and not str(sprint_id).isdigit():
                _json_response(self, {"ok": False, "errors": ["sprint_id 는 숫자여야 합니다"]}, 400)
                return
            try:
                created = register_plan(plan, provider, project_key, sprint_id, store=store, existing=existing)
                if body.get("auto_status"):
                    apply_status_by_dates(created, provider, date.today().isoformat())
            except Exception as e:
                _json_response(self, {"ok": False, "errors": [str(e)]}, 500)
                return
            failed = [c for c in created if not c.get("key") or c.get("status_error")]
            reused = sum(1 for c in created if c.get("reused"))
            _json_response(self, {"ok": not failed, "applied": True, "preview": preview,
                                  "created": created, "failed": len(failed), "reused": reused})

        # POST /api/suggestions/{id}/approve
        elif "/api/suggestions/" in path and path.endswith("/approve"):
            sid = path.split("/")[3]
            # Portfolio ids are '{project}-{rawid}'; resolve to THAT project's file so the
            # status lands on the right file (not the newest file across all projects).
            _project, _raw_id = _split_namespaced_id(sid)
            _target_date = body.get("date") or None
            _spath = _find_project_suggestions_file(_project, _target_date)
            # Idempotency: if this exact suggestion is already approved on disk, do NOT
            # fire a second Jira write (the regen-resurrect path created duplicate subtasks
            # / comments). Return ok so the UI greys it out without re-applying.
            _existing = next(
                (s for s in _read_suggestions_path(_spath).get("suggestions", [])
                 if s.get("id") == _raw_id),
                None,
            )
            if not _existing:
                _json_response(
                    self,
                    {"ok": False, "error": "stored suggestion was not found"},
                    404,
                )
                return
            _identity_error = _approval_source_mismatch(_existing, body)
            if _identity_error:
                _json_response(
                    self,
                    {
                        "ok": False,
                        "error": _identity_error,
                        "comment_ok": False,
                        "description_ok": False,
                    },
                    409,
                )
                return

            # The persisted record is authoritative.  Submitted identity fields
            # were checked above but are never used to select a Jira mutation.
            task_key = str(_existing.get("task_key") or "").strip()
            stype = str(_existing.get("type") or "comment").strip()
            _base_revision = ""
            _reviewed_proposal = _existing
            if stype == "create_task":
                _base_revision = proposal_revision(_existing)
                _submitted_revision = str(body.get("proposal_revision") or "").strip()
                _allowed_revisions = {_base_revision}
                if _existing.get("status") == "approved":
                    _allowed_revisions.add(
                        str(_existing.get("jira_review_revision") or "").strip()
                    )
                if not _submitted_revision or _submitted_revision not in _allowed_revisions:
                    _json_response(
                        self,
                        {"ok": False,
                         "error": "stored proposal changed; reload and review it again",
                         "comment_ok": False, "description_ok": False},
                        409,
                    )
                    return
                try:
                    _reviewed_proposal = _reviewed_create_task_proposal(_existing, body)
                    # This value is stamped by the server-side review route.  Client
                    # payloads cannot promote an automatic hook request into rollout
                    # stage C's manual-review channel.
                    _reviewed_proposal["approval_channel"] = "manual_review"
                except ValueError as exc:
                    _json_response(
                        self,
                        {"ok": False, "error": str(exc), "comment_ok": False,
                         "description_ok": False},
                        400,
                    )
                    return
                if _existing.get("status") == "approved":
                    _applied_revision = str(
                        _existing.get("jira_applied_revision") or _base_revision
                    )
                    if proposal_revision(_reviewed_proposal) != _applied_revision:
                        _json_response(
                            self,
                            {"ok": False,
                             "error": "approved create_task content cannot be changed",
                             "comment_ok": False, "description_ok": False},
                            409,
                        )
                        return
            if _existing.get("status") == "approved":
                _json_response(self, {"ok": True, "comment_ok": True, "description_ok": True,
                                      "already_applied": True,
                                      "key": _existing.get("created_task_key", ""),
                                      "operation_id": _existing.get("jira_operation_id", ""),
                                      "proposal_marker": _existing.get("jira_proposal_marker", ""),
                                      "outbox_state": _existing.get("jira_outbox_state", "applied")})
                return

            if stype == "create_task":
                try:
                    _apply_result = _get_jira_apply_service().apply_create_task(
                        _reviewed_proposal
                    )
                except InvalidCreateTaskProposal as exc:
                    _json_response(
                        self,
                        {"ok": False, "error": str(exc), "comment_ok": False,
                         "description_ok": False},
                        400,
                    )
                    return
                except JiraApplyFailed as exc:
                    _json_response(
                        self,
                        {"ok": False, "error": str(exc), "comment_ok": False,
                         "description_ok": False,
                         "operation_id": exc.operation_id,
                         "outbox_state": exc.state.value if exc.state else "failed"},
                        409,
                    )
                    return
                except JiraApplyUncertain as exc:
                    _json_response(
                        self,
                        {"ok": False, "error": str(exc), "comment_ok": False,
                         "description_ok": False, "uncertain": True,
                         "created_key": exc.created_key,
                         "operation_id": exc.operation_id,
                         "outbox_state": exc.state.value if exc.state else "uncertain"},
                        409,
                    )
                    return
                except JiraApplyBlocked as exc:
                    _json_response(
                        self,
                        {"ok": False, "error": str(exc), "comment_ok": False,
                         "description_ok": False,
                         "operation_id": exc.operation_id,
                         "outbox_state": exc.state.value if exc.state else "pending"},
                        503,
                    )
                    return
                except Exception as exc:
                    print(
                        f"[jira_proxy] create_task {sid}: local apply failure: {exc}",
                        file=sys.stderr,
                    )
                    _json_response(
                        self,
                        {"ok": False, "error": f"local Jira apply failed: {exc}",
                         "comment_ok": False, "description_ok": False},
                        500,
                    )
                    return

                # Jira/outbox is already terminal here.  Persisting the card is a
                # separate local gate: if it fails, a re-click is still safe because
                # the outbox returns SKIP (or the Jira marker reconciles the result).
                _persisted = False
                _persistence_error = ""
                try:
                    _data = _read_suggestions_path(_spath)
                    for _suggestion in _data.get("suggestions", []):
                        if _suggestion.get("id") == _raw_id:
                            if proposal_revision(_suggestion) != _base_revision:
                                _persistence_error = (
                                    "stored proposal changed while Jira was applying; "
                                    "approval status was not written to the new revision"
                                )
                                break
                            _suggestion["status"] = "approved"
                            _suggestion["suggested_text"] = _reviewed_proposal["suggested_text"]
                            _suggestion["suggested_description"] = _reviewed_proposal[
                                "suggested_description"
                            ]
                            _suggestion["start"] = _reviewed_proposal["start"]
                            _suggestion["end"] = _reviewed_proposal["end"]
                            _suggestion["report_required"] = _reviewed_proposal[
                                "report_required"
                            ]
                            _suggestion["created_task_key"] = _apply_result.key
                            _suggestion["jira_operation_id"] = _apply_result.operation_id
                            _suggestion["jira_proposal_marker"] = _apply_result.marker
                            _suggestion["jira_outbox_state"] = _apply_result.state.value
                            _suggestion["jira_review_revision"] = _base_revision
                            _suggestion["jira_applied_revision"] = proposal_revision(
                                _reviewed_proposal
                            )
                            _persisted = True
                            break
                    if _persisted:
                        _save_suggestions(_spath, _data)
                except OSError as exc:
                    _persisted = False
                    _persistence_error = str(exc)
                    print(
                        f"[jira_proxy] create_task {sid}: applied but suggestion "
                        f"persistence failed: {exc}",
                        file=sys.stderr,
                    )
                _response = {
                    "ok": True,
                    "comment_ok": True,
                    "description_ok": True,
                    "status_persisted": _persisted,
                    "persistence_error": _persistence_error,
                    **_apply_result.to_dict(),
                }
                _json_response(self, _response)
                return

            # `text` is the legacy single-field; `comment` and `description` are the
            # split fields from the new dual-input UI. Fall back to `text` for
            # backwards compatibility with older payloads.
            text = body.get("text", "")
            comment = body.get("comment", text)
            description = body.get("description", "")
            # Require at least one meaningful action; empty approve must not silently succeed.
            if not (comment.strip() or description.strip()):
                _json_response(self, {"ok": False, "error": "comment 또는 description 중 하나는 입력해야 합니다",
                                      "comment_ok": False, "description_ok": False}, 400)
                return
            # add_subtask: summary is mandatory (Jira rejects empty summary).
            if stype == "add_subtask" and not (comment.strip() or text.strip()):
                _json_response(self, {"ok": False, "error": "부작업 제목이 비어 있습니다",
                                      "comment_ok": False, "description_ok": False}, 400)
                return
            # task_key must be a real Jira key (PROJ-123). A malformed/empty key would
            # otherwise reach project=task_key.split('-')[0] and 400 deep in Jira with an
            # opaque error — reject up front (the helper also closes the empty-key gap).
            if not _valid_jira_key(task_key):
                _json_response(self, {"ok": False, "error": f"task_key 형식이 올바르지 않습니다: {task_key}",
                                      "comment_ok": False, "description_ok": False}, 400)
                return

            # For add_subtask, the description belongs in the NEW subtask body,
            # not on the parent issue — so we must NOT call update_description on task_key.
            # For other types, description updates the issue identified by task_key.
            ok_desc = True
            err_desc = err_action = ""
            if description and task_key and stype != "add_subtask":
                ok_desc = provider.update_description(task_key, description)
                if not ok_desc: err_desc = _last_error()
            ok_action = False
            if stype == "comment" and task_key:
                if comment:
                    ok_action = provider.add_comment(task_key, comment)
                    if not ok_action: err_action = _last_error()
                else:
                    ok_action = True
            elif stype == "complete" and task_key:
                ok_action = provider.complete_issue(task_key, comment)
                if not ok_action: err_action = _last_error()
            elif stype == "transition" and task_key:
                ok_action = provider.transition_issue(task_key, "진행 중", comment)
                if not ok_action: err_action = _last_error()
            elif stype == "add_subtask" and task_key:
                try:
                    sub_fields = {
                        "project": {"key": task_key.split("-")[0]},
                        "parent": {"key": task_key},
                        "summary": comment or text,
                        "issuetype": {"name": "부작업"},
                    }
                    if description:
                        sub_fields["description"] = description
                    # Inherit required custom fields from parent so Jira does not 400.
                    # 사내 Jira 필수: customfield_10230(Start date), customfield_10900(End date),
                    # customfield_11100(주간보고 사항). 부모에 값이 있으면 그대로 상속한다.
                    try:
                        required_cfs = ("customfield_10230", "customfield_10900", "customfield_11100", "components")
                        parent = provider._request(
                            "GET",
                            f"/rest/api/2/issue/{task_key}?fields={','.join(required_cfs)}",
                        )
                        pfields = (parent or {}).get("fields", {}) or {}
                        for cf in required_cfs:
                            val = pfields.get(cf)
                            if val is None:
                                continue
                            # Select-list options come back as {id, value, self, ...} —
                            # only id is needed (and accepted) for a write payload.
                            if isinstance(val, dict) and "id" in val:
                                sub_fields[cf] = {"id": val["id"]}
                            elif isinstance(val, list):
                                sub_fields[cf] = [
                                    {"id": v["id"]} if isinstance(v, dict) and "id" in v else v
                                    for v in val
                                ]
                            else:
                                sub_fields[cf] = val
                    except Exception:
                        # If we cannot fetch the parent, fall through and let Jira's
                        # own 400 surface the missing-field message to the caller.
                        pass
                    # User-supplied start/end take precedence over parent inheritance.
                    # Validated YYYY-MM-DD strings are stored verbatim; empty values
                    # leave whatever the parent inheritance set above untouched.
                    user_start = (body.get("start") or "").strip()
                    user_end = (body.get("end") or "").strip()
                    if not _is_valid_date(user_start) or not _is_valid_date(user_end):
                        raise ValueError("날짜 형식은 YYYY-MM-DD 여야 합니다")
                    if user_start and user_end and user_start > user_end:
                        raise ValueError("시작일이 종료일보다 늦을 수 없습니다")
                    if user_start:
                        sub_fields["customfield_10230"] = user_start
                    if user_end:
                        sub_fields["customfield_10900"] = user_end
                    # Preflight: if neither the parent nor the user supplied start/end,
                    # the create would 400 on the required date fields — surface a clear,
                    # actionable message instead of an opaque raw Jira error.
                    if "customfield_10230" not in sub_fields or "customfield_10900" not in sub_fields:
                        raise ValueError("상위 작업에 시작/종료일이 없습니다 — 부작업 시작/종료일을 직접 입력하세요")
                    provider._request("POST", "/rest/api/2/issue", {"fields": sub_fields})
                    ok_action = True
                except Exception as e:
                    ok_action = False
                    err_action = str(e)
            ok = ok_action and ok_desc
            # Persist status on the RESOLVED project file, matched by raw (un-namespaced)
            # id, so a portfolio approve lands on the right file and survives regen. Track
            # whether a row was actually found — if not (wrong/missing file), the Jira
            # write fired but status wasn't recorded, so signal status_persisted=False and
            # the client must NOT grey the card (re-clicking would double-write).
            _persisted = False
            if _spath and _spath.exists():
                data = _read_suggestions_path(_spath)
                for s in data.get("suggestions", []):
                    if s.get("id") == _raw_id:
                        s["status"] = "approved" if ok else "failed"
                        s["suggested_text"] = comment
                        s["suggested_description"] = description
                        _persisted = True
                        break
                if _persisted:
                    _save_suggestions(_spath, data)
            if ok and not _persisted:
                print(f"[jira_proxy] approve {sid}: Jira write OK but status not persisted "
                      f"(file={_spath}, raw_id={_raw_id})", file=sys.stderr)
            _json_response(self, {"ok": ok, "comment_ok": ok_action, "description_ok": ok_desc,
                                  "comment_error": err_action, "description_error": err_desc,
                                  "status_persisted": _persisted})

        # POST /api/suggestions/{id}/reject
        elif "/api/suggestions/" in path and path.endswith("/reject"):
            sid = path.split("/")[3]
            _project, _raw_id = _split_namespaced_id(sid)
            _spath = _find_project_suggestions_file(_project, body.get("date") or None)
            _matched = False
            if _spath and _spath.exists():
                data = _read_suggestions_path(_spath)
                for s in data.get("suggestions", []):
                    if s.get("id") == _raw_id:
                        s["status"] = "rejected"
                        _matched = True
                        break
                if _matched:
                    _save_suggestions(_spath, data)
            # ok reflects whether the reject actually persisted — the client greys the
            # card only on ok, else it would silently reappear after a regen.
            _json_response(self, {"ok": _matched})

        # POST /api/proxy/restart
        # Spawn a detached child first (so the response can report success/failure
        # honestly), reply, then close the listening socket and exit self. The new
        # process re-binds the same port via _ReusableHTTPServer.allow_reuse_address.
        # The browser polls /api/regenerate/status afterwards to confirm liveness.
        elif path == "/api/proxy/restart":
            child_pid: int | None = None
            spawn_err = ""
            try:
                flags = 0
                if sys.platform == "win32":
                    DETACHED_PROCESS = 0x00000008
                    CREATE_NEW_PROCESS_GROUP = 0x00000200
                    flags = DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
                # Redirect child stdout/stderr so its startup banner & errors are
                # not silently dropped — useful when spawn appears to "succeed"
                # but the child crashes immediately on bind.
                log_path = REPO_ROOT / "reports" / ".proxy.log"
                log_path.parent.mkdir(parents=True, exist_ok=True)
                log_fp = open(log_path, "ab", buffering=0)
                try:
                    proc = subprocess.Popen(
                        # -u: unbuffered stdout/stderr so the child's startup
                        # banner reaches .proxy.log immediately rather than
                        # sitting in Python's block buffer.
                        # --allow-takeover: bypass duplicate-instance guard
                        # because the parent is still listening for ~0.4s.
                        [sys.executable, "-u", str(Path(__file__).resolve()), "--allow-takeover"],
                        cwd=str(REPO_ROOT),
                        creationflags=flags,
                        stdin=subprocess.DEVNULL,
                        stdout=log_fp,
                        stderr=log_fp,
                        close_fds=True,
                    )
                    child_pid = proc.pid
                finally:
                    # Parent does not need the log fd — child inherited its own copy.
                    try: log_fp.close()
                    except Exception: pass
            except Exception as e:
                spawn_err = str(e)
            _json_response(self, {
                "ok": child_pid is not None,
                "pid": os.getpid(),
                "child_pid": child_pid,
                "error": spawn_err,
            })
            try:
                self.wfile.flush()
            except Exception:
                pass
            if child_pid is not None:
                import threading
                def _do_exit():
                    time.sleep(0.4)
                    # Release the listening socket explicitly so the child can
                    # bind without depending on TIME_WAIT / SO_REUSEADDR timing.
                    sock = getattr(self.server, "socket", None)
                    if sock is not None:
                        try: sock.close()
                        except Exception: pass
                    os._exit(0)
                threading.Thread(target=_do_exit, daemon=True).start()

        else:
            _json_response(self, {"error": "not found"}, 404)

    def log_message(self, format, *args):
        print(f"[jira-proxy] {args[0]}")


class _ReusableHTTPServer(HTTPServer):
    # Allow re-binding port immediately after restart (avoids TIME_WAIT lockout)
    allow_reuse_address = True


def _port_in_use(host: str, port: int, timeout: float = 0.6) -> bool:
    """True if another listener is already accepting connections on host:port.

    With `allow_reuse_address=True` on Windows, the OS happily lets a second
    `bind()` succeed, so two proxy instances can end up both LISTENING and
    splitting incoming requests. This pre-bind probe makes a startup-time
    decision instead of relying on the kernel to reject.
    """
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except (ConnectionRefusedError, socket.timeout, OSError):
        return False


if __name__ == "__main__":
    import os
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(errors="backslashreplace")
        except Exception:
            pass
    # Duplicate-instance guard. The `--allow-takeover` flag is set by the
    # /api/proxy/restart endpoint when it spawns a successor: that flow
    # legitimately needs to bind while the parent is still listening, and
    # the parent then closes its socket on a short delay.
    if "--allow-takeover" not in sys.argv and _port_in_use("127.0.0.1", PORT):
        # Plain ASCII — running this manually on Korean cp949 console must not crash.
        print(f"jira_proxy: port {PORT} already in use by another instance -- exiting.")
        sys.exit(0)
    server = _ReusableHTTPServer(("127.0.0.1", PORT), ProxyHandler)
    print(f"Jira proxy server running at http://localhost:{PORT} (pid={os.getpid()})")
    # Single-instance guard (2026-12-17): Windows lets two processes bind the same
    # port with SO_REUSEADDR, and a restart that overlapped another start left two
    # hubs running (double portal sync, double Telegram messages). The newest
    # instance writes its pid here; any other instance that sees a different pid exits.
    _PID_FILE = REPO_ROOT / "reports" / ".proxy.pid"
    try:
        _PID_FILE.write_text(str(os.getpid()), encoding="ascii")
    except OSError:
        pass

    def _single_instance_watch() -> None:
        import threading as _th
        while True:
            time.sleep(15)
            try:
                owner = _PID_FILE.read_text(encoding="ascii").strip()
            except OSError:
                continue
            if owner and owner != str(os.getpid()):
                print(f"jira_proxy: newer instance pid={owner} took over -- exiting pid={os.getpid()}")
                try:
                    server.socket.close()
                except Exception:
                    pass
                os._exit(0)

    import threading as _threading
    _threading.Thread(target=_single_instance_watch, name="single-instance", daemon=True).start()
    print(f"Endpoints:")
    print(f"  GET  /hub                            (work hub, one-screen dashboard)")
    print(f"  GET  /api/sprint/tasks?sprint_id=152")
    print(f"  GET  /api/suggestions?date=2026-04-08")
    print(f"  POST /api/issue/{{key}}/comment        (body: comment, description)")
    print(f"  POST /api/issue/{{key}}/description    (body: description)")
    print(f"  POST /api/issue/{{key}}/complete       (body: comment, description)")
    print(f"  POST /api/issue/{{key}}/transition     (body: status, comment, description)")
    print(f"  POST /api/issue/create")
    print(f"  POST /api/suggestions/{{id}}/approve")
    print(f"  POST /api/suggestions/{{id}}/reject")
    print(f"  POST /api/regenerate                   (start multi-project regen)")
    print(f"  GET  /api/regenerate/status            (poll progress)")
    try:
        portal_sync = hub_routes._portal_module()
        if portal_sync.start_background(lambda: provider, _last_error,
                                        suggestions=_portal_suggestions, local_post=_portal_local_post):
            print("  portal sync: on (phone/watch approvals)")
    except Exception as exc:
        print(f"  portal sync: off ({exc})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
        server.server_close()
