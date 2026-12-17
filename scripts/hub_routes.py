"""킴스 허브: 한 화면 대시보드와 데이터 API, Jira 변경 승인 큐.

jira_proxy.py 가 요청을 먼저 이 모듈에 넘긴다. 여기서 처리하면 True 를 돌려준다.
Jira 쓰기(날짜 변경, 완료 처리)는 항상 승인 큐를 거치고, 승인은 허브 화면에서만 한다.
"""
from __future__ import annotations

import base64
import binascii
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, unquote

REPO_ROOT = Path(__file__).resolve().parents[1]
SCHEDULE_DIR = REPO_ROOT / "reports" / "schedule"
TASKS_JSON = SCHEDULE_DIR / "tasks.json"
REFRESH_STATUS_JSON = SCHEDULE_DIR / "refresh_status.json"
CALENDAR_STATUS_JSON = SCHEDULE_DIR / "calendar_status.json"
CHANGES_DIR = REPO_ROOT / "reports" / "jira_changes"
CHANGES_QUEUE = CHANGES_DIR / "queue.json"
CHANGES_LOG = CHANGES_DIR / "log.jsonl"
USAGE_LOG = REPO_ROOT / "reports" / "usage" / "llm_calls.jsonl"
ACTIVITY_DIR = REPO_ROOT / "reports" / "activity"
ACTIVITY_TYPES = re.compile(r"^[a-z_]{2,40}$")
REFRESH_SCRIPT = Path(__file__).resolve().parent / "refresh_schedule.py"
ICON_SVG = REPO_ROOT / "cloudflare" / "portal" / "assets" / "icon.svg"

ISSUE_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]+-[0-9]+$")
CHANGE_TYPES = ("dates", "complete", "comment")
_queue_lock = threading.Lock()
_refresh_proc: subprocess.Popen | None = None


@dataclass
class HubContext:
    json_response: Callable[..., None]
    csrf_script: Callable[[], str]
    provider_getter: Callable[[], Any]
    suggestions_loader: Callable[[Any], tuple[Any, dict]]
    last_error: Callable[[], str]


def read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name, suffix=".tmp", dir=str(path.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _valid_date(value: str) -> bool:
    try:
        date.fromisoformat(value)
        return len(value) == 10
    except (TypeError, ValueError):
        return False


def _append_log(entry: dict[str, Any]) -> None:
    CHANGES_DIR.mkdir(parents=True, exist_ok=True)
    with CHANGES_LOG.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _schedule_item(key: str) -> dict[str, Any]:
    for item in read_json(TASKS_JSON, {}).get("items") or []:
        if item.get("key") == key:
            return item
    return {}


# --- 변경 승인 큐 -------------------------------------------------------------

def load_changes() -> list[dict[str, Any]]:
    data = read_json(CHANGES_QUEUE, {"changes": []})
    return list(data.get("changes") or [])


def save_changes(changes: list[dict[str, Any]]) -> None:
    write_json(CHANGES_QUEUE, {"changes": changes[-500:]})


def create_change(body: dict[str, Any]) -> dict[str, Any]:
    key = str(body.get("key") or "").strip().upper()
    change_type = str(body.get("type") or "").strip()
    if not ISSUE_KEY_RE.match(key):
        raise ValueError("이슈 키 형식이 올바르지 않습니다")
    if change_type not in CHANGE_TYPES:
        raise ValueError("type 은 dates, complete, comment 중 하나여야 합니다")
    start = str(body.get("start") or "").strip()
    end = str(body.get("end") or "").strip()
    text = str(body.get("text") or "").strip()[:4000]
    if change_type == "comment" and not text:
        raise ValueError("comment 는 text 가 필요합니다")
    if change_type == "dates":
        if not _valid_date(end):
            raise ValueError("end 는 YYYY-MM-DD 여야 합니다")
        if start and (not _valid_date(start) or start > end):
            raise ValueError("start 가 올바르지 않습니다")
    current = _schedule_item(key)
    now = datetime.now().isoformat(timespec="seconds")
    with _queue_lock:
        changes = load_changes()
        for change in changes:
            if change.get("status") == "pending" and change.get("key") == key and change.get("type") == change_type:
                change.update(start=start, end=end, text=text, updated_at=now,
                              summary=str(body.get("summary") or change.get("summary") or "")[:200])
                save_changes(changes)
                return change
        change = {
            "id": secrets.token_hex(6),
            "key": key,
            "type": change_type,
            "start": start,
            "end": end,
            "current_start": current.get("start", ""),
            "current_end": current.get("end", ""),
            "summary": str(body.get("summary") or current.get("summary") or "")[:200],
            "source": str(body.get("source") or "unknown")[:40],
            "text": text,
            "status": "pending",
            "created_at": now,
            "updated_at": now,
        }
        changes.append(change)
        save_changes(changes)
    if _portal_enabled():
        _portal_trigger()
    else:
        _notify_change(change)
    return change


GW_LOGIN_NOTICE = {"at": 0.0}


def gw_login_needed(filled: bool, now: float | None = None) -> dict[str, Any]:
    """확장이 그룹웨어 로그인 화면을 만났을 때: 시각을 남기고(왜·언제 풀리는지 보려고) 30분에 한 번 폰 알림."""
    now = datetime.now().timestamp() if now is None else now
    try:
        path = COMMANDS_QUEUE.parent / "gw_login_events.json"
        events = list(read_json(path, {"events": []}).get("events") or [])
        events.append(datetime.fromtimestamp(now).isoformat(timespec="seconds"))
        write_json(path, {"events": events[-200:]})
    except Exception:
        pass
    if now - GW_LOGIN_NOTICE["at"] < 30 * 60:
        return {"ok": True, "notified": False}
    GW_LOGIN_NOTICE["at"] = now
    _sibling("prep_work").notify("그룹웨어 로그인 필요", ("아이디는 채워 두었습니다. " if filled else "")
                                 + "PC 크롬 그룹웨어 탭에서 비밀번호 칸을 눌러 저장된 비밀번호를 고르고 로그인해 주세요. 로그인 전에는 근태 상신과 메일 모으기가 멈추고, 로그인하면 이어서 합니다.")
    return {"ok": True, "notified": True}


def _sibling(name: str):
    module = sys.modules.get(f"scripts.{name}") or sys.modules.get(name)
    if module is not None:
        return module
    import importlib

    return importlib.import_module(f"scripts.{name}" if __package__ == "scripts" else name)


COMMANDS_DIR = REPO_ROOT / "reports" / "commands"
COMMANDS_QUEUE = COMMANDS_DIR / "queue.json"
_command_lock = threading.Lock()


def load_commands() -> list[dict[str, Any]]:
    return list(read_json(COMMANDS_QUEUE, {"commands": []}).get("commands") or [])


def queue_command(intent: dict[str, Any]) -> dict[str, Any]:
    if intent.get("action") == "gw_chat":
        message = str(intent.get("message") or "").strip()[:2000]
        if not message:
            raise ValueError("그룹웨어에 맡길 말이 비었습니다")
        return _append_command({"action": "gw_chat", "message": message}, datetime.now().isoformat(timespec="seconds"))
    if intent.get("action") not in ("leave", "trip"):
        raise ValueError("근태 기입 명령만 보낼 수 있습니다")
    for field in ("start", "end"):
        if not _valid_date(str(intent.get(field) or "")):
            raise ValueError("날짜가 올바르지 않습니다")
    keep: dict[str, Any] = {k: str(intent.get(k) or "")[:120] for k in ("action", "kind", "label", "form_label", "title_tag", "start", "end", "start_time", "end_time", "reason", "place", "message")}
    approvers = [re.sub(r"[^가-힣A-Za-z ]", "", str(a)).strip()[:20] for a in (intent.get("approvers") or [])[:2]]
    if any(approvers):
        keep["approvers"] = [a for a in approvers if a]
    for flag in ("direct_out", "direct_in", "submit"):
        if intent.get(flag):
            keep[flag] = True
    if re.fullmatch(r"[0-9a-f]{12}", str(intent.get("prep_id") or "")):
        keep["prep_id"] = intent["prep_id"]
    return _append_command(keep, _sibling("kr_holidays").filing_time().isoformat())


def _append_command(keep: dict[str, Any], run_at: str) -> dict[str, Any]:
    now = datetime.now().isoformat(timespec="seconds")
    with _command_lock:
        commands = [c for c in load_commands() if c.get("status") == "pending" or c.get("updated_at", "") >= (date.today() - timedelta(days=14)).isoformat()]
        command = {"id": secrets.token_hex(6), "intent": keep, "status": "pending", "created_at": now, "updated_at": now, "run_at": run_at}
        commands.append(command)
        write_json(COMMANDS_QUEUE, {"commands": commands})
    return command


GW_DIR = REPO_ROOT / "reports" / "gw"
GW_SOURCES = {"eap105A04": "결재수신함 시행문서", "eap126A04": "그룹웨어 홈 결재함"}


def save_gw_docs(source: str, docs: list[Any]) -> dict[str, Any]:
    """메일 확장이 그룹웨어 화면에서 본 문서 목록(제목·상태·날짜)을 PC 에만 둔다."""
    if source not in GW_SOURCES:
        return {"ok": False, "error": "알 수 없는 목록"}
    keep = [{k: str(d.get(k) or "")[:200] for k in ("docId", "title", "sts", "formId", "rep", "reject")} | {"mine": bool(d.get("mine"))}
            for d in docs[:100] if isinstance(d, dict) and d.get("docId")]
    write_json(GW_DIR / f"docs_{source}.json", {"source": source, "label": GW_SOURCES[source],
                                               "captured_at": datetime.now().isoformat(timespec="seconds"), "docs": keep})
    return {"ok": True, "count": len(keep)}


def gw_docs() -> list[dict[str, Any]]:
    out = []
    for source in GW_SOURCES:
        data = read_json(GW_DIR / f"docs_{source}.json", {})
        if data:
            out.append(data)
    return out


def _already_filed(intent: dict[str, Any]) -> bool:
    groups = {"annual": "leave", "half_am": "leave", "half_pm": "leave", "quarter_am": "leave", "quarter_pm": "leave", "trip": "trip"}
    want = groups.get(intent.get("kind"), "")
    for rec in _sibling("leave_ledger").load()["records"].values():
        if rec.get("status") in ("pending", "approved") and rec.get("date") == intent.get("start") and groups.get(rec.get("kind")) == want:
            if rec.get("kind") == intent.get("kind") or want == "trip" or "annual" in (rec.get("kind"), intent.get("kind")):
                return True
    return False


def due_commands(now: datetime | None = None) -> list[dict[str, Any]]:
    """지금 실행할 근태 기입 명령. 이미 같은 근태가 올라가 있으면 실행하지 않고 닫는다."""
    stamp = (now or datetime.now()).isoformat(timespec="seconds")
    due = []
    for command in load_commands():
        if command.get("status") != "pending" or command.get("run_at", "") > stamp:
            continue
        if (command.get("intent") or {}).get("action") in ("leave", "trip") and _safe(lambda: _already_filed(command.get("intent") or {}), False):
            finish_command(command["id"], "cancelled", "같은 날 근태가 이미 올라가 있어 건너뜀")
            continue
        due.append(command)
    return due


def finish_command(command_id: str, status: str, note: str = "", filled: dict[str, Any] | None = None,
                   result: dict[str, Any] | None = None, submit: dict[str, Any] | None = None) -> dict[str, Any]:
    if status not in ("filled", "failed", "cancelled"):
        raise ValueError("status 는 filled, failed, cancelled 중 하나")
    kept = {k: str(v)[:80] for k, v in (filled or {}).items() if k in ("form", "start", "end", "title") and v}
    with _command_lock:
        commands = load_commands()
        for command in commands:
            if command.get("id") == command_id:
                command.update(status=status, note=str(note)[:200], updated_at=datetime.now().isoformat(timespec="seconds"))
                if kept:
                    command["filled"] = kept
                if isinstance(result, dict):
                    command["result"] = {"text": str(result.get("text") or "")[:4000],
                                         "tools": [str(t)[:40] for t in (result.get("tools") or [])][:10],
                                         "view": str(result.get("view") or "")[:20]}
                if isinstance(submit, dict):
                    command["submit"] = {"submitted": bool(submit.get("submitted")), "error": str(submit.get("error") or "")[:300],
                                         "dialogs": [str(d)[:200] for d in (submit.get("dialogs") or [])][:5], "login": bool(submit.get("login")),
                                         "clicked": bool(submit["clicked"]) if "clicked" in submit else None}
                write_json(COMMANDS_QUEUE, {"commands": commands})
                break
        else:
            raise KeyError("명령을 찾을 수 없습니다")
    if (command.get("intent") or {}).get("prep_id"):
        try:
            _sibling("gw_submit").on_command_done(command, status, str(note), command.get("submit"))
        except Exception:
            pass
    return command


def _safe(fn: Callable[[], Any], default: Any) -> Any:
    try:
        return fn()
    except Exception:
        return default


def _portal_module():
    module = sys.modules.get("scripts.portal_sync") or sys.modules.get("portal_sync")
    if module is not None:
        return module
    if __package__ == "scripts":
        from scripts import portal_sync
    else:
        import portal_sync
    return portal_sync


def _portal_enabled() -> bool:
    try:
        return bool(_portal_module().portal_config()["enabled"])
    except Exception:
        return False


def _portal_trigger() -> None:
    try:
        _portal_module().trigger()
    except Exception:
        pass


def _notify_change(change: dict[str, Any]) -> None:
    try:
        scripts_dir = str(Path(__file__).resolve().parent)
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        from notify import send_notification, view_action

        detail = "완료 처리" if change["type"] == "complete" else f"마감 {change.get('current_end') or '?'} → {change['end']}"
        send_notification(
            title=f"Jira 변경 승인 요청: {change['key']}",
            message=f"{change.get('summary', '')}\n{detail}",
            priority=3,
            tags=["memo"],
            actions=[view_action("허브에서 보기", "http://localhost:18923/hub")],
        )
    except Exception:
        pass


def _current_start_from_jira(provider: Any, key: str) -> str:
    try:
        data = provider._request("GET", f"/rest/api/2/issue/{key}?fields=customfield_10230")
        return str((data.get("fields") or {}).get("customfield_10230") or "")[:10]
    except Exception:
        return ""


def decide_change(change_id: str, approve: bool, ctx: HubContext, *, via: str = "hub") -> dict[str, Any]:
    with _queue_lock:
        changes = load_changes()
        target = next((c for c in changes if c.get("id") == change_id), None)
        if target is None:
            raise KeyError("변경 요청을 찾을 수 없습니다")
        if target.get("status") not in ("pending", "failed"):
            return target
        now = datetime.now().isoformat(timespec="seconds")
        if not approve:
            target.update(status="rejected", decided_at=now, decided_via=via)
            save_changes(changes)
            _append_log({"ts": now, "id": change_id, "key": target["key"], "action": "reject", "via": via})
            _portal_trigger()
            return target
        provider = ctx.provider_getter()
        if target["type"] == "dates":
            start = target.get("start") or target.get("current_start") or _current_start_from_jira(provider, target["key"])
            if start and start > target["end"]:
                start = target["end"]
            ok = bool(provider.update_dates(target["key"], start, target["end"]))
        elif target["type"] == "comment":
            ok = bool(provider.add_comment(target["key"], target.get("text") or ""))
        else:
            ok = bool(provider.complete_issue(target["key"], "킴스 허브에서 승인한 완료 처리 (메일 확장 일정 완료)"))
        error = "" if ok else (ctx.last_error() or "Jira 반영 실패")
        target.update(status="approved" if ok else "failed", decided_at=now, error=error, decided_via=via)
        save_changes(changes)
        _append_log({"ts": now, "id": change_id, "key": target["key"], "action": "approve", "ok": ok, "error": error, "via": via})
    if ok:
        start_refresh()
    if not via.startswith("phone:"):
        _portal_trigger()
    return target


# --- 활동 기록 (B1: 메일 확장 이벤트 → reports/activity/날짜.jsonl) ---------------------

_activity_lock = threading.Lock()


def record_activity(body: dict[str, Any]) -> dict[str, Any]:
    event_type = str(body.get("type") or "").strip()
    if not ACTIVITY_TYPES.match(event_type):
        raise ValueError("type 이 올바르지 않습니다")
    meta_in = body.get("metadata") if isinstance(body.get("metadata"), dict) else {}
    metadata = {str(k)[:40]: str(v)[:300] for k, v in list(meta_in.items())[:20]}
    now = datetime.now()
    event = {
        "ts": now.isoformat(timespec="seconds"),
        "type": event_type,
        "title": str(body.get("title") or "")[:200],
        "summary": str(body.get("summary") or "")[:500],
        "metadata": metadata,
        "dedup": str(body.get("dedup") or "")[:300],
        "source": "extension",
    }
    path = ACTIVITY_DIR / f"{now.date().isoformat()}.jsonl"
    with _activity_lock:
        if event["dedup"]:
            for existing in read_activity(now.date().isoformat()):
                if existing.get("type") == event_type and existing.get("dedup") == event["dedup"]:
                    return {"ok": True, "duplicate": True}
        ACTIVITY_DIR.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, ensure_ascii=False) + "\n")
    return {"ok": True, "duplicate": False}


