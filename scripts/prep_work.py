"""미리 준비하는 일(회신·첨부·문서·코드 초안)과 최종 완료 승인.

종류
- mail_reply: 답장이 필요한 메일(메일 확장이 고른 요청 메일, 애매하면 Claude 가 판단) → 회신 초안 + 필요하면 첨부 자료 초안.
- doc: Jira 문서 작업(마감 7일 안·진행 중) 초안, 캘린더 회의·방문(2일 안) 준비 자료.
- code: Jira 개발 작업(시작 7일 안·진행 중) → 코드 변경안(제안 파일 + 계획). 최종 승인하면 PC 가 prep/<키> 브랜치에
  커밋만 한다. 지금 작업 폴더와 현재 브랜치는 건드리지 않고, main 합치기와 푸시는 사람이 직접 한다.

흐름: scan() 이 항목을 만들고 Claude 작업 대기열에 맡긴다(preparing)
 → Claude 가 reports/prep/<id>/ 에 파일을 쓰고 `prep_work.py ready <id>` (review, 텔레그램·폰에 '승인 요청')
 → 사람이 킴스 허브(PC·폰)에서 최종 완료 승인(approved, '완료' 알림) / 다시 준비(redo) / 필요 없음(dismissed).
메일은 절대 보내지 않고, Jira·그룹웨어에도 쓰지 않는다. 알림에는 제목만 넣는다.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import threading
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent
for p in (SCRIPTS_DIR, REPO_ROOT):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

PREP_DIR = REPO_ROOT / "reports" / "prep"
QUEUE_JSON = PREP_DIR / "queue.json"
TASKS_JSON = REPO_ROOT / "reports" / "schedule" / "tasks.json"
PROJECTS_JSON = SCRIPTS_DIR / "startup_projects.json"
KINDS = {"mail_reply": "회신 초안", "doc": "문서 준비", "code": "코드 변경안",
         "dev_req": "요구사항 분석서", "dev_plan": "프로그램 계획서", "dev_design": "SW 설계문서", "dev_manual": "사용자 매뉴얼",
         "dev_slides": "발표 HTML", "dev_change": "요구사항 변경", "gw_submit": "근태 상신"}
STATUS = {"preparing": "준비 중", "review": "승인 대기", "approved": "완료", "dismissed": "필요 없음", "failed": "실패"}
DAILY_LIMIT = {"mail_reply": 8, "doc": 4, "code": 2}
CODE_RE = re.compile(r"구현|개발|코딩|기능|수정|버그|오류|연동|리팩터|리팩토링|스크립트|자동화|API|파서|변환|테스트\s*코드|모듈|알고리즘|UI|화면|툴|도구",
                     re.IGNORECASE)
TEXT_EXTS = {".md", ".txt", ".csv", ".json", ".py", ".js", ".ts", ".html", ".css", ".c", ".h", ".cpp", ".cs", ".java", ".ps1", ".cmd", ".bat",
             ".xml", ".yml", ".yaml", ".ini", ".toml", ".sql", ".sh", ".mjs"}
PREVIEW_CHARS = 6000
HUB_URL = "http://localhost:18923/hub#approvals"
_lock = threading.Lock()


def _sib(name: str):
    module = sys.modules.get(f"scripts.{name}") or sys.modules.get(name)
    if module is not None:
        return module
    import importlib

    return importlib.import_module(f"scripts.{name}" if __package__ == "scripts" else name)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def load() -> list[dict[str, Any]]:
    try:
        return list(json.loads(QUEUE_JSON.read_text(encoding="utf-8")).get("items") or [])
    except (OSError, json.JSONDecodeError):
        return []


def _save(items: list[dict[str, Any]]) -> None:
    PREP_DIR.mkdir(parents=True, exist_ok=True)
    cutoff = (datetime.now() - timedelta(days=45)).isoformat()
    items = [i for i in items if i.get("status") in ("preparing", "review") or i.get("updated_at", "") >= cutoff]
    tmp = QUEUE_JSON.with_suffix(".tmp")
    tmp.write_text(json.dumps({"items": items}, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, QUEUE_JSON)


def _update(item_id: str, fn: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    with _lock:
        items = load()
        for item in items:
            if item["id"] == item_id:
                fn(item)
                item["updated_at"] = _now()
                _save(items)
                return item
    raise KeyError(item_id)


def get(item_id: str) -> dict[str, Any] | None:
    return next((i for i in load() if i["id"] == item_id), None)


def item_dir(item: dict[str, Any]) -> Path:
    return PREP_DIR / item["id"]


# --- 알림 (제목만) ---------------------------------------------------------------

def notify(title: str, message: str, buttons: list[dict[str, str]] | None = None) -> None:
    try:
        from notify import send_notification, view_action

        send_notification(title, message, priority=3, tags=["memo"], actions=[view_action("킴스 허브에서 보기", HUB_URL)])
    except Exception:
        pass
    try:
        ps = _sib("portal_sync")
        cfg = ps.portal_config()
        if cfg.get("enabled"):
            ps._post(cfg, "/api/pc/telegram/send", {"text": f"{title}\n{message}"[:1000], **({"buttons": buttons[:3]} if buttons else {})})
    except Exception:
        pass


# --- 만들기 -----------------------------------------------------------------------

def create(kind: str, key: str, title: str, source: dict[str, Any], *, due: str = "", repo: str = "", project: str = "") -> dict[str, Any] | None:
    if kind not in KINDS:
        raise ValueError(kind)
    with _lock:
        items = load()
        if any(i.get("kind") == kind and i.get("key") == key for i in items):
            return None
        item = {"id": secrets.token_hex(6), "kind": kind, "label": KINDS[kind], "key": str(key)[:80], "title": str(title)[:200],
                "status": "preparing", "due": due, "repo": repo, "project": project, "files": [], "note": "", "branch": "",
                "created_at": _now(), "updated_at": _now(), "history": [{"at": _now(), "status": "preparing", "by": "pc"}]}
        folder = item_dir(item)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "source.json").write_text(json.dumps(source, ensure_ascii=False, indent=1), encoding="utf-8")
        items.append(item)
        _save(items)
    _enqueue(item)
    return item


def _enqueue(item: dict[str, Any], comment: str = "") -> None:
    if item["kind"] == "gw_submit":
        return
    folder = item_dir(item)
    payload = {"id": item["id"], "dir": str(folder), "source": str(folder / "source.json"), "title": item["title"], "comment": comment}
    if item["kind"] == "code" or item["kind"].startswith("dev_"):
        payload["repo"] = item.get("repo", "")
    try:
        _sib("claude_jobs").enqueue(f"prep_{item['kind']}", item["id"], payload, fallback_hours=18 if item["kind"] == "code" or item["kind"].startswith("dev_") else 8)
    except Exception:
        pass


def _created_today(items: list[dict[str, Any]], kind: str) -> int:
    today = date.today().isoformat()
    return sum(1 for i in items if i.get("kind") == kind and str(i.get("created_at", ""))[:10] == today)


def projects() -> dict[str, str]:
    try:
        data = json.loads(PROJECTS_JSON.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    rows = data.get("projects", data) if isinstance(data, dict) else data
    return {str(p.get("name")): str(p.get("path")) for p in rows if p.get("enabled", True) and p.get("name") and p.get("path")}


def is_code_task(item: dict[str, Any]) -> bool:
    if item.get("type") != "task" or item.get("status") == "done":
        return False
    text = str(item.get("summary") or "")
    try:
        if _sib("doc_drafts").DOC_RE.search(text):
            return False
    except Exception:
        pass
    return bool(CODE_RE.search(text))


def code_due(item: dict[str, Any], today: date, horizon: int = 7) -> bool:
    start = item.get("start") or ""
    if item.get("status") == "in_progress":
        return True
    return bool(start) and start <= (today + timedelta(days=horizon)).isoformat() and (item.get("end") or "9999") >= today.isoformat()


def mail_candidates(requests: list[dict[str, Any]], today: date, days: int = 14) -> list[dict[str, Any]]:
    since = (today - timedelta(days=days)).isoformat()
    return [r for r in requests if r.get("status") in ("pending", "approved", "review") and str(r.get("created_at", ""))[:10] >= since]


def meeting_candidates(visits: list[dict[str, Any]], now: datetime, hours: int = 48) -> list[dict[str, Any]]:
    out = []
    for v in visits:
        try:
            start = datetime.fromisoformat(str(v.get("start") or "").replace("Z", "+00:00"))
        except ValueError:
            continue
        local = start.astimezone().replace(tzinfo=None) if start.tzinfo else start
        if v.get("kind") in ("meeting", "visit") and now <= local <= now + timedelta(hours=hours):
            out.append(v)
    return out


def scan(today: date | None = None, *, visits: list[dict[str, Any]] | None = None) -> dict[str, list[str]]:
    today = today or date.today()
    made: dict[str, list[str]] = {"mail_reply": [], "doc": [], "code": []}

    def room(kind: str) -> bool:
        return _created_today(load(), kind) < DAILY_LIMIT[kind]

    try:
        mail_requests = _sib("mail_requests")
        requests = mail_requests.load()
    except Exception:
        mail_requests, requests = None, []
    # 2026-12-17 사용자 요청: 회신 초안은 묻고 만든다(mail_actions.offer_new 가 텔레그램으로 묻는다). 예전처럼 바로 만들려면 PREP_MAIL_REPLY_AUTO=1.
    for r in mail_candidates(requests, today) if os.environ.get("PREP_MAIL_REPLY_AUTO") == "1" else []:
        if not room("mail_reply"):
            break
        body_path = mail_requests.body_path(r["id"]) if mail_requests is not None and hasattr(mail_requests, "body_path") else None
        source = {k: r.get(k, "") for k in ("subject", "sender", "received", "due", "excerpt", "mail_url", "summary", "status", "reasons")}
        source["request_id"] = r["id"]
        source["body_file"] = str(body_path) if body_path and Path(body_path).exists() else ""
        item = create("mail_reply", r.get("mail_key") or r["id"], f"RE: {r.get('subject', '')}", source, due=r.get("due", ""))
        if item:
            made["mail_reply"].append(item["id"])

    snapshot = {}
    try:
        snapshot = json.loads(TASKS_JSON.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        pass
    tasks = snapshot.get("items") or []
    doc_drafts = _sib("doc_drafts")
    for t in tasks:
        if not (doc_drafts.is_doc_task(t) and doc_drafts.due_for_draft(t, today)) or not room("doc"):
            continue
        draft = doc_drafts.DRAFTS_DIR / f"{t['key']}.md"
        source = {k: t.get(k, "") for k in ("key", "summary", "status_name", "start", "end", "epic_key", "epic_summary", "project", "url")}
        source["draft_file"] = str(draft) if draft.exists() else ""
        item = create("doc", t["key"], f"{t['key']} {t.get('summary', '')}", source, due=t.get("end", ""), project=t.get("project", ""))
        if item:
            made["doc"].append(item["id"])

    if visits is None:
        try:
            visits = _sib("app_data").visit_events(wait=True)[0]
            visits = [{"id": v["id"], "kind": v["kind"], "name": v["title"], "start": v["start"], "end": v["end"], "place": v["place"]} for v in visits]
        except Exception:
            visits = []
    for v in meeting_candidates(visits, datetime.now()):
        if not room("doc"):
            break
        source = {"meeting": v, "tasks_file": str(TASKS_JSON)}
        item = create("doc", str(v.get("id")), f"{'회의' if v.get('kind') == 'meeting' else '방문'} 준비: {v.get('name', '')}", source,
                      due=str(v.get("start", ""))[:10])
        if item:
            made["doc"].append(item["id"])

    repos = projects()
    for t in tasks:
        if not (is_code_task(t) and code_due(t, today)) or not room("code"):
            continue
        repo = repos.get(str(t.get("project") or ""), "")
        if not repo or not Path(repo).is_dir():
            continue
        source = {k: t.get(k, "") for k in ("key", "summary", "status_name", "start", "end", "epic_key", "epic_summary", "project", "url")}
        source["repo"] = repo
        item = create("code", t["key"], f"{t['key']} {t.get('summary', '')}", source, due=t.get("end", ""), repo=repo, project=t.get("project", ""))
        if item:
            made["code"].append(item["id"])
    return made


# --- Claude 가 다 쓰면 ------------------------------------------------------------

def collect_files(item: dict[str, Any]) -> list[dict[str, Any]]:
    folder = item_dir(item)
    files: list[dict[str, Any]] = []
    if item["kind"] == "code":
        manifest = _read_manifest(folder)
        for f in manifest.get("files", []):
            files.append({"role": "code", "path": f"files/{f['path']}", "target": f["path"], "base_sha1": f.get("base_sha1"), "title": f["path"]})
        if (folder / "plan.md").exists():
            files.insert(0, {"role": "plan", "path": "plan.md", "title": "작업 계획"})
        return files
    order = {"reply.md": 0}
    for p in sorted(folder.iterdir(), key=lambda x: (order.get(x.name, 1), x.suffix == ".json", x.name)):
        if not p.is_file() or p.name in ("source.json", "body.txt") or p.name.startswith("."):
            continue
        role = "reply" if p.name == "reply.md" else "attachment" if item["kind"] == "mail_reply" else "data" if p.suffix == ".json" else "doc"
        files.append({"role": role, "path": p.name, "title": _first_heading(p) or p.name})
    if item["kind"] == "doc" and not files:
        draft = json.loads((folder / "source.json").read_text(encoding="utf-8")).get("draft_file") if (folder / "source.json").exists() else ""
        if draft and Path(draft).exists():
            files.append({"role": "doc", "path": draft, "title": _first_heading(Path(draft)) or Path(draft).name})
    return files


def _first_heading(path: Path) -> str:
    if path.suffix.lower() not in TEXT_EXTS:
        return ""
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines()[:5]:
        if line.startswith("# "):
            return line[2:].strip()[:120]
    return ""


def _read_manifest(folder: Path) -> dict[str, Any]:
    try:
        data = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"files": []}
    safe = []
    for f in data.get("files") or []:
        rel = str(f.get("path") or "").replace("\\", "/").lstrip("/")
        if not rel or ".." in rel.split("/") or rel.startswith(".git/") or not (folder / "files" / rel).is_file():
            continue
        safe.append({"path": rel, "base_sha1": f.get("base_sha1") or None})
    return {"files": safe}


def ready(item_id: str, note: str = "") -> dict[str, Any]:
    item = get(item_id)
    if not item:
        raise KeyError(item_id)
    files = collect_files(item)
    if not files:
        raise ValueError("준비된 파일이 없습니다")

    def apply(i: dict[str, Any]) -> None:
        i.update(status="review", files=files, note=note[:300], ready_at=_now(), notified_ready="")
        i.setdefault("history", []).append({"at": _now(), "status": "review", "by": "claude"})
    item = _update(item_id, apply)
    for f in files if item["kind"] != "gw_submit" else []:
        if f["role"] in ("reply", "attachment", "doc", "plan"):
            try:
                path = Path(f["path"]) if Path(f["path"]).is_absolute() else item_dir(item) / f["path"]
                _sib("doc_registry").register(path, by="claude", title=f"{KINDS[item['kind']]} {item['title'][:60]}", kind="prep", note="미리 준비")
            except Exception:
                pass
    return item


def _dev_ready_message(item: dict[str, Any]) -> str:
    lines = [item["title"]]
    if item["kind"] == "dev_plan":
        plan = _safe_call(lambda: _sib("dev_flow").plan_preview(item), {})
        if plan.get("tasks"):
            lines.append(f"승인하면 Jira 에 큰틀 1개, 작업 {len(plan['tasks'])}개, 부작업 {plan.get('subtask_count', 0)}개를 만들고 "
                         f"회의 {len(plan.get('meetings') or [])}개를 잡습니다.")
    elif item["kind"] == "dev_change":
        lines.append("승인하면 요구사항 분석서가 새 판이 되고, 새 작업은 계획서 개정판으로, 날짜 변경은 Jira 변경 승인 대기로 갑니다.")
    else:
        nxt = {"dev_req": "프로그램 계획서", "dev_design": "코드 변경안", "dev_manual": "발표 HTML", "dev_slides": ""}.get(item["kind"], "")
        lines.append("승인하면 문서를 산출물로 올리고" + (f" 다음 단계({nxt})를 맡깁니다." if nxt else " 개발을 마칩니다."))
    lines.append("문서는 킴스 허브 → 승인 대기 → 자세히 → '문서로 보기'(폰에서도 그림까지). 고칠 곳이 있으면 거기서 '다시 준비'.")
    return "\n".join(lines)


def flush_notifications() -> int:
    """'승인 요청' 알림은 PC 허브(네트워크가 되는 곳)에서 보낸다. Claude 예약 작업은 망이 막힌 곳에서 ready 를 부르기 때문."""
    sent = 0
    for item in load():
        if item.get("status") != "review" or item.get("notified_ready"):
            continue
        if item["kind"] == "gw_submit":
            notify("상신 승인 요청 · 근태", _sib("gw_submit").ready_message(item),
                   buttons=[{"text": "✅ 승인하고 상신", "data": f"p:{item['id']}:a"}, {"text": "필요 없음", "data": f"p:{item['id']}:d"}])
        elif item["kind"].startswith("dev_"):
            notify(f"승인 요청 · {KINDS[item['kind']]}", _dev_ready_message(item),
                   buttons=[{"text": "✅ 최종 완료 승인", "data": f"p:{item['id']}:a"}])
        else:
            notify(f"승인 요청 · {KINDS[item['kind']]}", f"{item['title']}\n킴스 허브 승인 대기에서 보고 최종 완료 승인해 주세요.")
        _update(item["id"], lambda i: i.update(notified_ready=_now()))
        sent += 1
    return sent


def skip(item_id: str, note: str = "", status: str = "dismissed") -> dict[str, Any]:
    def apply(i: dict[str, Any]) -> None:
        i.update(status=status, note=note[:300])
        i.setdefault("history", []).append({"at": _now(), "status": status, "by": "claude"})
    return _update(item_id, apply)


# --- 사람의 결정 ------------------------------------------------------------------

def _dev_item(item: dict[str, Any]) -> bool:
    if item["kind"].startswith("dev_"):
        return True
    try:
        return bool(json.loads((item_dir(item) / "source.json").read_text(encoding="utf-8")).get("dev_id"))
    except (OSError, json.JSONDecodeError):
        return False


def decide(item_id: str, action: str, *, via: str = "hub", comment: str = "", provider: Any = None) -> dict[str, Any]:
    item = get(item_id)
    if not item:
        raise KeyError(item_id)
    if action not in ("approve", "redo", "dismiss"):
        raise ValueError(action)
    if action == "approve" and item["status"] != "review":
        raise ValueError("승인 대기 상태가 아닙니다")
    result: dict[str, Any] = {}
    if action == "approve" and item["kind"] == "gw_submit":
        try:
            result = _sib("gw_submit").on_approved(item, via)
        except Exception as exc:
            result = {"ok": False, "error": str(exc)[:200]}
        if not result.get("ok"):
            def fail_submit(i: dict[str, Any]) -> None:
                i.update(note=f"상신 명령을 못 보냄: {result.get('error', '')}"[:300])
                i.setdefault("history", []).append({"at": _now(), "status": "review", "by": via, "error": result.get("error", "")})
            _update(item_id, fail_submit)
            return {"ok": False, "error": result.get("error", ""), "item": get(item_id)}
    if action == "approve" and item["kind"] == "dev_plan":
        result = _sib("dev_flow").register_plan(item, provider)
        if not result.get("ok"):
            def fail_plan(i: dict[str, Any]) -> None:
                i.update(note=f"Jira 등록 못 함: {result.get('error', '')}"[:300])
                i.setdefault("history", []).append({"at": _now(), "status": "review", "by": via, "error": result.get("error", "")})
            _update(item_id, fail_plan)
            return {"ok": False, "error": result.get("error", ""), "item": get(item_id)}
    if action == "approve" and item["kind"] == "code" and _read_manifest(item_dir(item))["files"]:
        result = apply_code(item)
        if not result.get("ok"):
            def fail(i: dict[str, Any]) -> None:
                i.update(note=f"브랜치에 넣지 못함: {result.get('error', '')}"[:300])
                i.setdefault("history", []).append({"at": _now(), "status": "review", "by": via, "error": result.get("error", "")})
            _update(item_id, fail)
            return {"ok": False, "error": result.get("error", ""), "item": get(item_id)}
    status = {"approve": "approved", "redo": "preparing", "dismiss": "dismissed"}[action]

    def apply(i: dict[str, Any]) -> None:
        i.update(status=status, decided_at=_now(), decided_via=via)
        if result.get("branch"):
            i["branch"] = result["branch"]
            i["note"] = result.get("note", "")[:300]
        elif result.get("note"):
            i["note"] = result["note"][:300]
        if action == "redo":
            i["files"] = []
            i["note"] = f"다시 준비: {comment}"[:300] if comment else "다시 준비"
        i.setdefault("history", []).append({"at": _now(), "status": status, "by": via, "comment": comment[:200]})
    item = _update(item_id, apply)
    if action == "redo" and item["kind"] == "gw_submit":
        return {"ok": True, "item": _sib("gw_submit").redo(item, comment), "follow": ""}
    if action == "redo":
        _enqueue(item, comment)
    follow = ""
    if _dev_item(item):
        try:
            if action == "approve":
                follow = _sib("dev_flow").on_approved(item) or ""
            elif action == "dismiss":
                _sib("dev_flow").on_dismissed(item)
        except Exception as exc:
            follow = f"다음 단계를 맡기지 못함: {exc}"[:200]
        if follow:
            item = _update(item_id, lambda i: i.update(note=((i.get("note") or "") + " · " + follow).strip(" ·")[:300]))
    if action == "approve":
        extra = f"\n브랜치 {item['branch']} 에 커밋했습니다. 합치기·푸시는 직접 하세요." if item.get("branch") else ""
        if item["kind"] == "mail_reply":
            extra = "\n회신은 그룹웨어에서 직접 보내세요 (킴스 허브에서 복사)."
        if item["kind"] == "dev_plan":
            extra = f"\n{result.get('note', '')}"
        if item["kind"] == "gw_submit":
            item = _update(item_id, lambda i: i.update(note=result.get("note", "")[:300]))
            notify("승인 · 근태 상신", f"{item['title']}\n{result.get('note', '')}")
            return {"ok": True, "item": item, "follow": result.get("note", "")}
        notify(f"완료 · {KINDS[item['kind']]}", f"{item['title']}{extra}" + (f"\n{follow}" if follow else ""))
    return {"ok": True, "item": item, "follow": follow}


# --- 코드 변경안을 브랜치에 (작업 폴더는 건드리지 않음) -----------------------------

def _git(repo: str, args: list[str], *, env: dict[str, str] | None = None, data: bytes | None = None) -> bytes:
    kwargs: dict[str, Any] = {"cwd": repo, "capture_output": True, "env": env, "input": data}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    res = subprocess.run(["git", "-c", f"safe.directory={repo}", *args], **kwargs, timeout=60)
    if res.returncode != 0:
        raise RuntimeError((res.stderr or b"").decode("utf-8", "replace").strip()[:300] or f"git {args[0]} 실패")
    return res.stdout


def _sha1(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()


def apply_code(item: dict[str, Any]) -> dict[str, Any]:
    repo = item.get("repo") or ""
    if not repo or not Path(repo, ".git").exists():
        return {"ok": False, "error": "저장소를 찾지 못했습니다"}
    folder = item_dir(item)
    manifest = _read_manifest(folder)
    if not manifest["files"]:
        return {"ok": False, "error": "변경 파일이 없습니다"}
    try:
        head = _git(repo, ["rev-parse", "HEAD"]).decode().strip()
        notes = []
        updates = []
        for f in manifest["files"]:
            rel = f["path"]
            proposed = (folder / "files" / rel).read_bytes()
            try:
                at_head = _git(repo, ["show", f"HEAD:{rel}"])
            except RuntimeError:
                at_head = None
            work_path = Path(repo, rel)
            in_work = work_path.read_bytes() if work_path.is_file() else None
            base = f.get("base_sha1")
            if base and base not in {_sha1(at_head) if at_head is not None else "", _sha1(in_work) if in_work is not None else ""}:
                return {"ok": False, "error": f"{rel} 이 준비한 뒤에 바뀌었습니다. 다시 준비하세요"}
            if not base and at_head is not None:
                return {"ok": False, "error": f"{rel} 은 새 파일로 준비했지만 이미 있습니다. 다시 준비하세요"}
            original = at_head if at_head is not None else in_work
            if original and b"\r\n" in original and b"\r\n" not in proposed:
                proposed = proposed.replace(b"\n", b"\r\n")
            if base and in_work is not None and at_head is not None and _sha1(in_work) == base and _sha1(at_head) != base:
                notes.append(f"{rel}: 커밋 안 된 수정 위에서 준비함")
            blob = _git(repo, ["hash-object", "-w", "--stdin"], data=proposed).decode().strip()
            updates.append((rel, blob))
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp, "index")))
            _git(repo, ["read-tree", "HEAD"], env=env)
            for rel, blob in updates:
                _git(repo, ["update-index", "--add", "--cacheinfo", f"100644,{blob},{rel}"], env=env)
            tree = _git(repo, ["write-tree"], env=env).decode().strip()
        message = f"prep({item['key']}): {item['title'][len(item['key']):].strip() or item['title']}\n\n킴스 허브 미리 준비 {item['id']}, 최종 승인 후 자동 커밋 (main 미반영)"
        commit = _git(repo, ["commit-tree", tree, "-p", head, "-F", "-"], data=message.encode("utf-8")).decode().strip()
        base_name = "prep/" + re.sub(r"[^A-Za-z0-9._-]+", "-", item["key"]).strip("-")
        branch, n = base_name, 1
        while True:
            try:
                _git(repo, ["rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"])
                n += 1
                branch = f"{base_name}-{n}"
            except RuntimeError:
                break
        _git(repo, ["update-ref", f"refs/heads/{branch}", commit])
        return {"ok": True, "branch": branch, "commit": commit, "note": "; ".join(notes)}
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "error": str(exc)[:300]}


def open_file(item_id: str, index: int) -> dict[str, Any]:
    """PC 에서 준비된 파일을 기본 프로그램으로 연다 (고친 뒤 승인할 수 있게). 이 항목의 파일만 연다."""
    item = get(item_id)
    if not item:
        raise KeyError(item_id)
    files = item.get("files") or []
    if not 0 <= index < len(files):
        return {"ok": False, "error": "파일 번호가 틀렸습니다"}
    f = files[index]
    path = Path(f["path"]) if Path(f["path"]).is_absolute() else item_dir(item) / f["path"]
    if not path.is_file():
        return {"ok": False, "error": "파일이 없습니다"}
    if not hasattr(os, "startfile"):
        return {"ok": False, "error": "Windows PC 에서만 열 수 있습니다"}
    os.startfile(str(path))  # type: ignore[attr-defined]
    return {"ok": True}


# --- 화면용 -----------------------------------------------------------------------

def _read_text(path: Path) -> str:
    if path.suffix.lower() not in TEXT_EXTS or not path.is_file():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def _code_diff(item: dict[str, Any], f: dict[str, Any]) -> str:
    proposed = _read_text(item_dir(item) / f["path"])
    current = _read_text(Path(item.get("repo") or "", f["target"])) if item.get("repo") else ""
    lines = difflib.unified_diff(current.splitlines(), proposed.splitlines(), f"a/{f['target']}", f"b/{f['target']}", lineterm="", n=2)
    return "\n".join(lines)


def view(item: dict[str, Any], limit: int = PREVIEW_CHARS) -> dict[str, Any]:
    files = []
    for f in item.get("files") or []:
        path = Path(f["path"]) if Path(f["path"]).is_absolute() else item_dir(item) / f["path"]
        text = _code_diff(item, f) if f["role"] == "code" else _read_text(path)
        files.append({"role": f["role"], "title": f.get("title") or f["path"], "name": path.name, "target": f.get("target", ""),
                      "text": text[:limit], "cut": len(text) > limit, "chars": len(text)})
    extra: dict[str, Any] = {}
    if item.get("kind") == "dev_plan" and item.get("status") in ("review", "approved"):
        extra["plan"] = _safe_call(lambda: _sib("dev_flow").plan_preview(item), {})
    return {k: item.get(k) for k in ("id", "kind", "label", "key", "title", "status", "due", "project", "branch", "note", "created_at", "ready_at", "decided_at")} \
        | {"status_label": STATUS.get(item.get("status"), ""), "files": files} | extra


def _safe_call(fn: Callable[[], Any], default: Any) -> Any:
    try:
        return fn()
    except Exception:
        return default


def listing(include_done_days: int = 7) -> list[dict[str, Any]]:
    since = (datetime.now() - timedelta(days=include_done_days)).isoformat()
    rows = [i for i in load() if i.get("status") in ("preparing", "review") or (i.get("decided_at") or i.get("updated_at", "")) >= since]
    order = {"review": 0, "preparing": 1, "approved": 2, "failed": 3, "dismissed": 4}
    rows.sort(key=lambda i: (order.get(i.get("status"), 9), i.get("due") or "9999", i.get("created_at", "")))
    return [view(i) for i in rows[:40]]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="미리 준비하는 일과 최종 완료 승인")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("scan")
    sub.add_parser("list")
    r = sub.add_parser("ready")
    r.add_argument("id")
    r.add_argument("--note", default="")
    for name in ("skip", "fail"):
        s = sub.add_parser(name)
        s.add_argument("id")
        s.add_argument("--note", default="")
    d = sub.add_parser("decide")
    d.add_argument("id")
    d.add_argument("action", choices=["approve", "redo", "dismiss"])
    d.add_argument("--comment", default="")
    args = parser.parse_args(argv)
    if args.cmd == "scan":
        out: Any = scan()
    elif args.cmd == "list":
        out = [{k: v for k, v in i.items() if k != "files"} | {"files": [f["title"] for f in i["files"]]} for i in listing()]
    elif args.cmd == "ready":
        out = ready(args.id, args.note)
    elif args.cmd in ("skip", "fail"):
        out = skip(args.id, args.note, "dismissed" if args.cmd == "skip" else "failed")
    else:
        out = decide(args.id, args.action, via="cli", comment=args.comment)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