def read_activity(day: str) -> list[dict[str, Any]]:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day or ""):
        return []
    path = ACTIVITY_DIR / f"{day}.jsonl"
    if not path.exists():
        return []
    events = []
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return events


# --- 일정 갱신 / 사용량 / 허브 데이터 ----------------------------------------------

def start_refresh() -> bool:
    global _refresh_proc
    if _refresh_proc is not None and _refresh_proc.poll() is None:
        return False
    kwargs: dict[str, Any] = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "cwd": str(REPO_ROOT)}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    _refresh_proc = subprocess.Popen([sys.executable, str(REFRESH_SCRIPT)], **kwargs)
    return True


_deploy_proc: Any = None
PORTAL_LOGS = (SCHEDULE_DIR / "portal_secret.log", SCHEDULE_DIR / "portal_deploy.log")


def _run_portal_steps(steps: list[Path]) -> None:
    # 스크립트 끝의 timeout 이 입력 없이 1 을 돌려주므로 종료 코드로 멈추지 않는다. 결과는 각 로그 파일로 본다.
    for script in steps:
        subprocess.run(["cmd", "/c", str(script)], cwd=str(REPO_ROOT), stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def start_portal_deploy(with_secret: bool = True) -> dict[str, Any]:
    """폰 포털(Cloudflare Worker)을 PC 에서 배포한다. 정해진 두 스크립트만 차례로 실행하고 결과는 로그 파일로 본다."""
    global _deploy_proc
    if os.name != "nt":
        return {"ok": False, "error": "Windows PC 의 허브에서만 배포할 수 있습니다"}
    if _deploy_proc is not None and _deploy_proc.is_alive():
        return {"ok": True, "started": False, "note": "이미 배포 중입니다"}
    scripts = Path(__file__).resolve().parent
    steps = ([scripts / "set_portal_ntfy.cmd"] if with_secret else []) + [scripts / "deploy_portal.cmd"]
    _deploy_proc = threading.Thread(target=_run_portal_steps, args=(steps,), daemon=True)
    _deploy_proc.start()
    return {"ok": True, "started": True}


WIN_PYTHON_DEFAULT = "C:/Users/kss11/AppData/Local/Programs/Python/Python312/python.exe"
MEETING_LOG = REPO_ROOT / "reports" / "schedule" / "meeting_notes.log"
_meeting_proc: subprocess.Popen | None = None


def win_python() -> str:
    return os.environ.get("WIN_PYTHON") or WIN_PYTHON_DEFAULT


SYNCTHING_ID_RE = re.compile(r"[A-Z0-9]{7}(?:-[A-Z0-9]{7}){7}")


def start_meeting_job(cmd: str, device_id: str = "") -> dict[str, Any]:
    """회의록 스크립트를 Windows 기본 Python 으로 백그라운드 실행한다. cmd 는 setup(설치), run(전사), syncthing, phone,
    syncthing_accept(폰 기기 ID 하나를 승인하고 회의 녹음 폴더를 공유)."""
    global _meeting_proc
    if cmd not in ("setup", "run", "syncthing", "phone", "syncthing_accept", "recorder_check", "recorder_install", "bench", "bench_quick", "bench_turbo", "bench_medium", "bench_medium2"):
        return {"ok": False, "error": "알 수 없는 명령"}
    if cmd == "syncthing_accept" and not SYNCTHING_ID_RE.fullmatch(device_id or ""):
        return {"ok": False, "error": "기기 ID 형식이 아닙니다"}
    if os.name != "nt":
        return {"ok": False, "error": "Windows PC 의 허브에서만 실행할 수 있습니다"}
    if not Path(win_python()).exists():
        return {"ok": False, "error": f"Python 을 찾지 못했습니다: {win_python()}"}
    if _meeting_proc is not None and _meeting_proc.poll() is None:
        return {"ok": True, "started": False, "note": "이미 실행 중입니다"}
    MEETING_LOG.parent.mkdir(parents=True, exist_ok=True)
    log = MEETING_LOG.open("a", encoding="utf-8")
    log.write(f"\n=== {cmd} {datetime.now().isoformat(timespec='seconds')} ===\n")
    log.flush()
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    script = {"syncthing": ["setup_syncthing.py"], "phone": ["phone_setup.py"],
              "syncthing_accept": ["setup_syncthing.py", "accept", device_id],
              "recorder_check": ["build_recorder.py", "check"], "recorder_install": ["build_recorder.py", "install"],
              "bench": ["stt_bench.py"], "bench_quick": ["stt_bench.py", "--quick"],
              "bench_turbo": ["stt_bench.py", "--turbo"], "bench_medium": ["stt_bench.py", "--medium"],
              "bench_medium2": ["stt_bench.py", "--medium2"]}.get(cmd, ["meeting_notes.py", cmd])
    _meeting_proc = subprocess.Popen([win_python(), str(Path(__file__).resolve().parent / script[0]), *script[1:]], cwd=str(REPO_ROOT),
                                     stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, env=env,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    log.close()
    return {"ok": True, "started": True}


SYSTEM_LOG = REPO_ROOT / "reports" / "schedule" / "system_setup.log"
SYSTEM_CMDS = ("window", "window_restart", "power", "check", "mcp_check", "git_publish", "git_merge_main")
_system_proc: subprocess.Popen | None = None


def start_system_job(cmd: str) -> dict[str, Any]:
    """PC 설정 도우미(system_setup.py)를 Windows 기본 Python 으로 실행한다. 정해진 명령만: window(킴스 허브 창 설치·실행),
    power(전원 연결 시 절전 안 함·덮개 닫아도 계속), check(상태 보고)."""
    global _system_proc
    if cmd not in SYSTEM_CMDS:
        return {"ok": False, "error": "알 수 없는 명령"}
    if os.name != "nt":
        return {"ok": False, "error": "Windows PC 의 허브에서만 실행할 수 있습니다"}
    if not Path(win_python()).exists():
        return {"ok": False, "error": f"Python 을 찾지 못했습니다: {win_python()}"}
    if _system_proc is not None and _system_proc.poll() is None:
        return {"ok": True, "started": False, "note": "이미 실행 중입니다"}
    SYSTEM_LOG.parent.mkdir(parents=True, exist_ok=True)
    log = SYSTEM_LOG.open("a", encoding="utf-8")
    log.write(f"\n=== {cmd} {datetime.now().isoformat(timespec='seconds')} ===\n")
    log.flush()
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    _system_proc = subprocess.Popen([win_python(), str(Path(__file__).resolve().parent / "system_setup.py"), cmd], cwd=str(REPO_ROOT),
                                    stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, env=env,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    log.close()
    return {"ok": True, "started": True}


def system_status() -> dict[str, Any]:
    try:
        lines = SYSTEM_LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-30:]
    except OSError:
        lines = []
    return {"running": _system_proc is not None and _system_proc.poll() is None, "log": lines}


def meeting_status() -> dict[str, Any]:
    data = _sibling("meeting_notes").status()
    data["job_running"] = _meeting_proc is not None and _meeting_proc.poll() is None
    try:
        data["log"] = MEETING_LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-12:]
    except OSError:
        data["log"] = []
    return data


def portal_deploy_status() -> dict[str, Any]:
    running = _deploy_proc is not None and _deploy_proc.is_alive()
    tails = {}
    for path in PORTAL_LOGS:
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            lines = []
        tails[path.stem] = [ln for ln in lines if "secret" not in ln.lower() or "exit" in ln.lower() or "start" in ln.lower() or "success" in ln.lower()][-8:]
    return {"running": running, "logs": tails}


def usage_summary(days: int = 7) -> dict[str, Any]:
    today = date.today()
    keys = [(today - timedelta(days=offset)).isoformat() for offset in range(days - 1, -1, -1)]
    totals = {key: 0 for key in keys}
    calls = {key: 0 for key in keys}
    if USAGE_LOG.exists():
        with USAGE_LOG.open(encoding="utf-8", errors="replace") as handle:
            for line in handle:
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                day = record.get("date")
                if day in totals:
                    totals[day] += int(record.get("prompt_tokens") or 0) + int(record.get("completion_tokens") or 0)
                    calls[day] += 1
    try:
        budget = max(0, int(os.environ.get("LLM_DAILY_TOKEN_BUDGET", "400000") or 400000))
    except ValueError:
        budget = 400000
    return {
        "days": [{"date": key, "tokens": totals[key], "calls": calls[key]} for key in keys],
        "today_tokens": totals[keys[-1]],
        "today_calls": calls[keys[-1]],
        "budget": budget,
    }


def hub_data(ctx: HubContext) -> dict[str, Any]:
    changes = load_changes()
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "today": date.today().isoformat(),
        "schedule": read_json(TASKS_JSON, {}),
        "refresh_status": read_json(REFRESH_STATUS_JSON, {}),
        "calendar_status": read_json(CALENDAR_STATUS_JSON, {}),
        "changes_pending": [c for c in changes if c.get("status") in ("pending", "failed")],
        "changes_recent": [c for c in changes if c.get("status") in ("approved", "rejected")][-5:],
        "usage": usage_summary(),
        "ntfy_enabled": bool(os.environ.get("NTFY_TOPIC", "").strip()),
        "portal": _portal_info(),
        "activity_today": len(read_activity(date.today().isoformat())),
        "weekly": _weekly_info(),
        "leave": _safe(lambda: _sibling("leave_ledger").summary(), {}),
        "progress": _safe(lambda: _sibling("task_progress").cached(), {"tasks": {}, "behind": []}),
        "deadline_risk": _safe(lambda: _sibling("deadline_risk").compute(), {"items": []}),
        "drafts": _safe(lambda: _sibling("doc_drafts").list_drafts(), []),
        "docs": _safe(lambda: _sibling("doc_registry").listing(12), []),
        "claude_jobs": _safe(lambda: _sibling("claude_jobs").summary(), {}),
        "mail_requests": _safe(lambda: [i for i in _sibling("mail_requests").load() if i.get("status") in ("pending", "review", "failed")][-10:], []),
        "replies": _safe(lambda: _sibling("mail_requests").list_replies(), []),
        "mail_log": _safe(lambda: _sibling("mail_log").stats(), {}),
        "commands": [c for c in load_commands() if c.get("status") == "pending" or c.get("updated_at", "")[:10] == date.today().isoformat()][-5:],
    }


WEEKLY_DIR = REPO_ROOT / "reports" / "weekly"


def _weekly_info() -> dict[str, Any]:
    files = sorted(WEEKLY_DIR.glob("*-W*.json")) if WEEKLY_DIR.exists() else []
    if not files:
        return {}
    data = read_json(files[-1], {})
    return {"week": data.get("week", files[-1].stem), "generated_at": data.get("generated_at", ""),
            "items": len(data.get("report_items") or []), "comments": len(data.get("comment_change_ids") or [])}


def _portal_info() -> dict[str, Any]:
    try:
        module = _portal_module()
        return {"enabled": bool(module.portal_config()["enabled"]), **module.read_status()}
    except Exception as exc:
        return {"enabled": False, "error": str(exc)[:120]}


# --- 라우팅 -------------------------------------------------------------------

def handle_get(handler: Any, parsed: Any, ctx: HubContext) -> bool:
    path = parsed.path
    if path in ("/hub", "/hub/classic"):
        page = _sibling("kims_app").render_app_html("pc") if path == "/hub" else render_hub_html()
        html = page.replace("<head>", "<head>" + ctx.csrf_script(), 1)
        body = html.encode("utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", "text/html; charset=utf-8")
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)
        return True
    if path == "/hub/report":
        html = _sibling("report_view").render_report_html().replace("<head>", "<head>" + ctx.csrf_script(), 1)
        body = html.encode("utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", "text/html; charset=utf-8")
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)
        return True
    if path == "/api/portal/deploy":
        ctx.json_response(handler, portal_deploy_status())
        return True
    if path == "/api/meetings":
        ctx.json_response(handler, meeting_status())
        return True
    if path == "/api/system":
        ctx.json_response(handler, system_status())
        return True
    if path == "/api/chat/phone":
        question = (parse_qs(parsed.query).get("q") or [""])[0]
        ctx.json_response(handler, _sibling("hub_chat").phone_reply(question))
        return True
    if path == "/api/search":
        qs = parse_qs(parsed.query)
        sources = [x for x in (qs.get("source") or [""])[0].split(",") if x]
        ctx.json_response(handler, _sibling("hub_search").search((qs.get("q") or [""])[0], 30, sources or None))
        return True
    if path == "/api/chat/history":
        ctx.json_response(handler, {"items": _sibling("hub_chat").history(40)})
        return True
    if path == "/api/report":
        qs = parse_qs(parsed.query)
        period = (qs.get("period") or ["week"])[0]
        ctx.json_response(handler, _sibling("report_view").cached(period, force=(qs.get("force") or [""])[0] == "1"))
        return True
    if path == "/hub/weekly":
        body = render_weekly_html().encode("utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", "text/html; charset=utf-8")
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)
        return True
    if path == "/hub/icon.svg":
        try:
            body = ICON_SVG.read_bytes()
        except OSError:
            return False
        handler.send_response(200)
        handler.send_header("Content-Type", "image/svg+xml")
        handler.send_header("Cache-Control", "public, max-age=86400")
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)
        return True
    if path == "/api/prep":
        ctx.json_response(handler, {"items": _sibling("prep_work").listing()})
        return True
    match = re.fullmatch(r"/hub/trip/([0-9A-Za-z_-]{1,40})\.png", path)
    if match:
        png = _sibling("trip_route").png_for(match.group(1))
        if png is None:
            ctx.json_response(handler, {"ok": False, "error": "not found"}, 404)
            return True
        body = png.read_bytes()
        handler.send_response(200)
        handler.send_header("Content-Type", "image/png")
        handler.send_header("Content-Length", str(len(body)))
        handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        handler.wfile.write(body)
        return True
    match = re.fullmatch(r"/hub/meeting/([0-9a-f]{12})(/audio)?", path)
    if match:
        note, audio = _sibling("meeting_notes").find(match.group(1))
        if match.group(2):
            if not audio:
                ctx.json_response(handler, {"ok": False, "error": "녹음 파일이 없습니다"}, 404)
                return True
            _send_file_range(handler, audio)
            return True
        if not note:
            ctx.json_response(handler, {"ok": False, "error": "not found"}, 404)
            return True
        text = note.read_text(encoding="utf-8", errors="replace")
        title = (text.splitlines()[0] if text else note.stem).lstrip("# ").strip()
        meta = "회의록" + (f" · 녹음 {audio.name}" if audio else "")
        page = _sibling("doc_html").render_doc(title, text, meta)
        if audio:
            page = page.replace("</header>", f'<audio class="doc-audio" controls preload="metadata" src="/hub/meeting/{match.group(1)}/audio"></audio></header>', 1)
        body = page.encode("utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", "text/html; charset=utf-8")
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)
        return True
    match = re.fullmatch(r"/hub/prep/([0-9a-f]{12})/doc/(\d{1,2})", path)
    if match:
        page = render_prep_doc(match.group(1), int(match.group(2)))
        if page is None:
            ctx.json_response(handler, {"ok": False, "error": "not found"}, 404)
            return True
        body = page.encode("utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", "text/html; charset=utf-8")
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)
        return True
    match = re.fullmatch(r"/hub/dev/([0-9a-f]{12})/([^/]{1,80}\.(?:html|md|json))", path)
    if match:
        from urllib.parse import unquote

        folder = _sibling("dev_flow").project_dir(match.group(1)) / "docs"
        name = unquote(match.group(2))
        target = (folder / name).resolve()
        if folder.resolve() not in target.parents or not target.is_file():
            ctx.json_response(handler, {"ok": False, "error": "not found"}, 404)
            return True
        body = target.read_bytes()
        ctype = {"html": "text/html", "md": "text/markdown", "json": "application/json"}[target.suffix.lstrip(".")]
        handler.send_response(200)
        handler.send_header("Content-Type", f"{ctype}; charset=utf-8")
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)
        return True
    if path == "/api/dev":
        dev = _sibling("dev_flow")
        ctx.json_response(handler, {"items": dev.listing(), "repos": dev.repo_choices()})
        return True
    if path == "/api/app/leave":
        year = (parse_qs(parsed.query).get("year") or [""])[0]
        ctx.json_response(handler, {"ok": True, "leave": _sibling("app_data").leave_view(int(year) if year.isdigit() else None)})
        return True
    if path == "/api/app/snapshot":
        ctx.json_response(handler, {"ok": True, **_sibling("app_data").snapshot()})
        return True
    if path == "/api/hub":
        ctx.json_response(handler, hub_data(ctx))
        return True
    if path == "/api/schedule/tasks":
        ctx.json_response(handler, read_json(TASKS_JSON, {"items": [], "error": "아직 일정 스냅샷이 없습니다"}))
        return True
    if path == "/api/changes":
        ctx.json_response(handler, {"changes": [c for c in load_changes() if c.get("status") in ("pending", "failed")]})
        return True
    if path == "/api/leave":

        year = (parse_qs(parsed.query).get("year") or [""])[0]
        ctx.json_response(handler, _sibling("leave_ledger").summary(int(year) if year.isdigit() else None))
        return True
    if path == "/api/mail-requests":
        ctx.json_response(handler, {"requests": _sibling("mail_requests").load()})
        return True
    if path == "/api/mails":

        qs = parse_qs(parsed.query)
        days = (qs.get("days") or ["30"])[0]
        ctx.json_response(handler, {"stats": _sibling("mail_log").stats(),
                                    "mails": _sibling("mail_log").search((qs.get("q") or [""])[0], int(days) if days.isdigit() else 30)})
        return True
    if path == "/api/commands/pending":
        ctx.json_response(handler, {"commands": due_commands()})
        return True
    match = re.fullmatch(r"/api/commands/([0-9a-f]{12})", path)
    if match:
        found = next((c for c in load_commands() if c.get("id") == match.group(1)), None)
        ctx.json_response(handler, {"ok": bool(found), "command": found} if found else {"ok": False, "error": "명령을 찾을 수 없습니다"}, 200 if found else 404)
        return True
    if path == "/api/gw/docs":
        ctx.json_response(handler, {"sources": gw_docs()})
        return True
    if path == "/api/docs":
        ctx.json_response(handler, {"docs": _sibling("doc_registry").listing(100)})
        return True
    match = re.fullmatch(r"/hub/(draft|doc|reply)/([A-Za-z0-9_-]{1,40})", path)
    if match:

        html_text = render_doc_html(match.group(1), match.group(2), (parse_qs(parsed.query).get("v") or [""])[0])
        if html_text is None:
            return False
        body = html_text.encode("utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", "text/html; charset=utf-8")
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)
        return True
    if path == "/api/activity":

        day = (parse_qs(parsed.query).get("date") or [date.today().isoformat()])[0]
        ctx.json_response(handler, {"date": day, "events": read_activity(day)})
        return True
    return False


def handle_post(handler: Any, path: str, body: dict[str, Any], ctx: HubContext, *, token_ok: bool) -> bool:
    if path == "/api/schedule/refresh":
        started = start_refresh()
        ctx.json_response(handler, {"ok": True, "started": started})
        return True
    if path == "/api/prep/scan":
        if not token_ok:
            ctx.json_response(handler, {"ok": False, "error": "킴스 허브 화면에서만 할 수 있습니다"}, 403)
            return True
        threading.Thread(target=lambda: _safe(_sibling("prep_work").scan, {}), daemon=True).start()
        ctx.json_response(handler, {"ok": True, "started": True})
        return True
    match = re.fullmatch(r"/api/prep/([0-9a-f]{12})/(approve|redo|dismiss|open)", path)
    if match:
        if not token_ok:
            ctx.json_response(handler, {"ok": False, "error": "킴스 허브 화면에서만 할 수 있습니다"}, 403)
            return True
        prep = _sibling("prep_work")
        try:
            if match.group(2) == "open":
                ctx.json_response(handler, prep.open_file(match.group(1), int(body.get("index") or 0)))
            else:
                ctx.json_response(handler, prep.decide(match.group(1), match.group(2), via="hub", comment=str(body.get("comment") or "")[:300],
                                                       provider=_safe(ctx.provider_getter, None)))
        except KeyError:
            ctx.json_response(handler, {"ok": False, "error": "준비 항목을 찾지 못했습니다"}, 404)
        except ValueError as exc:
            ctx.json_response(handler, {"ok": False, "error": str(exc)}, 409)
        return True
    if path == "/api/dev" or re.fullmatch(r"/api/dev/([0-9a-f]{12})/(change|stage)", path):
        if not token_ok:
            ctx.json_response(handler, {"ok": False, "error": "킴스 허브 화면에서만 할 수 있습니다"}, 403)
            return True
        dev = _sibling("dev_flow")
        try:
            if path == "/api/dev":
                project = dev.create(str(body.get("name") or ""), str(body.get("requirements") or "")[:60000], repo=str(body.get("repo") or ""),
                                     new_folder=str(body.get("new_folder") or ""), start=str(body.get("start") or ""),
                                     file_path=str(body.get("file_path") or ""), meeting_time=str(body.get("meeting_time") or "14:00"))
                ctx.json_response(handler, {"ok": True, "project": dev.view(project)})
            else:
                m = re.fullmatch(r"/api/dev/([0-9a-f]{12})/(change|stage)", path)
                if m.group(2) == "change":
                    res = dev.request_change(m.group(1), str(body.get("text") or "")[:4000])
                    ctx.json_response(handler, {"ok": True, "prep_id": res.get("prep_id", "")})
                else:
                    ctx.json_response(handler, dev.restart_stage(m.group(1), str(body.get("stage") or ""), str(body.get("comment") or "")))
        except KeyError:
            ctx.json_response(handler, {"ok": False, "error": "개발을 찾지 못했습니다"}, 404)
        except (ValueError, RuntimeError, OSError) as exc:
            ctx.json_response(handler, {"ok": False, "error": str(exc)[:300]}, 400)
        return True
    if path in ("/api/trips/route", "/api/trips/lookup"):
        if not token_ok:
            ctx.json_response(handler, {"ok": False, "error": "킴스 허브 화면에서만 할 수 있습니다"}, 403)
            return True
        tr = _sibling("trip_route")
        trip_id, to = str(body.get("id") or "")[:60], str(body.get("to") or "").strip()[:200]
        office, home = str(body.get("office") or "").strip()[:120], str(body.get("home") or "").strip()[:120]
        out_, in_ = bool(body.get("direct_out")), bool(body.get("direct_in"))
        if path == "/api/trips/lookup":
            if not tr.split_stops(to):
                ctx.json_response(handler, {"ok": False, "error": "출장지를 적어 주세요"})
                return True
            pts = tr.plan_points(to, office or tr.settings()["origin"], home or tr.settings()["home"], out_, in_)
            ctx.json_response(handler, tr.lookup(pts))
            return True
        if trip_id and to:
            _sibling("app_data").set_trip_place(trip_id, to)
        confirmed = body.get("confirmed") if isinstance(body.get("confirmed"), list) else None
        ctx.json_response(handler, tr.make(trip_id, to, office, home, str(body.get("date") or "")[:10], out_, in_,
                                           body.get("km_per_l"), body.get("price_per_l"), bool(body.get("keep_default")), (confirmed or [])[:10] or None,
                                           fuel_type=str(body.get("fuel") or "")[:10]))
        return True
    if path == "/api/leave/place":
        if not token_ok:
            ctx.json_response(handler, {"ok": False, "error": "킴스 허브 화면에서만 할 수 있습니다"}, 403)
            return True
        ctx.json_response(handler, _sibling("app_data").set_trip_place(str(body.get("id") or ""), str(body.get("place") or "")))
        return True
    if path == "/api/app/open":
        if not token_ok:
            ctx.json_response(handler, {"ok": False, "error": "킴스 허브 화면에서만 열 수 있습니다"}, 403)
            return True
        ctx.json_response(handler, _sibling("app_data").open_path(str(body.get("id") or "")[:20]))
        return True
    if path == "/api/chat":
        if not token_ok:
            ctx.json_response(handler, {"ok": False, "error": "허브 화면에서만 쓸 수 있습니다"}, 403)
            return True
        past = body.get("history") if isinstance(body.get("history"), list) else []
        ctx.json_response(handler, {"ok": True, **_sibling("hub_chat").respond(str(body.get("message") or ""), past[-10:])})
        return True
    match = re.fullmatch(r"/api/chat/(confirm|cancel)/([0-9a-f]{12})", path)
    if match:
        if not token_ok:
            ctx.json_response(handler, {"ok": False, "error": "허브 화면에서만 쓸 수 있습니다"}, 403)
            return True
        chat = _sibling("hub_chat")
        ctx.json_response(handler, chat.confirm(match.group(2), ctx) if match.group(1) == "confirm" else chat.cancel(match.group(2)))
        return True
    match = re.fullmatch(r"/api/projects/([^/]{1,80})/report", path)
    if match:
        if not token_ok:
            ctx.json_response(handler, {"ok": False, "error": "허브 화면에서만 바꿀 수 있습니다"}, 403)
            return True
        try:
            result = _sibling("report_view").set_report(unquote(match.group(1)), bool(body.get("include")))
        except KeyError as exc:
            ctx.json_response(handler, {"ok": False, "error": str(exc)}, 404)
            return True
        ctx.json_response(handler, {"ok": True, **result})
        return True
    if path == "/api/changes":
        try:
            change = create_change(body)
        except ValueError as exc:
            ctx.json_response(handler, {"ok": False, "error": str(exc)}, 400)
            return True
        ctx.json_response(handler, {"ok": True, "change": change})
        return True
    match = re.fullmatch(r"/api/changes/([0-9a-f]{12})/(approve|reject)", path)
    if match:
        if not token_ok:
            ctx.json_response(handler, {"ok": False, "error": "승인은 킴스 허브 화면에서만 할 수 있습니다"}, 403)
            return True
        try:
            change = decide_change(match.group(1), match.group(2) == "approve", ctx)
        except KeyError as exc:
            ctx.json_response(handler, {"ok": False, "error": str(exc)}, 404)
            return True
        ctx.json_response(handler, {"ok": change.get("status") in ("approved", "rejected"), "change": change})
        return True
    if path == "/api/activity":
        try:
            ctx.json_response(handler, record_activity(body))
        except ValueError as exc:
            ctx.json_response(handler, {"ok": False, "error": str(exc)}, 400)
        return True
    if path == "/api/leave/balance":
        try:
            ctx.json_response(handler, _sibling("leave_ledger").set_balance(body))
        except ValueError as exc:
            ctx.json_response(handler, {"ok": False, "error": str(exc)}, 400)
        return True
    if path == "/api/leave":
        records = body.get("records")
        if not isinstance(records, list):
            ctx.json_response(handler, {"ok": False, "error": "records 목록이 필요합니다"}, 400)
            return True
        ctx.json_response(handler, _sibling("leave_ledger").upsert(records))
        return True
    if path == "/api/command/parse":
        if not token_ok:
            ctx.json_response(handler, {"ok": False, "error": "킴스 허브 화면에서만 쓸 수 있습니다"}, 403)
            return True
        intent = _sibling("hub_command").parse_command(str(body.get("text") or ""))
        if intent["action"] == "query_leave":
            intent["leave"] = _sibling("leave_ledger").summary()
        ctx.json_response(handler, {"ok": intent["action"] != "unknown", "intent": intent})
        return True
    if path == "/api/command":
        if not token_ok:
            ctx.json_response(handler, {"ok": False, "error": "킴스 허브 화면에서만 쓸 수 있습니다"}, 403)
            return True
        try:
            ctx.json_response(handler, {"ok": True, "command": queue_command(body.get("intent") or {})})
        except ValueError as exc:
            ctx.json_response(handler, {"ok": False, "error": str(exc)}, 400)
        return True
    match = re.fullmatch(r"/api/commands/([0-9a-f]{12})/(filled|failed|cancelled)", path)
    if match:
        try:
            ctx.json_response(handler, {"ok": True, "command": finish_command(match.group(1), match.group(2), str(body.get("note") or ""), body.get("filled") if isinstance(body.get("filled"), dict) else None,
                                                                                     body.get("result") if isinstance(body.get("result"), dict) else None,
                                                                                     body.get("submit") if isinstance(body.get("submit"), dict) else None)})
        except (KeyError, ValueError) as exc:
            ctx.json_response(handler, {"ok": False, "error": str(exc)}, 404)
        return True
    if path in ("/api/mail/action", "/api/mail/guess"):
        if not token_ok:
            ctx.json_response(handler, {"ok": False, "error": "킴스 허브 화면에서만 할 수 있습니다"}, 403)
            return True
        ma = _sibling("mail_actions")
        if path == "/api/mail/guess":
            _, rec = ma.find(str(body.get("id") or ""))
            ctx.json_response(handler, {"ok": bool(rec), **(ma.view(rec, use_body=True) if rec else {"error": "메일을 찾지 못했습니다"})})
            return True
        try:
            ctx.json_response(handler, ma.apply(body if isinstance(body, dict) else {}, via="hub"))
        except Exception as exc:
            ctx.json_response(handler, {"ok": False, "error": str(exc)[:200]})
        return True
    if path in ("/api/mails/attachment", "/api/mails/attachments/known"):
        att = _sibling("mail_attach")
        data = body if isinstance(body, dict) else {}
        try:
            if path.endswith("/known"):
                ctx.json_response(handler, att.known(str(data.get("subject") or ""), str(data.get("sender") or ""), [str(n) for n in data.get("names") or []][:50]))
            else:
                ctx.json_response(handler, att.save(data))
        except Exception as exc:
            ctx.json_response(handler, {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:160]}"}, 500)
        return True
    if path == "/api/jira/delete":
        # Jira 이슈 지우기 (2026-12-17 EOL 구조 변경). 사람이 채팅에서 확인한 키만, confirm="삭제" 와 함께. 지우기 전에 백업을 남긴다.
        if not token_ok:
            ctx.json_response(handler, {"ok": False, "error": "킴스 허브 화면에서만 할 수 있습니다"}, 403)
            return True
        keys = [str(k).strip().upper() for k in (body or {}).get("keys") or [] if ISSUE_KEY_RE.match(str(k).strip().upper())][:20]
        if (body or {}).get("confirm") != "삭제" or not keys:
            ctx.json_response(handler, {"ok": False, "error": "keys 와 confirm=\"삭제\" 가 필요합니다"}, 400)
            return True
        provider = ctx.provider_getter()
        if provider is None or not hasattr(provider, "delete_issue"):
            ctx.json_response(handler, {"ok": False, "error": "Jira 연결이 없습니다"}, 503)
            return True
        backup_path = REPO_ROOT / "reports" / f"jira_backup_{datetime.now().strftime('%Y-%m-%d')}_delete.json"
        backup = read_json(backup_path, {"deleted": []})
        results = []
        subtasks = bool((body or {}).get("subtasks"))
        for key in keys:
            try:
                snap = provider._request("GET", f"/rest/api/2/issue/{key}?fields=summary,issuetype,status,parent,subtasks,created")
            except Exception as exc:
                results.append({"key": key, "ok": False, "error": f"읽지 못함: {str(exc)[:160]}"})
                continue
            backup.setdefault("deleted", []).append({"at": datetime.now().isoformat(timespec="seconds"), "key": key, "subtasks": subtasks, "issue": snap})
            write_json(backup_path, backup)
            ok = provider.delete_issue(key, delete_subtasks=subtasks)
            results.append({"key": key, "ok": ok, "error": "" if ok else str(getattr(provider, "last_error", ""))[:200],
                            "subtask_keys": [s.get("key") for s in ((snap.get("fields") or {}).get("subtasks") or [])]})
        gone = {r["key"] for r in results if r["ok"]} | {k for r in results if r["ok"] and subtasks for k in r.get("subtask_keys") or []}
        try:
            dev = _sibling("dev_flow")
            for proj in dev.projects():
                kept = [j for j in proj.get("jira") or [] if j.get("key") not in gone]
                if len(kept) != len(proj.get("jira") or []):
                    proj["jira"] = kept
                    dev.save(proj)
        except Exception:
            pass
        _append_log({"ts": datetime.now().isoformat(timespec="seconds"), "action": "delete", "keys": keys, "results": results})
        ctx.json_response(handler, {"ok": all(r["ok"] for r in results), "results": results, "backup": str(backup_path)})
        return True
    if path in ("/api/app/meeting", "/api/meetings/rec"):
        if not token_ok:
            ctx.json_response(handler, {"ok": False, "error": "킴스 허브 화면에서만 할 수 있습니다"}, 403)
            return True
        req = body if isinstance(body, dict) else {}
        mn = _sibling("meeting_notes")
        try:
            if path == "/api/app/meeting":
                act = req.get("act")
                res = (mn.set_title(str(req.get("id") or ""), str(req.get("title") or "")) if act == "title"
                       else mn.set_info(str(req.get("id") or ""), req.get("info") if isinstance(req.get("info"), dict) else {}) if act == "info"
                       else {"ok": False, "error": "알 수 없는 요청"})
            elif req.get("act") == "start":
                res = mn.rec_start(str(req.get("title") or ""), req.get("info") if isinstance(req.get("info"), dict) else None)
            elif req.get("act") == "chunk":
                try:
                    data = base64.b64decode(str(req.get("b64") or ""), validate=True)
                except (ValueError, binascii.Error):
                    data = None
                res = mn.rec_chunk(str(req.get("id") or ""), int(req.get("seq") or 0), data) if data is not None else {"ok": False, "error": "조각이 깨졌습니다"}
            elif req.get("act") == "finish":
                res = mn.rec_finish(str(req.get("id") or ""), str(req.get("title") or ""))
                if res.get("ok"):
                    res["run"] = start_meeting_job("run")
            else:
                res = {"ok": False, "error": "알 수 없는 요청"}
        except Exception as exc:
            res = {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
        ctx.json_response(handler, res)
        return True
    if path == "/api/app/file":
        if not token_ok:
            ctx.json_response(handler, {"ok": False, "error": "킴스 허브 화면에서만 할 수 있습니다"}, 403)
            return True
        try:
            ctx.json_response(handler, _sibling("file_view").handle_hub(body or {}))
        except Exception as exc:
            ctx.json_response(handler, {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:160]}"})
        return True
    if path == "/api/system/pc_files":
        if not token_ok:
            ctx.json_response(handler, {"ok": False, "error": "킴스 허브 화면에서만 할 수 있습니다"}, 403)
            return True
        pf = _sibling("pc_files")
        res = {"ok": True, **pf.status()}
        if (body or {}).get("start"):
            res["ensure"] = pf.ensure(spawn=True)
        if (body or {}).get("id"):
            fv = _sibling("file_view")
            info = fv.resolve(str(body["id"]))
            if info:
                try:
                    data, via = pf.read_bytes(info["path"], limit=60 * 1024 * 1024)
                    res["read"] = {"name": info["name"], "bytes": len(data), "via": via, "head_zip": data[:2] == b"PK", "head_pdf": data[:4] == b"%PDF"}
                except Exception as exc:
                    res["read"] = {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
        ctx.json_response(handler, res)
        return True
    if path == "/api/mail/attach-open":
        if not token_ok:
            ctx.json_response(handler, {"ok": False, "error": "킴스 허브 화면에서만 할 수 있습니다"}, 403)
            return True
        try:
            ctx.json_response(handler, _sibling("mail_attach").open_file(str((body or {}).get("id") or "")))
        except OSError as exc:
            ctx.json_response(handler, {"ok": False, "error": str(exc)[:160]})
        return True
    if path == "/api/mails/body":
        try:
            ctx.json_response(handler, _sibling("mail_log").save_body(body if isinstance(body, dict) else {}))
        except ValueError as exc:
            ctx.json_response(handler, {"ok": False, "error": str(exc)}, 400)
        return True
    if path == "/api/mails":
        items = body.get("items")
        if not isinstance(items, list):
            ctx.json_response(handler, {"ok": False, "error": "items 목록이 필요합니다"}, 400)
            return True
        ctx.json_response(handler, _sibling("mail_log").upsert(items, int(body.get("total") or 0)))
        return True
    if path == "/api/mail-requests":
        try:
            ctx.json_response(handler, {"ok": True, "request": _sibling("mail_requests").add(body)})
        except ValueError as exc:
            ctx.json_response(handler, {"ok": False, "error": str(exc)}, 400)
        return True
    match = re.fullmatch(r"/api/mail-requests/([0-9a-f]{12})/(approve|dismiss)", path)
    if match:
        if not token_ok:
            ctx.json_response(handler, {"ok": False, "error": "승인은 킴스 허브 화면에서만 할 수 있습니다"}, 403)
            return True
        approve = match.group(2) == "approve"
        try:
            item = _sibling("mail_requests").decide(match.group(1), approve, ctx.provider_getter() if approve else None,
                                                    {k: body.get(k) for k in ("summary", "end", "epic_key") if body.get(k)})
        except KeyError as exc:
            ctx.json_response(handler, {"ok": False, "error": str(exc)}, 404)
            return True
        ctx.json_response(handler, {"ok": item.get("status") in ("approved", "dismissed"), "request": item})
        return True
    if path == "/api/docs/scan":
        ctx.json_response(handler, {"ok": True, "changed": _sibling("doc_registry").scan()})
        return True
    if path == "/api/phone/ctl":
        if not token_ok:
            ctx.json_response(handler, {"ok": False, "error": "킴스 허브 화면에서만 실행할 수 있습니다"}, 403)
            return True
        try:
            ctx.json_response(handler, _sibling("phone_ctl").act(body))
        except Exception as exc:
            ctx.json_response(handler, {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:300]})
        return True
    if path in ("/api/system/window", "/api/system/window_restart", "/api/system/power", "/api/system/check", "/api/system/mcp_check",
                "/api/system/git_publish", "/api/system/git_merge_main"):
        if not token_ok:
            ctx.json_response(handler, {"ok": False, "error": "킴스 허브 화면에서만 실행할 수 있습니다"}, 403)
            return True
        ctx.json_response(handler, start_system_job(path.rsplit("/", 1)[1]))
        return True
    if path in ("/api/meetings/setup", "/api/meetings/run", "/api/meetings/syncthing", "/api/meetings/phone", "/api/meetings/syncthing_accept",
                "/api/meetings/recorder_check", "/api/meetings/recorder_install", "/api/meetings/bench", "/api/meetings/bench_quick", "/api/meetings/bench_turbo", "/api/meetings/bench_medium", "/api/meetings/bench_medium2"):
        if not token_ok:
            ctx.json_response(handler, {"ok": False, "error": "킴스 허브 화면에서만 실행할 수 있습니다"}, 403)
            return True
        ctx.json_response(handler, start_meeting_job(path.rsplit("/", 1)[1], str(body.get("device_id") or "") if isinstance(body, dict) else ""))
        return True
    if path == "/api/open/env":
        if not token_ok:
            ctx.json_response(handler, {"ok": False, "error": "킴스 허브 화면에서만 실행할 수 있습니다"}, 403)
            return True
        if os.name != "nt":
            ctx.json_response(handler, {"ok": False, "error": "Windows PC 에서만 열 수 있습니다"}, 400)
            return True
        subprocess.Popen(["notepad.exe", str(REPO_ROOT / ".env")], cwd=str(REPO_ROOT), stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ctx.json_response(handler, {"ok": True, "opened": True})
        return True
    if path == "/api/portal/telegram":
        if not token_ok:
            ctx.json_response(handler, {"ok": False, "error": "킴스 허브 화면에서만 실행할 수 있습니다"}, 403)
            return True
        if os.name != "nt":
            ctx.json_response(handler, {"ok": False, "error": "Windows PC 에서만 열 수 있습니다"}, 400)
            return True
        # 토큰은 사람이 새 창에 직접 넣는다 (화면에 안 보이고 PC 파일에 남지 않음, Cloudflare 시크릿에만 저장)
        subprocess.Popen(["cmd", "/c", "start", "", str(Path(__file__).resolve().parent / "setup_telegram.cmd")], cwd=str(REPO_ROOT),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        ctx.json_response(handler, {"ok": True, "opened": True})
        return True
    if path == "/api/portal/deploy":
        if not token_ok:
            ctx.json_response(handler, {"ok": False, "error": "킴스 허브 화면에서만 배포할 수 있습니다"}, 403)
            return True
        ctx.json_response(handler, start_portal_deploy(bool(body.get("secret", True))))
        return True
    if path == "/api/portal/send-link":
        if not token_ok:
            ctx.json_response(handler, {"ok": False, "error": "킴스 허브 화면에서만 보낼 수 있습니다"}, 403)
            return True
        ctx.json_response(handler, _portal_module().send_login_link())
        return True
    if path == "/api/gw/login-needed":
        ctx.json_response(handler, gw_login_needed(bool(body.get("filled")) if isinstance(body, dict) else False))
        return True
    if path == "/api/gw/docs":
        docs = body.get("docs") if isinstance(body.get("docs"), list) else []
        ctx.json_response(handler, save_gw_docs(str(body.get("source") or ""), docs))
        return True
    if path == "/api/calendar/status":
        status = {k: body.get(k) for k in ("ok", "last_sync_at", "created", "updated", "deleted", "unchanged",
                                            "calendar", "calendar_kind", "error", "total")}
        status["received_at"] = datetime.now().isoformat(timespec="seconds")
        write_json(CALENDAR_STATUS_JSON, status)
        ctx.json_response(handler, {"ok": True})
        return True
    return False


def render_weekly_html() -> str:
    files = sorted(WEEKLY_DIR.glob("*-W*.md")) if WEEKLY_DIR.exists() else []
    text = files[-1].read_text(encoding="utf-8") if files else "# 주간보고 초안\n\n아직 만든 초안이 없습니다. 금요일 15시 이후 매시 갱신 때 자동으로 만듭니다."
    return render_markdown_page("주간보고 초안", text)


AUTHOR_LABELS = {"me": "직접 작성", "claude": "Claude 작성", "together": "함께 작성"}


AUDIO_TYPES = {".m4a": "audio/mp4", ".mp4": "audio/mp4", ".aac": "audio/aac", ".mp3": "audio/mpeg", ".wav": "audio/wav", ".ogg": "audio/ogg",
               ".opus": "audio/ogg", ".webm": "audio/webm", ".flac": "audio/flac", ".amr": "audio/amr", ".3gp": "audio/3gpp"}


def _send_file_range(handler: Any, path: Path) -> None:
    """녹음 재생: 브라우저가 앞뒤로 넘길 수 있게 Range 요청을 받는다."""
    size = path.stat().st_size
    start, end = 0, size - 1
    rng = re.fullmatch(r"bytes=(\d*)-(\d*)", str(handler.headers.get("Range") or ""))
    if rng and (rng.group(1) or rng.group(2)):
        if rng.group(1):
            start = int(rng.group(1))
            end = min(int(rng.group(2)), size - 1) if rng.group(2) else size - 1
        else:
            start = max(0, size - int(rng.group(2)))
    length = max(0, end - start + 1)
    handler.send_response(206 if rng else 200)
    handler.send_header("Content-Type", AUDIO_TYPES.get(path.suffix.lower(), "application/octet-stream"))
    handler.send_header("Accept-Ranges", "bytes")
    handler.send_header("Content-Length", str(length))
    if rng:
        handler.send_header("Content-Range", f"bytes {start}-{end}/{size}")
    handler.end_headers()
    with path.open("rb") as fh:
        fh.seek(start)
        left = length
        while left > 0:
            chunk = fh.read(min(1 << 16, left))
            if not chunk:
                break
            handler.wfile.write(chunk)
            left -= len(chunk)


def render_prep_doc(item_id: str, index: int) -> str | None:
    """준비함의 개발 산출물 Markdown 을 승인 전에 문서 모양(그림 포함)으로 본다."""
    prep = _sibling("prep_work")
    item = prep.get(item_id)
    files = (item or {}).get("files") or []
    if not item or not str(item.get("kind", "")).startswith("dev_") or not 0 <= index < len(files):
        return None
    folder = prep.item_dir(item).resolve()
    path = (folder / files[index]["path"]).resolve()
    if path.suffix.lower() != ".md" or folder not in path.parents or not path.is_file():
        return None
    title = files[index].get("title") or path.stem
    meta = f"승인 전 미리보기 · {item.get('label') or ''} · {item.get('status') or ''}"
    return _sibling("doc_html").render_doc(title, path.read_text(encoding="utf-8", errors="replace"), meta, folder)


def render_doc_html(kind: str, ident: str, version: str = "") -> str | None:
    import html as _html

    registry = _sibling("doc_registry")
    if kind in ("draft", "reply"):
        path = REPO_ROOT / "reports" / ("drafts" if kind == "draft" else "replies") / f"{ident}.md"
        if not path.is_file():
            return None
        entry = registry.history(registry.doc_id(path))
        text = path.read_text(encoding="utf-8", errors="replace")
    else:
        entry = registry.history(ident)
        if not entry:
            return None
        text = ""
        if version.isdigit():
            text = registry.snapshot_text(ident, int(version)) or ""
        elif Path(entry["local_path"]).is_file() and Path(entry["local_path"]).suffix.lower() in (".md", ".txt"):
            text = Path(entry["local_path"]).read_text(encoding="utf-8", errors="replace")
        text = text or f"# {entry['title']}\n\n미리보기를 지원하지 않는 형식입니다."
    meta = ""
    if entry:
        rows = "".join(
            f'<li><a href="/hub/doc/{entry["id"]}?v={i}">{_html.escape(h.get("at", "")[:16].replace("T", " "))}</a> '
            f'{_html.escape(h.get("action", ""))}, {_html.escape(AUTHOR_LABELS.get(h.get("by"), h.get("by", "")))}'
            + (f', +{h.get("added", 0)} -{h.get("removed", 0)}줄' if h.get("added") or h.get("removed") else "")
            + (f', {_html.escape(h.get("note", ""))}' if h.get("note") else "") + "</li>"
            for i, h in reversed(list(enumerate(entry.get("history") or []))))
        cloud = f'<p>Cloudflare: <a href="{_html.escape(entry["cloud_url"])}">{_html.escape(entry["cloud_url"])}</a></p>' if entry.get("cloud_url") else "<p>Cloudflare: 올리지 않음</p>"
        meta = (f'<aside class="hub-doc-meta"><p>{_html.escape(AUTHOR_LABELS.get(entry.get("author"), ""))}, 수정 {len(entry.get("history") or [])}회</p>'
                f'<p>로컬: <code>{_html.escape(entry["local_path"])}</code></p>{cloud}<h3>수정 히스토리</h3><ul>{rows}</ul></aside>')
    return render_markdown_page(entry["title"] if entry else ident, text, meta)


def render_markdown_page(title: str, text: str, aside: str = "") -> str:
    import html as _html

    from scripts.design_system import hub_head

    out, in_list = [], False
    for raw in text.splitlines():
        line = _html.escape(raw)
        if line.startswith("- "):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{line[2:]}</li>")
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        if line.startswith("### "):
            out.append(f"<h3>{line[4:]}</h3>")
        elif line.startswith("## "):
            out.append(f"<h2>{line[3:]}</h2>")
        elif line.startswith("# "):
            out.append(f"<h1>{line[2:]}</h1>")
        elif line.strip():
            out.append(f"<p>{line}</p>")
    if in_list:
        out.append("</ul>")
    head = hub_head(title)
    return head + '<body class="hub-body hub-weekly-page"><main class="hub-weekly">' + "\n".join(out) + aside + "</main></body></html>"


def render_hub_html() -> str:
    from scripts.design_system import THEME_BUTTON, hub_head

    return hub_head("킴스 허브") + HUB_BODY.replace("<!--THEME_BUTTON-->", THEME_BUTTON, 1)


HUB_BODY = r"""
<body class="hub-body">
<header class="hub-top">
  <div class="hub-brand">
    <svg class="hub-logo" viewBox="0 0 256 256" aria-hidden="true"><rect class="hub-logo-bg" x="8" y="8" width="240" height="240" rx="56"/><rect class="hub-logo-dot" x="150" y="40" width="66" height="66" rx="20"/><path class="hub-logo-k" d="M83.5 189H105.5V158.1L119.9 139.6L148.4 189H172.5L133 122.3L166.6 79H142.3L105.9 126.8H105.5V79H83.5Z"/></svg>
    <div>
      <h1 class="hub-title">킴스 허브</h1>
      <p class="hub-sub" id="hubSub">불러오는 중</p>
    </div>
  </div>
  <div class="hub-kpis" id="hubKpis" aria-label="오늘 상태"></div>
  <form class="hub-cmd" id="cmdForm" autocomplete="off" aria-label="허브에 말하기">
    <svg class="hub-btn-icon" viewBox="0 0 16 16" aria-hidden="true"><path d="M3 4.5l3.5 3.5L3 11.5"/><path d="M8.5 12h4.5"/></svg>
    <input class="hub-cmd-input" id="cmdInput" name="cmd" maxlength="2000" placeholder="허브에 말하기: 오늘 할 일, 다음 주 화요일 오후 반차" aria-label="허브에 말하기">
  </form>
  <nav class="hub-actions" aria-label="동작">
    <button class="hub-btn" id="btnChat" type="button" title="허브 챗 열기 (단축키 /)">
      <svg class="hub-btn-icon" viewBox="0 0 16 16" aria-hidden="true"><path d="M2.5 3.5h11v7h-6l-3 2.5v-2.5h-2z"/></svg>챗</button>
    <button class="hub-btn" id="btnPhone" type="button" title="폰 승인 포털 링크를 텔레그램(없으면 ntfy)으로 보냅니다">
      <svg class="hub-btn-icon" viewBox="0 0 16 16" aria-hidden="true"><rect x="4.5" y="1.5" width="7" height="13" rx="1.8"/><path d="M7 12h2"/></svg>폰 링크</button>
    <button class="hub-btn" id="btnRefresh" type="button">
      <svg class="hub-btn-icon" viewBox="0 0 16 16" aria-hidden="true"><path d="M13.5 8a5.5 5.5 0 1 1-1.7-4"/><path d="M12.4 1.6v2.8H9.6"/></svg>일정 새로고침</button>
    <a class="hub-btn hub-btn--quiet" href="/hub/report" title="프로젝트별 커밋 활동 리포트">
      <svg class="hub-btn-icon" viewBox="0 0 16 16" aria-hidden="true"><path d="M2.5 13.5h11"/><path d="M4.5 11V7.5M8 11V4M11.5 11V6.5"/></svg>리포트</a>
    <!--THEME_BUTTON-->
  </nav>
</header>
<main class="hub-grid">
  <section class="hub-card hub-area-gantt" aria-labelledby="ganttTitle">
    <div class="hub-card-head">
      <h2 class="hub-card-title" id="ganttTitle">일정</h2>
      <div class="hub-seg" role="group" aria-label="보기">
        <button class="hub-chip-btn" id="chipOpen" type="button" aria-pressed="true">진행 중</button>
        <button class="hub-chip-btn" id="chipAll" type="button" aria-pressed="false">전체</button>
      </div>
      <span class="hub-spacer"></span>
      <span class="hub-card-meta" id="ganttMeta"></span>
    </div>
    <div class="hub-chat-card hub-gantt-confirm" id="ganttCard" role="dialog" aria-label="날짜 변경 확인" hidden></div>
    <div class="hub-scroll" id="ganttBox"></div>
  </section>
  <section class="hub-card hub-area-today" aria-labelledby="todayTitle">
    <div class="hub-card-head"><h2 class="hub-card-title" id="todayTitle">오늘 할 일</h2><span class="hub-card-meta" id="todayMeta"></span></div>
    <div class="hub-scroll" id="todayBox"></div>
  </section>
  <section class="hub-card hub-area-approve" aria-labelledby="approveTitle">
    <div class="hub-card-head"><h2 class="hub-card-title" id="approveTitle">승인 대기</h2><span class="hub-card-meta">승인해야 Jira에 반영됩니다</span></div>
    <div class="hub-scroll" id="approveBox"></div>
  </section>
  <section class="hub-card hub-area-status" aria-labelledby="statusTitle">
    <div class="hub-card-head"><h2 class="hub-card-title" id="statusTitle">자동화 상태</h2></div>
    <div class="hub-scroll" id="statusBox"></div>
  </section>
</main>
<dialog class="hub-dialog" id="leaveDlg" aria-labelledby="leaveTitle">
  <div class="hub-dialog-head"><h2 class="hub-card-title" id="leaveTitle">연차·출장</h2><span class="hub-card-meta" id="leaveMeta"></span><span class="hub-spacer"></span>
    <button class="hub-btn hub-btn--quiet" type="button" data-year="-1" aria-label="이전 해">이전 해</button><button class="hub-btn hub-btn--quiet" type="button" data-year="1" aria-label="다음 해">다음 해</button>
    <button class="hub-btn" type="button" data-close>닫기</button></div>
  <div class="hub-leave-kpis" id="leaveKpis"></div>
  <div class="hub-year" id="leaveYear" aria-label="월별 근태 달력"></div>
  <div class="hub-scroll hub-dialog-list" id="leaveList"></div>
  <p class="hub-dialog-foot">파란 칸은 연차, 반만 칠한 칸은 반차와 반반차, 초록 칸은 출장, 점선은 결재 중입니다. 그룹웨어 홈이나 시행문서를 볼 때 확장이 본인이 기안한 근태 문서만 기록하니, 1년치를 채우려면 시행문서에서 기간을 1년으로 한 번 조회하세요.</p>
</dialog>
<dialog class="hub-dialog" id="docsDlg" aria-labelledby="docsTitle">
  <div class="hub-dialog-head"><h2 class="hub-card-title" id="docsTitle">문서 기록부</h2><span class="hub-card-meta" id="docsMeta"></span><span class="hub-spacer"></span>
    <button class="hub-btn hub-btn--quiet" type="button" id="btnDocScan">수정 확인</button><button class="hub-btn" type="button" data-close>닫기</button></div>
  <div class="hub-scroll hub-dialog-list" id="docsList"></div>
</dialog>
<aside class="hub-chat" id="chatPanel" aria-labelledby="chatTitle" hidden>
  <div class="hub-chat-head"><h2 class="hub-card-title" id="chatTitle">허브 챗</h2><span class="hub-card-meta">규칙으로 먼저, 필요할 때만 Gemini</span><span class="hub-spacer"></span>
    <button class="hub-btn hub-btn--quiet" type="button" id="chatClose">닫기</button></div>
  <ul class="hub-chat-log" id="chatLog" aria-live="polite"></ul>
  <div class="hub-chat-tips" aria-label="예시">
    <button class="hub-chat-tip" type="button" data-tip="오늘 할 일">오늘 할 일</button>
    <button class="hub-chat-tip" type="button" data-tip="지연된 작업">지연된 작업</button>
    <button class="hub-chat-tip" type="button" data-tip="이번 주 커밋">이번 주 커밋</button>
    <button class="hub-chat-tip" type="button" data-tip="승인 대기">승인 대기</button>
    <button class="hub-chat-tip" type="button" data-tip="연차 몇 개 남았어">연차 현황</button>
    <button class="hub-chat-tip" type="button" data-tip="안 읽은 메일 요약해줘">안 읽은 메일 요약</button>
    <button class="hub-chat-tip" type="button" data-tip="결재 문서 목록">결재 문서</button>
    <button class="hub-chat-tip" type="button" data-tip="방문 일정">방문 일정</button>
    <button class="hub-chat-tip" type="button" data-tip="도움말">도움말</button>
  </div>
  <form class="hub-chat-form" id="chatForm" autocomplete="off">
    <input class="hub-chat-input" id="chatInput" maxlength="2000" placeholder="예: 내일 오후 2시 그린코어 방문, 다음 주 화요일 오후 반차" aria-label="챗 입력">
    <button class="hub-btn hub-btn--primary" type="submit">보내기</button>
  </form>
</aside>
<div class="hub-toast" id="toast" role="status" aria-live="polite"></div>
<script>
(function () {
  var state = { data: null, onlyOpen: true };
  var SVGNS = 'http://www.w3.org/2000/svg';
  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function toast(msg) {
    var t = $('toast'); t.textContent = msg; t.classList.add('hub-toast--show');
    clearTimeout(toast._t); toast._t = setTimeout(function () { t.classList.remove('hub-toast--show'); }, 3500);
  }
  function parseDay(s) { if (!s) return null; var p = s.split('-'); return new Date(+p[0], +p[1] - 1, +p[2]); }
  function iso(d) { return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); }
  function addDays(d, n) { var x = new Date(d); x.setDate(x.getDate() + n); return x; }
  function mmdd(s) { return s ? (+s.slice(5, 7)) + '월 ' + (+s.slice(8, 10)) + '일' : '-'; }
  function md(s) { return s ? (+s.slice(5, 7)) + '/' + (+s.slice(8, 10)) : '-'; }
  function timeAgo(s) {
    if (!s) return '기록 없음';
    var diff = (Date.now() - new Date(s).getTime()) / 60000;
    if (isNaN(diff)) return s;
    if (diff < 1) return '방금';
    if (diff < 60) return Math.round(diff) + '분 전';
    if (diff < 1440) return Math.round(diff / 60) + '시간 전';
    return Math.round(diff / 1440) + '일 전';
  }
  function isOverdue(it, today) { return it.type === 'task' && it.status !== 'done' && it.end && it.end < today; }
  function el(tag, attrs, parent) {
    var n = document.createElementNS(SVGNS, tag);
    Object.keys(attrs || {}).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    if (parent) parent.appendChild(n);
    return n;
  }

  function renderKpis(d) {
    var s = (d.schedule && d.schedule.stats) || {};
    var approvals = (d.changes_pending || []).length + (d.mail_requests || []).filter(function (q) { return q.status !== 'review'; }).length;
    var items = [
      ['지연', s.overdue || 0, (s.overdue || 0) > 0 ? 'red' : ''],
      ['오늘 마감', s.due_today || 0, (s.due_today || 0) > 0 ? 'amber' : ''],
      ['진행 중', s.open_tasks || 0, (s.open_tasks || 0) > 0 ? 'beam' : ''],
      ['승인 대기', approvals, approvals > 0 ? 'amber' : '']
    ];
    $('hubKpis').innerHTML = items.map(function (k) {
      return '<div class="hub-kpi' + (k[2] ? ' hub-kpi--' + k[2] : '') + '"><span class="hub-lamp" aria-hidden="true"></span>' +
        '<span class="hub-kpi-label">' + esc(k[0]) + '</span><span class="hub-kpi-num">' + esc(k[1]) + '</span></div>';
    }).join('');
    var gen = d.schedule && d.schedule.generated_at;
    $('hubSub').textContent = gen ? 'Jira 일정 ' + timeAgo(gen) + ' 기준' : 'Jira 일정을 아직 가져오지 않았습니다';
  }

  function renderGantt(d) {
    var box = $('ganttBox'); box.innerHTML = '';
    var sched = d.schedule || {}; var today = d.today; var all = sched.items || [];
    var items = all.filter(function (it) { return it.start || it.end; });
    if (state.onlyOpen) items = items.filter(function (it) { return it.status !== 'done' || it.type === 'epic'; });
    if (!items.length) {
      box.innerHTML = '<p class="hub-empty">표시할 일정이 없습니다. 일정 새로고침을 누르면 Jira에서 가져옵니다.</p>';
      $('ganttMeta').textContent = '';
      return;
    }
    var groups = {}; var order = [];
    items.forEach(function (it) {
      var g = it.epic_key || '_none';
      if (!groups[g]) { groups[g] = { epic: null, tasks: [], title: it.epic_summary || '큰틀 없음' }; order.push(g); }
      if (it.type === 'epic') groups[g].epic = it; else groups[g].tasks.push(it);
    });
    order = order.filter(function (g) { return groups[g].tasks.length || groups[g].epic; });
    if (state.onlyOpen) order = order.filter(function (g) { return groups[g].tasks.length; });
    order.sort(function (a, b) {
      var ea = groups[a].tasks.map(function (t) { return t.end || '9999'; }).sort()[0] || '9999';
      var eb = groups[b].tasks.map(function (t) { return t.end || '9999'; }).sort()[0] || '9999';
      return ea < eb ? -1 : 1;
    });
    var rows = [];
    order.forEach(function (g) {
      var grp = groups[g];
      rows.push({ kind: 'epic', item: grp.epic, key: grp.epic ? grp.epic.key : '', text: grp.epic ? grp.epic.summary : grp.title });
      grp.tasks.sort(function (a, b) { return (a.start || a.end) < (b.start || b.end) ? -1 : 1; });
      grp.tasks.forEach(function (t) { rows.push({ kind: 'task', item: t, key: t.key, text: t.summary }); });
    });
    var t0 = parseDay(today);
    var starts = rows.filter(function (r) { return r.item; }).map(function (r) { return parseDay(r.item.start || r.item.end); });
    var ends = rows.filter(function (r) { return r.item; }).map(function (r) { return parseDay(r.item.end || r.item.start); });
    var lo = new Date(Math.min.apply(null, starts.concat([addDays(t0, -7)])));
    var hi = new Date(Math.max.apply(null, ends.concat([addDays(t0, 21)])));
    if (lo < addDays(t0, -30)) lo = addDays(t0, -30);
    if (hi > addDays(t0, 90)) hi = addDays(t0, 90);
    var labelW = 260, rowH = 26, top = 30;
    var width = Math.max(box.clientWidth || 800, 640);
    var chartW = width - labelW - 8;
    var span = (hi - lo) / 86400000 + 1;
    var dayW = chartW / span;
    var bottom = top + rows.length * rowH;
    function X(day) { var v = (day - lo) / 86400000; return labelW + Math.max(0, Math.min(span, v)) * dayW; }
    var svg = el('svg', { 'class': 'hub-gantt', width: width, height: bottom + 6, role: 'img', 'aria-label': '일정 간트차트' }, box);
    for (var dd = new Date(lo); dd <= hi; dd = addDays(dd, 1)) {
      if (dd.getDay() === 0 || dd.getDay() === 6) el('rect', { x: X(dd), y: 18, width: dayW, height: bottom - 18, 'class': 'hub-gantt-weekend' }, svg);
      if (dd.getDate() === 1 || +dd === +lo) {
        var mt = el('text', { x: X(dd) + 4, y: 12, 'class': 'hub-gantt-month' }, svg); mt.textContent = (dd.getMonth() + 1) + '월';
      }
      if (dd.getDay() === 1) el('line', { x1: X(dd), x2: X(dd), y1: 18, y2: bottom, 'class': 'hub-gantt-grid' }, svg);
    }
    rows.forEach(function (r, i) {
      var y = top + i * rowH;
      if (r.kind === 'epic' && i > 0) el('line', { x1: 0, x2: width, y1: y, y2: y, 'class': 'hub-gantt-row-line' }, svg);
      var tx = el('text', { x: r.kind === 'epic' ? 2 : 14, y: y + 17, 'class': 'hub-gantt-label' + (r.kind === 'epic' ? ' hub-gantt-label--epic' : '') }, svg);
      var keySpan = el('tspan', { 'class': 'hub-gantt-key' }, tx); keySpan.textContent = r.key ? r.key + '  ' : '';
      var room = r.key ? 26 : 34;
      var main = el('tspan', {}, tx); main.textContent = r.text.length > room ? r.text.slice(0, room - 1) + '…' : r.text;
      var it = r.item; if (!it) return;
      var s = parseDay(it.start || it.end), e = addDays(parseDay(it.end || it.start), 1);
      var cls = r.kind === 'epic' ? 'epic' : (isOverdue(it, today) ? 'overdue' : it.status);
      var h = r.kind === 'epic' ? 4 : 10;
      var bar = el('rect', { x: X(s), y: y + (rowH - h) / 2, width: Math.max(6, X(e) - X(s)), height: h, 'class': 'hub-bar hub-bar--' + cls }, svg);
      var tip = el('title', {}, bar);
      tip.textContent = it.key + ' ' + it.summary + '\n' + (it.start || '?') + ' ~ ' + (it.end || '?') + '\n' + (it.status_name || it.status);
      if (r.kind === 'task' && it.status !== 'done' && it.start && it.end) {
        ganttDrag(svg, bar, it, s, e, X, dayW, y);
      } else if (it.url) {
        bar.addEventListener('click', function () { window.open(it.url, '_blank', 'noopener'); });
        bar.classList.add('hub-bar--link');
      }
    });
    var tx0 = X(t0) + dayW / 2;
    el('line', { x1: tx0, x2: tx0, y1: 18, y2: bottom, 'class': 'hub-gantt-today' }, svg);
    el('rect', { x: tx0 - 15, y: 2, width: 30, height: 15, rx: 4, 'class': 'hub-gantt-today-flag' }, svg);
    var tt = el('text', { x: tx0, y: 13, 'text-anchor': 'middle', 'class': 'hub-gantt-today-text' }, svg); tt.textContent = '오늘';
    $('ganttMeta').textContent = md(iso(lo)) + '–' + md(iso(hi)) + ', 막대를 끌면 날짜 변경 제안, 누르면 Jira';
  }

  // 간트 막대 끌기: 가운데를 끌면 기간을 옮기고, 오른쪽 끝을 끌면 마감만 바꾼다. 놓으면 확인 카드 → 승인 대기에 제안.
  function ganttDrag(svg, bar, it, s, e, X, dayW, y) {
    var label = null;
    bar.classList.add('hub-bar--drag');
    bar.addEventListener('pointermove', function (ev) {
      if (bar.__drag) return;
      var box = bar.getBoundingClientRect();
      bar.classList.toggle('hub-bar--resize', box.right - ev.clientX < 8);
    });
    bar.addEventListener('pointerdown', function (ev) {
      var box = bar.getBoundingClientRect();
      bar.__drag = { x0: ev.clientX, mode: box.right - ev.clientX < 8 ? 'end' : 'move', shift: 0 };
      bar.setPointerCapture(ev.pointerId);
      bar.classList.add('hub-bar--dragging');
      state.ganttHold = true;
    });
    bar.addEventListener('pointermove', function (ev) {
      var dg = bar.__drag; if (!dg) return;
      dg.shift = Math.round((ev.clientX - dg.x0) / dayW);
      var ns = dg.mode === 'move' ? addDays(s, dg.shift) : s;
      var ne = addDays(e, dg.shift);
      if (ne <= ns) ne = addDays(ns, 1);
      bar.setAttribute('x', X(ns)); bar.setAttribute('width', Math.max(6, X(ne) - X(ns)));
      if (!label) label = el('text', { y: y + 4, 'class': 'hub-gantt-drag-label' }, svg);
      label.setAttribute('x', X(ns));
      label.textContent = md(iso(ns)) + '–' + md(iso(addDays(ne, -1)));
    });
    bar.addEventListener('pointerup', function () {
      var dg = bar.__drag; bar.__drag = null;
      bar.classList.remove('hub-bar--dragging');
      if (!dg || dg.shift === 0) {
        state.ganttHold = false;
        if (label) { label.remove(); label = null; }
        if (dg && it.url) window.open(it.url, '_blank', 'noopener');
        return;
      }
      var ns = dg.mode === 'move' ? addDays(s, dg.shift) : s;
      var ne = addDays(addDays(e, dg.shift), -1);
      if (ne < ns) ne = ns;
      ganttConfirm(it, iso(ns), iso(ne));
    });
  }
  function ganttConfirm(it, start, end) {
    var card = $('ganttCard');
    card.hidden = false;
    card.innerHTML = '<strong class="hub-chat-card-title">' + esc(it.key) + ' 날짜 바꾸기: ' + esc(md(it.start) + '–' + md(it.end)) + ' → ' + esc(md(start) + '–' + md(end)) + '</strong>' +
      '<p class="hub-chat-card-detail">' + esc(it.summary) + '. 승인 대기에 올리고, 승인하면 Jira에 반영합니다.</p>' +
      '<div class="hub-cmd-actions"><button class="hub-btn hub-btn--primary" type="button" id="ganttOk">승인 대기에 올리기</button>' +
      '<button class="hub-btn hub-btn--quiet" type="button" id="ganttNo">취소</button></div>';
    $('ganttOk').onclick = function () {
      this.disabled = true;
      post('/api/changes', { key: it.key, type: 'dates', start: start, end: end, source: 'gantt', summary: it.summary }).then(function (res) {
        toast(res.ok ? it.key + ' 날짜 변경을 승인 대기에 올렸습니다' : ('올리지 못했습니다: ' + (res.error || '')));
        ganttClose(); load();
      }).catch(function () { toast('허브 서버에 연결할 수 없습니다'); ganttClose(); });
    };
    $('ganttNo').onclick = function () { ganttClose(); if (state.data) renderGantt(state.data); };
  }
  function ganttClose() { var card = $('ganttCard'); card.hidden = true; card.innerHTML = ''; state.ganttHold = false; }

  function progressOf(key) { return (((state.data || {}).progress || {}).tasks || {})[key] || null; }
  function progressChip(key) {
    var p = progressOf(key); if (!p) return '';
    var cls = p.state === 'behind' || p.state === 'late' ? ' hub-progress--warn' : '';
    return '<span class="hub-item-sub hub-progress' + cls + '" title="' + esc(p.text + (p.last_commit ? ', 마지막 커밋 ' + p.last_commit : '') + (p.projects && p.projects.length ? ', ' + p.projects.join(', ') : '')) + '">' + esc(p.text) + '</span>';
  }
  function itemRow(it, extraCls, sub) {
    var key = it.url ? '<a class="hub-item-key hub-link" href="' + esc(it.url) + '" target="_blank" rel="noopener">' + esc(it.key) + '</a>'
                     : '<span class="hub-item-key">' + esc(it.key) + '</span>';
    return '<li class="hub-item ' + (extraCls || '') + '">' + key + '<span class="hub-item-text">' + esc(it.summary) +
      (sub ? '<span class="hub-item-sub">' + esc(sub) + '</span>' : '') + progressChip(it.key) + '</span><span class="hub-chip">' + esc(it.status_name || it.status) + '</span></li>';
  }

  function renderToday(d) {
    var box = $('todayBox'); var today = d.today; var items = ((d.schedule || {}).items || []).filter(function (it) { return it.type === 'task' && it.status !== 'done'; });
    var week = iso(addDays(parseDay(today), 7));
    var overdue = items.filter(function (it) { return it.end && it.end < today; });
    var due = items.filter(function (it) { return it.end === today; });
    var soon = items.filter(function (it) { return it.end > today && it.end <= week; });
    var missing = items.filter(function (it) { return !it.start || !it.end; });
    var html = '';
    function section(title, list, cls, subFn) {
      if (!list.length) return '';
      return '<div class="hub-section-label">' + esc(title) + '<span class="hub-section-count">' + list.length + '</span></div><ul class="hub-list">' +
        list.map(function (it) { return itemRow(it, cls, subFn(it)); }).join('') + '</ul>';
    }
    html += section('지연', overdue, 'hub-item--overdue', function (it) { return mmdd(it.end) + ' 마감' + (it.project ? ', ' + it.project : ''); });
    html += section('오늘 마감', due, 'hub-item--today', function (it) { return it.project || it.epic_summary || ''; });
    var risks = ((d.deadline_risk || {}).items || []);
    if (risks.length) {
      html += '<div class="hub-section-label">마감 위험<span class="hub-section-count">' + risks.length + '</span></div><ul class="hub-list">' + risks.map(function (r) {
        var key = r.url ? '<a class="hub-item-key hub-link" href="' + esc(r.url) + '" target="_blank" rel="noopener">' + esc(r.key) + '</a>' : '<span class="hub-item-key">' + esc(r.key) + '</span>';
        return '<li class="hub-item ' + (r.level === 'high' ? 'hub-item--overdue' : 'hub-item--today') + '">' + key + '<span class="hub-item-text">' + esc(r.summary) +
          '<span class="hub-item-sub">' + esc(mmdd(r.end) + ' 마감, ' + r.reason) + '</span></span><span></span></li>';
      }).join('') + '</ul>';
    }
    html += section('이번 주', soon, '', function (it) { return mmdd(it.end) + ' 마감' + (it.project ? ', ' + it.project : ''); });
    html += section('날짜 없음', missing, '', function () { return 'Jira에 시작일과 종료일을 넣어 주세요'; });
    var overload = ((d.schedule || {}).alerts || {}).overload || [];
    if (overload.length) {
      html += '<div class="hub-section-label">겹치는 날<span class="hub-section-count">' + overload.length + '</span></div><ul class="hub-list">' + overload.slice(0, 5).map(function (o) {
        return '<li class="hub-item hub-item--today"><span class="hub-item-key">' + esc(md(o.date)) + '</span><span class="hub-item-text">작업 ' + esc(o.count) + '개가 동시에 진행됩니다</span><span></span></li>';
      }).join('') + '</ul>';
    }
    var drafts = d.drafts || [];
    if (drafts.length) {
      html += '<div class="hub-section-label">문서 초안<span class="hub-section-count">' + drafts.length + '</span></div><ul class="hub-list">' + drafts.slice(0, 5).map(function (x) {
        return '<li class="hub-item"><span class="hub-item-key">' + esc(x.key) + '</span><span class="hub-item-text">' + esc(x.title) + '<span class="hub-item-sub">' + esc(x.updated_at.replace('T', ' ')) + ' 작성, 확인 후 고쳐 쓰세요</span></span>' +
          '<a class="hub-btn hub-btn--quiet" href="/hub/draft/' + encodeURIComponent(x.key) + '" target="_blank" rel="noopener">열기</a></li>';
      }).join('') + '</ul>';
    }
    $('todayMeta').textContent = (overdue.length + due.length + soon.length) ? (overdue.length + due.length + soon.length) + '건' : '';
    box.innerHTML = html || '<p class="hub-empty">이번 주에 마감되는 작업이 없습니다.</p>';
  }

  function renderApprovals(d) {
    var box = $('approveBox'); var changes = d.changes_pending || []; var html = '';
    if (changes.length) {
      html += '<ul class="hub-list">' + changes.map(function (c) {
        var what = c.type === 'complete' ? '완료로 바꾸기' : (c.type === 'comment' ? '댓글 달기: ' + String(c.text || '').split('\n').slice(1, 3).join(' ').slice(0, 80) : '마감 ' + md(c.current_end) + ' → ' + md(c.end));
        var origin = { extension: '메일 확장 일정에서', weekly: '주간보고 초안에서', gantt: '간트에서', chat: '챗에서' }[c.source] || (c.source || '');
        var err = c.status === 'failed' ? '실패한 이유: ' + c.error : '';
        return '<li class="hub-item' + (c.status === 'failed' ? ' hub-item--overdue' : '') + '"><span class="hub-item-key">' + esc(c.key) + '</span><span class="hub-item-text">' + esc(c.summary) +
          '<span class="hub-item-sub">' + esc(err || (what + (origin ? ', ' + origin : ''))) + '</span></span>' +
          '<span class="hub-item-actions"><button class="hub-btn hub-btn--ok" type="button" data-approve="' + esc(c.id) + '">승인</button>' +
          '<button class="hub-btn hub-btn--quiet" type="button" data-reject="' + esc(c.id) + '">거절</button></span></li>';
      }).join('') + '</ul>';
    }
    var reqs = d.mail_requests || [];
    if (reqs.length) {
      html += '<div class="hub-section-label">메일에서 온 요청<span class="hub-section-count">' + reqs.length + '</span></div><ul class="hub-list">' + reqs.map(function (q) {
        var sub = (q.sender ? q.sender + ', ' : '') + (q.due ? md(q.due) + '까지' : '마감 미정') + (q.status === 'review' ? ', Claude가 요청인지 확인 중' : '') + (q.status === 'failed' ? ', 실패: ' + (q.error || '') : '');
        return '<li class="hub-item' + (q.status === 'failed' ? ' hub-item--overdue' : '') + '"><span class="hub-item-key">메일</span><span class="hub-item-text">' + esc(q.summary || q.subject) +
          '<span class="hub-item-sub">' + esc(sub) + '</span></span><span class="hub-item-actions">' +
          (q.status === 'review' ? '' : '<button class="hub-btn hub-btn--ok" type="button" data-mailreq="' + esc(q.id) + '" data-act="approve" title="승인하면 Jira 작업을 만듭니다">작업 만들기</button>') +
          '<button class="hub-btn hub-btn--quiet" type="button" data-mailreq="' + esc(q.id) + '" data-act="dismiss">무시</button></span></li>';
      }).join('') + '</ul>';
    }
    var replies = d.replies || [];
    if (replies.length) {
      html += '<div class="hub-section-label">완료 회신 초안<span class="hub-section-count">' + replies.length + '</span></div><ul class="hub-list">' + replies.slice(0, 5).map(function (r) {
        return '<li class="hub-item"><span class="hub-item-key">' + esc(r.key) + '</span><span class="hub-item-text">' + esc(r.title) + '<span class="hub-item-sub">보내기 전에 확인하세요, ' + esc(r.updated_at.replace('T', ' ')) + '</span></span>' +
          '<a class="hub-btn hub-btn--quiet" href="/hub/reply/' + encodeURIComponent(r.key) + '" target="_blank" rel="noopener">열기</a></li>';
      }).join('') + '</ul>';
    }
    box.innerHTML = html || '<p class="hub-empty">승인할 항목이 없습니다. 메일 확장에서 Jira 일정을 바꾸면 여기에 쌓입니다.</p>';
  }

  function meter(pct) {
    var cls = pct >= 100 ? ' hub-meter-bar--danger' : (pct >= 80 ? ' hub-meter-bar--warn' : '');
    return '<svg class="hub-gantt" height="10" role="img" aria-label="사용률 ' + pct + '%"><rect x="0.5" y="1.5" width="99%" height="7" rx="3.5" class="hub-meter-track"></rect>' +
      '<rect x="0.5" y="1.5" width="' + Math.max(0, Math.min(99, pct)) + '%" height="7" rx="3.5" class="hub-meter-bar' + cls + '"></rect></svg>';
  }

  function renderStatus(d) {
    var r = d.refresh_status || {}; var c = d.calendar_status || {}; var u = d.usage || {}; var p = d.portal || {};
    var pct = u.budget ? Math.round((u.today_tokens || 0) * 100 / u.budget) : 0;
    var maxTok = Math.max.apply(null, (u.days || []).map(function (x) { return x.tokens; }).concat([1]));
    var bars = (u.days || []).map(function (x, i, arr) {
      var h = Math.round(x.tokens * 30 / maxTok) + 2;
      return '<rect x="' + (i * 100 / arr.length + 1) + '%" y="' + (34 - h) + '" width="' + (100 / arr.length - 2) + '%" height="' + h + '" rx="2" class="' +
        (i === arr.length - 1 ? 'hub-usage-bar hub-usage-bar--today' : 'hub-usage-bar') + '"><title>' + esc(x.date + ' ' + x.tokens.toLocaleString() + ' 토큰, ' + x.calls + '회') + '</title></rect>';
    }).join('');
    var calLabel = c.calendar_kind === 'dedicated' ? '전용 캘린더' : (c.calendar_kind === 'primary' ? '기본 캘린더 (전용 캘린더 권한 전)' : '');
    var rows = [
      ['일정 갱신', r.ok === false ? (r.error || '실패') + (r.last_success_at ? ' (마지막 성공 ' + timeAgo(r.last_success_at) + ')' : '') : (r.finished_at ? timeAgo(r.finished_at) + ' 성공' : '아직 실행 안 됨'), r.ok === false ? 'hub-chip--danger' : (r.finished_at ? 'hub-chip--ok' : 'hub-chip--warn'), r.error_detail || ''],
      ['캘린더', c.received_at ? (c.ok ? timeAgo(c.last_sync_at || c.received_at) + ' 동기화' + (calLabel ? ', ' + calLabel : '') : '실패: ' + (c.error || '')) : '메일 확장에서 아직 동기화하지 않음', c.ok ? 'hub-chip--ok' : 'hub-chip--warn'],
      ['Claude 작업', (d.claude_jobs && d.claude_jobs.preference === 'claude') ? ('대기 ' + (d.claude_jobs.pending || 0) + '건, 오늘 처리 ' + (d.claude_jobs.done_today || 0) + '건') : 'Gemini 우선 (.env AUTOREPORT_LLM_PREFERENCE)', (d.claude_jobs && d.claude_jobs.pending) ? 'hub-chip--warn' : 'hub-chip--ok'],
      ['활동 기록', d.activity_today ? '오늘 ' + d.activity_today + '건 (메일 확장)' : '오늘 기록 없음', d.activity_today ? 'hub-chip--ok' : ''],
      ['주간보고', (d.weekly && d.weekly.week) ? d.weekly.week + ' 초안, 대상 ' + d.weekly.items + '건' : '금요일 15시에 자동 작성', (d.weekly && d.weekly.week) ? 'hub-chip--ok' : '', '', (d.weekly && d.weekly.week) ? '/hub/weekly' : ''],
      ['메일 기록', (d.mail_log && d.mail_log.count) ? d.mail_log.count.toLocaleString() + '통 기록, 오늘 ' + (d.mail_log.today || 0) + '통' + (d.mail_log.box_total ? ' (받은메일함 ' + d.mail_log.box_total.toLocaleString() + '통)' : '') : '메일함 목록을 열면 쌓입니다', (d.mail_log && d.mail_log.count) ? 'hub-chip--ok' : '', '', (d.mail_log && d.mail_log.count) ? '/api/mails?days=7' : ''],
      ['연차', leaveLine(d.leave || {}), (d.leave && d.leave.items && d.leave.items.length) ? 'hub-chip--ok' : '', '', '', 'leave'],
      ['문서', (d.docs || []).length ? '최근 ' + (d.docs || []).length + '건, ' + timeAgo((d.docs[0] || {}).updated_at) + ' 수정' : '기록된 문서 없음', (d.docs || []).length ? 'hub-chip--ok' : '', '', '', 'docs'],
      ['폰 알림', d.ntfy_enabled ? '켜짐' : '꺼짐, .env 의 NTFY_TOPIC 필요', d.ntfy_enabled ? 'hub-chip--ok' : 'hub-chip--warn'],
      ['폰·워치 승인', !p.enabled ? '꺼짐, scripts\\setup_portal.cmd 실행' : (p.ok === false ? (p.error || '실패') : (p.last_sync_at ? timeAgo(p.last_sync_at) + ' 동기화' + (p.telegram ? ', 텔레그램 연결' : '') : '첫 동기화 대기')),
        !p.enabled ? 'hub-chip--warn' : (p.ok === false ? 'hub-chip--danger' : 'hub-chip--ok')]
    ];
    $('statusBox').innerHTML =
      '<div class="hub-stat-row"><span class="hub-stat-label">LLM 오늘</span><span class="hub-stat-value">' + (u.today_tokens || 0).toLocaleString() + ' / ' + (u.budget || 0).toLocaleString() + ' 토큰, ' + (u.today_calls || 0) + '회</span></div>' +
      meter(pct) +
      '<svg class="hub-gantt" height="36" role="img" aria-label="최근 7일 LLM 사용량">' + bars + '</svg>' +
      rows.map(function (x) {
        var tag = x[5] ? 'button' : (x[4] ? 'a' : 'span');
        return '<div class="hub-stat-row"><span class="hub-stat-label">' + esc(x[0]) + '</span><' + tag + ' class="hub-chip ' + x[2] + '"' + (x[5] ? ' type="button" data-open="' + x[5] + '"' : '') +
          (x[3] ? ' title="' + esc(x[3]) + '"' : '') + (x[4] ? ' href="' + esc(x[4]) + '" target="_blank" rel="noopener"' : '') + '>' + esc(x[1]) + '</' + tag + '></div>';
      }).join('');
  }

  function days(n) { return (Math.round(n * 100) / 100) + '일'; }
  function leaveLine(l) {
    if (!l || !l.items || !l.items.length) return '기록 없음, 눌러서 보기';
    var t = l.total_days ? '연차 ' + days(l.total_days) + ' 중 ' + days(l.used_days) + ' 사용' : '연차 ' + days(l.used_days) + ' 사용';
    return t + (l.trip_count ? ', 출장 ' + l.trip_count + '회' : '');
  }
  function renderLeave(l) {
    $('leaveTitle').textContent = l.year + '년 연차·출장';
    $('leaveMeta').textContent = l.official ? '인사 자료 ' + md(l.official.data_until || l.official.basis) + '까지 잔여 ' + days(l.official.remaining) + (l.official.after_basis ? ', 그 뒤 결재 ' + days(l.official.after_basis) + ' 반영' : '') : (l.items.length ? '문서 ' + l.items.length + '건' : '');
    var k = [['사용', days(l.used_days) + (l.scheduled_days ? ' (+예정 ' + days(l.scheduled_days) + ')' : '')], ['남음', l.remaining_days == null ? '총 연차 미설정' : days(l.remaining_days)], ['결재 중', days(l.pending_days)], ['출장', l.trip_count + '회, ' + l.trip_days + '일']];
    $('leaveKpis').innerHTML = k.map(function (x) { return '<div class="hub-leave-kpi"><span class="hub-stat-label">' + esc(x[0]) + '</span><strong>' + esc(x[1]) + '</strong></div>'; }).join('');
    var byDay = {};
    l.items.forEach(function (r) { var d0 = parseDay(r.date), d1 = parseDay(r.end || r.date); for (var d = d0; d <= d1; d = addDays(d, 1)) { byDay[iso(d)] = r; } });
    var html = '';
    for (var m = 0; m < 12; m++) {
      var first = new Date(l.year, m, 1), n = new Date(l.year, m + 1, 0).getDate();
      html += '<div class="hub-month"><span class="hub-month-label">' + (m + 1) + '월</span><div class="hub-month-grid">';
      for (var i = 0; i < first.getDay(); i++) html += '<span class="hub-day hub-day--pad"></span>';
      for (var dd = 1; dd <= n; dd++) {
        var key = iso(new Date(l.year, m, dd)), r = byDay[key], wk = new Date(l.year, m, dd).getDay();
        var cls = r ? ' hub-day--' + (r.kind === 'trip' ? 'trip' : (r.kind.indexOf('quarter') === 0 ? 'quarter' : (r.kind.indexOf('half') === 0 ? 'half' : 'annual'))) + (r.status === 'pending' ? ' hub-day--pending' : '') : ((wk === 0 || wk === 6) ? ' hub-day--weekend' : '');
        html += '<span class="hub-day' + cls + '"' + (r ? ' title="' + esc(key + ' ' + r.label + (r.status === 'pending' ? ' (결재 중)' : '')) + '"' : '') + '></span>';
      }
      html += '</div></div>';
    }
    $('leaveYear').innerHTML = html;
    $('leaveList').innerHTML = l.items.length ? '<ul class="hub-list">' + l.items.slice().reverse().map(function (r) {
      return '<li class="hub-item' + (r.status === 'pending' ? ' hub-item--today' : '') + '"><span class="hub-item-key">' + esc(md(r.date)) + (r.end && r.end !== r.date ? '~' + esc(md(r.end)) : '') + '</span><span class="hub-item-text">' + esc(r.label) +
        '<span class="hub-item-sub">' + (r.status === 'pending' ? '결재 중' : '승인') + (r.days ? ', ' + days(r.days) : '') + (r.calendar ? ', 캘린더 등록됨' : '') + '</span></span><span></span></li>';
    }).join('') + '</ul>' : '<p class="hub-empty">아직 기록이 없습니다. 그룹웨어 시행문서를 한 번 열어 주세요.</p>';
  }
  function openLeave(year) {
    state.leaveYear = year || (state.data && state.data.leave && state.data.leave.year) || new Date().getFullYear();
    fetch('/api/leave?year=' + state.leaveYear, { cache: 'no-store' }).then(function (r) { return r.json(); }).then(function (l) { renderLeave(l); if (!$('leaveDlg').open) $('leaveDlg').showModal(); });
  }
  var AUTHORS = { me: '직접 작성', claude: 'Claude 작성', together: '함께 작성' };
  function openDocs() {
    fetch('/api/docs', { cache: 'no-store' }).then(function (r) { return r.json(); }).then(function (res) {
      var docs = res.docs || [];
      $('docsMeta').textContent = docs.length ? docs.length + '건' : '';
      $('docsList').innerHTML = docs.length ? '<ul class="hub-list">' + docs.map(function (x) {
        return '<li class="hub-item' + (x.missing ? ' hub-item--overdue' : '') + '"><span class="hub-item-key">' + esc(AUTHORS[x.author] || '') + '</span><span class="hub-item-text"><a class="hub-link" href="/hub/doc/' + esc(x.id) + '" target="_blank" rel="noopener">' + esc(x.title) + '</a>' +
          '<span class="hub-item-sub">' + esc(x.local_path) + '</span><span class="hub-item-sub">' + (x.cloud_url ? 'Cloudflare ' + esc(x.cloud_url) + ', ' : '') + esc((x.updated_at || '').replace('T', ' ').slice(0, 16)) + ' 수정, ' + x.versions + '판' + (x.missing ? ', 파일 없음' : '') + '</span></span>' +
          '<button class="hub-btn hub-btn--quiet" type="button" data-copy="' + esc(x.local_path) + '">경로 복사</button></li>';
      }).join('') + '</ul>' : '<p class="hub-empty">아직 기록된 문서가 없습니다. 초안이나 주간보고가 만들어지면 자동으로 쌓입니다.</p>';
      if (!$('docsDlg').open) $('docsDlg').showModal();
    });
  }
  var chat = { history: [], busy: false, loaded: false };
  function chatFmt(text) {
    return esc(text).split('\n').filter(function (line, i, all) { return !(/^\s*-{3,}\s*$/.test(line)); }).map(function (line) {
      var head = line.match(/^\s*#{1,6}\s+(.*)$/);
      if (head) line = '<strong>' + head[1] + '</strong>';
      line = line.replace(/^(\s*)[*-]\s+/, '$1• ');
      return line.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
    }).join('\n').replace(/https:\/\/[^\s<]+/g, function (url) {
      var label = /^https:\/\/map\.kakao\.com\//.test(url) ? '카카오맵' : (url.length > 48 ? url.slice(0, 45) + '…' : url);
      return '<a class="hub-chat-link" href="' + url + '" target="_blank" rel="noopener">' + label + '</a>';
    }).replace(/(^|[\s(])(\/hub\/[a-z\/]+)/g, '$1<a class="hub-chat-link" href="$2" target="_blank" rel="noopener">$2</a>');
  }
  function chatCardHtml(c) {
    return '<div class="hub-chat-card" data-card="' + esc(c.id) + '"><strong class="hub-chat-card-title">' + esc(c.title) + '</strong>' +
      '<p class="hub-chat-card-detail">' + esc(c.detail) + '</p>' +
      (c.warnings && c.warnings.length ? '<p class="hub-cmd-warn">' + esc(c.warnings.join(', ')) + '</p>' : '') +
      '<div class="hub-cmd-actions"><button class="hub-btn hub-btn--primary" type="button" data-card-ok="' + esc(c.id) + '">' + esc(c.button) + '</button>' +
      '<button class="hub-btn hub-btn--quiet" type="button" data-card-no="' + esc(c.id) + '">취소</button></div></div>';
  }
  function chatAppend(role, text, cards, via) {
    var li = document.createElement('li');
    li.className = 'hub-chat-msg hub-chat-msg--' + role;
    li.innerHTML = '<div class="hub-chat-bubble">' + chatFmt(text) + '</div>' + (cards || []).map(chatCardHtml).join('') +
      (via === 'gemini' ? '<span class="hub-chat-via">Gemini가 허브 기능을 골라 답했습니다</span>' : '');
    $('chatLog').appendChild(li);
    li.scrollIntoView({ block: 'end' });
    return li;
  }
  function chatOpen(focus) {
    $('chatPanel').hidden = false;
    document.body.classList.add('hub-chat-open');
    if (!chat.loaded) {
      chat.loaded = true;
      fetch('/api/chat/history', { cache: 'no-store' }).then(function (r) { return r.json(); }).then(function (res) {
        var items = (res.items || []).slice(-20);
        if (!items.length) { chatAppend('assistant', '말로 시키면 허브 기능을 찾아 실행합니다. 아래 예시를 누르거나 "도움말"이라고 써 보세요.'); return; }
        items.forEach(function (m) { chatAppend(m.role === 'user' ? 'user' : (m.role === 'system' ? 'system' : 'assistant'), m.text || ''); });
        chat.history = items.filter(function (m) { return m.role === 'user' || m.role === 'assistant'; }).map(function (m) { return { role: m.role, text: m.text }; });
      }).catch(function () {});
    }
    if (focus) $('chatInput').focus();
  }
  function chatClose() { $('chatPanel').hidden = true; document.body.classList.remove('hub-chat-open'); }
  function chatWatch(id) {
    var li = chatAppend('assistant', '그룹웨어 탭의 메일 확장이 처리하는 중입니다');
    li.classList.add('hub-chat-msg--wait');
    var tries = 0;
    (function tick() {
      tries += 1;
      fetch('/api/commands/' + id, { cache: 'no-store' }).then(function (r) { return r.json(); }).then(function (res) {
        var c = res.command || {};
        if (c.status === 'pending' && tries < 60) { setTimeout(tick, 4000); return; }
        li.remove();
        if (c.status === 'filled') {
          var text = (c.result && c.result.text) || c.note || '처리했습니다';
          chatAppend('assistant', text);
          chat.history.push({ role: 'assistant', text: text });
        } else if (c.status === 'pending') {
          chatAppend('system', '4분 안에 메일 확장이 가져가지 않았습니다. 그룹웨어 탭이 열린 Chrome이 켜져 있는지 확인하세요. 요청은 대기열에 남아 있습니다.');
        } else {
          chatAppend('system', '그룹웨어 처리 실패: ' + ((c.result && c.result.text) || c.note || res.error || '이유 모름'));
        }
      }).catch(function () { if (tries < 60) setTimeout(tick, 4000); });
    })();
  }
  function chatSend(text) {
    text = String(text || '').trim();
    if (!text || chat.busy) return;
    chatOpen(false);
    chatAppend('user', text);
    var wait = chatAppend('assistant', '처리하는 중');
    wait.classList.add('hub-chat-msg--wait');
    chat.busy = true;
    post('/api/chat', { message: text, history: chat.history.slice(-10) }).then(function (res) {
      wait.remove();
      chatAppend('assistant', res.text || res.error || '답을 받지 못했습니다', res.cards, res.via);
      chat.history.push({ role: 'user', text: text }, { role: 'assistant', text: res.text || '' });
      (res.pending || []).forEach(chatWatch);
      load();
    }).catch(function () { wait.remove(); chatAppend('assistant', '허브 서버에 연결할 수 없습니다. 페이지를 새로고침해 보세요'); })
      .then(function () { chat.busy = false; });
  }

  function render(d) { state.data = d; renderKpis(d); if (!state.ganttHold) renderGantt(d); renderToday(d); renderApprovals(d); renderStatus(d); }

  function load() {
    return fetch('/api/hub', { cache: 'no-store' }).then(function (r) { return r.json(); }).then(render)
      .catch(function () { $('hubSub').textContent = '프록시에 연결할 수 없습니다. scripts\\open_hub.cmd 로 다시 켜세요'; });
  }

  function post(url, body) {
    return fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) })
      .then(function (r) { return r.json(); });
  }

  document.addEventListener('click', function (ev) {
    var a = ev.target.closest('[data-approve]'); var rj = ev.target.closest('[data-reject]');
    if (!a && !rj) return;
    var id = (a || rj).getAttribute(a ? 'data-approve' : 'data-reject');
    (a || rj).disabled = true;
    post('/api/changes/' + id + '/' + (a ? 'approve' : 'reject')).then(function (res) {
      toast(res.ok ? (a ? 'Jira에 반영했습니다' : '거절했습니다') : ('반영하지 못했습니다: ' + ((res.change && res.change.error) || res.error || '')));
      load();
    });
  });
  $('btnPhone').addEventListener('click', function () {
    var b = $('btnPhone'); b.disabled = true;
    post('/api/portal/send-link').then(function (res) {
      toast(res.ok ? (res.channel === 'telegram' ? '텔레그램으로 포털 링크를 보냈습니다' : 'ntfy로 포털 링크를 보냈습니다') : (res.error || '링크를 보내지 못했습니다'));
    }).catch(function () { toast('링크를 보내지 못했습니다'); }).then(function () { b.disabled = false; });
  });
  $('btnRefresh').addEventListener('click', function () {
    var b = $('btnRefresh'); b.disabled = true;
    post('/api/schedule/refresh').then(function (res) {
      toast(res.started ? 'Jira에서 일정을 가져오는 중입니다' : '이미 가져오는 중입니다');
      setTimeout(function () { load().then(function () { b.disabled = false; }); }, 6000);
    });
  });
  $('cmdForm').addEventListener('submit', function (ev) { ev.preventDefault(); var v = $('cmdInput').value.trim(); if (v) { $('cmdInput').value = ''; chatSend(v); } });
  $('cmdInput').addEventListener('keydown', function (ev) { if (ev.key === 'Escape') this.blur(); });
  $('chatForm').addEventListener('submit', function (ev) { ev.preventDefault(); var v = $('chatInput').value.trim(); if (v) { $('chatInput').value = ''; chatSend(v); } });
  $('chatClose').addEventListener('click', chatClose);
  $('btnChat').addEventListener('click', function () { if ($('chatPanel').hidden) chatOpen(true); else chatClose(); });
  document.addEventListener('keydown', function (ev) {
    if (ev.key === 'Escape' && !$('chatPanel').hidden && !document.querySelector('dialog[open]')) chatClose();
    if (ev.key === '/' && !/INPUT|TEXTAREA/.test((document.activeElement || {}).tagName || '')) { ev.preventDefault(); chatOpen(true); }
  });
  document.addEventListener('click', function (ev) {
    var tip = ev.target.closest('[data-tip]');
    if (tip) { chatSend(tip.getAttribute('data-tip')); return; }
    var ok = ev.target.closest('[data-card-ok]'); var no = ev.target.closest('[data-card-no]');
    if (!ok && !no) return;
    var id = (ok || no).getAttribute(ok ? 'data-card-ok' : 'data-card-no');
    var card = (ok || no).closest('.hub-chat-card');
    card.querySelectorAll('button').forEach(function (b) { b.disabled = true; });
    post('/api/chat/' + (ok ? 'confirm' : 'cancel') + '/' + id).then(function (res) {
      var actions = card.querySelector('.hub-cmd-actions');
      var msg = ok ? (res.message || (res.ok ? '실행했습니다' : '실행하지 못했습니다')) : '취소했습니다';
      actions.outerHTML = '<p class="hub-chat-card-result' + (ok && !res.ok ? ' hub-chat-card-result--fail' : '') + '">' + esc(msg) + '</p>';
      if (ok) { toast(msg); load(); }
    }).catch(function () { toast('허브 서버에 연결할 수 없습니다'); card.querySelectorAll('button').forEach(function (b) { b.disabled = false; }); });
  });
  document.addEventListener('click', function (ev) {
    var mr = ev.target.closest('[data-mailreq]');
    if (mr) {
      mr.disabled = true;
      post('/api/mail-requests/' + mr.getAttribute('data-mailreq') + '/' + mr.getAttribute('data-act')).then(function (res) {
        var q = res.request || {};
        toast(res.ok ? (q.created_key ? q.created_key + ' 작업을 만들었습니다' : '무시했습니다') : ('처리하지 못했습니다: ' + (q.error || res.error || '')));
        load();
      });
      return;
    }
    var o = ev.target.closest('[data-open]'); if (o) { if (o.getAttribute('data-open') === 'leave') openLeave(); else openDocs(); return; }
    var c = ev.target.closest('[data-close]'); if (c) { c.closest('dialog').close(); return; }
    var y = ev.target.closest('[data-year]'); if (y) { openLeave((state.leaveYear || new Date().getFullYear()) + (+y.getAttribute('data-year'))); return; }
    var cp = ev.target.closest('[data-copy]'); if (cp && navigator.clipboard) { navigator.clipboard.writeText(cp.getAttribute('data-copy')).then(function () { toast('경로를 복사했습니다'); }); }
  });
  $('btnDocScan').addEventListener('click', function () { post('/api/docs/scan').then(function (res) { toast(res.changed && res.changed.length ? res.changed.length + '건의 수정을 기록했습니다' : '바뀐 문서가 없습니다'); openDocs(); }); });
  $('chipOpen').addEventListener('click', function () { state.onlyOpen = true; this.setAttribute('aria-pressed', 'true'); $('chipAll').setAttribute('aria-pressed', 'false'); if (state.data) renderGantt(state.data); });
  $('chipAll').addEventListener('click', function () { state.onlyOpen = false; this.setAttribute('aria-pressed', 'true'); $('chipOpen').setAttribute('aria-pressed', 'false'); if (state.data) renderGantt(state.data); });
  window.addEventListener('resize', function () { if (state.data && !state.ganttHold) renderGantt(state.data); });
  load();
  setInterval(load, 60000);
})();
</script>
</body>
</html>
"""
