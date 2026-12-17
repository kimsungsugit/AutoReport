"""킴스 허브 앱 데이터: PC 허브·폰·웹이 같은 화면(kims_app)으로 보는 한 묶음.

- snapshot(): PC 허브 /api/app/snapshot. 작업·일정·메일(미리보기 300자)·내 파일·대시보드·승인 대기.
- cloud_payload(): 폰 포털로 올리는 몫. 방문 일정과 승인 대기는 포털에 원본이 있으므로 빼고, 파일 전체 경로도 뺀다.
  메일 미리보기 300자는 사용자 결정(2026-12-14)으로 포털에도 올린다. 메일 본문 전체는 올리지 않는다.
- open_path(): PC 에서 내 파일을 연다. 기록부 문서나 내 폴더 안의 파일만 연다.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parent.parent
FILE_EXTS = {".docx", ".doc", ".xlsx", ".xls", ".xlsm", ".pptx", ".ppt", ".pdf", ".hwp", ".hwpx", ".md", ".txt", ".csv"}
SKIP_DIRS = {"node_modules", ".git", "__pycache__", "$recycle.bin", "appdata", ".venv", "venv", "my music", "my pictures", "my videos"}
FOLDER_LIMIT = 300
FOLDER_DEPTH = 4
FOLDER_DAYS = 730
WALK_BUDGET = 20000
MAIL_LIMIT = 200
FOLDER_CACHE_SECONDS = 600
VISIT_CACHE_SECONDS = 60
GW_DONE = {"90": "완료"}

_folder_cache: dict[str, Any] = {"at": 0.0, "dirs": (), "items": [], "busy": False}
_visit_cache: dict[str, Any] = {"at": 0.0, "items": [], "error": "", "busy": False}
_lock = threading.Lock()


def _sib(name: str):
    module = sys.modules.get(f"scripts.{name}") or sys.modules.get(name)
    if module is not None:
        return module
    import importlib

    return importlib.import_module(f"scripts.{name}" if __package__ == "scripts" else name)


def _safe(fn: Callable[[], Any], default: Any) -> Any:
    try:
        return fn()
    except Exception:
        return default


def _fid(*parts: str) -> str:
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:12]


# --- 내 파일 -------------------------------------------------------------------

def my_dirs() -> list[Path]:
    """MY_FILES_DIRS(; 로 구분)가 있으면 그것, 없으면 문서·바탕 화면(OneDrive 로 옮긴 경우 포함)."""
    raw = os.environ.get("MY_FILES_DIRS", "").strip()
    if raw:
        candidates = [Path(p.strip()).expanduser() for p in raw.split(";") if p.strip()]
    else:
        home = Path(os.environ.get("USERPROFILE") or Path.home())
        candidates = [home / "Documents", home / "Desktop", home / "OneDrive" / "Documents", home / "OneDrive" / "문서",
                      home / "OneDrive" / "Desktop", home / "OneDrive" / "바탕 화면", home / "Downloads"]
    out: list[Path] = []
    for p in candidates:
        try:
            if p.is_dir() and p.resolve() not in [o.resolve() for o in out]:
                out.append(p)
        except OSError:
            continue
    return out


def _root_label(root: Path) -> str:
    name = root.name
    return {"Documents": "문서", "Desktop": "바탕 화면", "Downloads": "다운로드"}.get(name, name)


def scan_folders(dirs: list[Path] | None = None, now: float | None = None) -> list[dict[str, Any]]:
    dirs = my_dirs() if dirs is None else dirs
    now = now or time.time()
    since = now - FOLDER_DAYS * 86400
    found: list[tuple[float, dict[str, Any]]] = []
    walked = 0
    for root in dirs:
        base_depth = len(root.parts)
        for current, subdirs, files in os.walk(root):
            walked += len(files) + 1
            if walked > WALK_BUDGET:
                break
            depth = len(Path(current).parts) - base_depth
            subdirs[:] = [d for d in subdirs if not d.startswith((".", "~")) and d.lower() not in SKIP_DIRS and depth < FOLDER_DEPTH]
            for name in files:
                if name.startswith(("~$", ".")):
                    continue
                ext = os.path.splitext(name)[1].lower()
                if ext not in FILE_EXTS:
                    continue
                path = os.path.join(current, name)
                try:
                    st = os.stat(path)
                except OSError:
                    continue
                if st.st_mtime < since:
                    continue
                rel = Path(current).relative_to(root)
                folder = _root_label(root) + ("" if str(rel) == "." else " / " + " / ".join(rel.parts))
                found.append((st.st_mtime, {
                    "id": _fid("folder", path), "source": "folder", "title": name, "ext": ext.lstrip("."), "folder": folder,
                    "path": path, "size": int(st.st_size),
                    "modified": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
                }))
    found.sort(key=lambda t: t[0], reverse=True)
    return [item for _, item in found[:FOLDER_LIMIT]]


def _refresh_folders(dirs: tuple[str, ...]) -> None:
    items = _safe(lambda: scan_folders([Path(d) for d in dirs]), [])
    with _lock:
        _folder_cache.update(at=time.time(), dirs=dirs, items=items, busy=False)


def folder_files(force: bool = False, wait: bool = False) -> list[dict[str, Any]]:
    """폴더 훑기는 몇 초 걸릴 수 있어 옛 목록을 바로 주고 뒤에서 다시 훑는다 (wait=True 면 끝날 때까지 기다린다)."""
    dirs = tuple(str(d) for d in my_dirs())
    with _lock:
        stale = force or _folder_cache["dirs"] != dirs or time.time() - _folder_cache["at"] >= FOLDER_CACHE_SECONDS
        run_bg = stale and not wait and not _folder_cache.get("busy")
        if run_bg:
            _folder_cache["busy"] = True
    if stale and wait:
        _refresh_folders(dirs)
    elif run_bg:
        threading.Thread(target=_refresh_folders, args=(dirs,), daemon=True).start()
    with _lock:
        return list(_folder_cache["items"])


def folders_loading() -> bool:
    with _lock:
        return _folder_cache["at"] == 0.0


def registry_files() -> list[dict[str, Any]]:
    out = []
    for e in _safe(lambda: _sib("doc_registry").listing(100), []):
        path = str(e.get("local_path") or "")
        out.append({
            "id": "r-" + str(e.get("id")), "source": "registry", "title": str(e.get("title") or Path(path).name or "문서"),
            "ext": os.path.splitext(path)[1].lstrip(".").lower(), "kind": e.get("kind") or "", "author": e.get("author") or "",
            "folder": "문서 기록부", "modified": str(e.get("updated_at") or e.get("created_at") or "")[:19],
            "versions": int(e.get("versions") or 0), "missing": bool(e.get("missing")),
            "doc": str(e.get("id") or ""), "cloud_url": str(e.get("cloud_url") or ""), "path": path,
        })
    return out


def groupware_files() -> list[dict[str, Any]]:
    out, seen = [], set()
    for group in _safe(lambda: _sib("hub_routes").gw_docs(), []):
        for d in group.get("docs") or []:
            if not d.get("mine") or d.get("docId") in seen:
                continue
            seen.add(d.get("docId"))
            sts = str(d.get("sts") or "")
            out.append({
                "id": "g-" + str(d.get("docId")), "source": "groupware", "title": str(d.get("title") or ""), "ext": "gw",
                "folder": "그룹웨어 " + str(group.get("label") or ""), "modified": str(d.get("rep") or "")[:10],
                "status": "반려" if d.get("reject") else GW_DONE.get(sts, "진행 중"),
            })
    return out


def _annotated(items: list[dict[str, Any]], prefix: str = "") -> list[dict[str, Any]]:
    """AI 요약 상태·폰 보기 여부(scripts/file_view.py)를 붙인다."""
    fv = _safe(lambda: _sib("file_view"), None)
    if fv:
        _safe(lambda: fv.annotate(items, prefix), None)
    return items


def all_files() -> list[dict[str, Any]]:
    items = registry_files() + groupware_files() + folder_files()
    items.sort(key=lambda f: f.get("modified") or "", reverse=True)
    return items


def open_path(identifier: str) -> dict[str, Any]:
    """기록부 문서(r-<id>)나 내 폴더 파일(id)만 연다. 경로를 받지 않으므로 아무 파일이나 열 수 없다."""
    target = ""
    if identifier.startswith("r-"):
        target = next((f["path"] for f in registry_files() if f["id"] == identifier), "")
    else:
        target = next((f["path"] for f in folder_files() if f["id"] == identifier), "")
    if not target or not Path(target).is_file():
        return {"ok": False, "error": "파일을 찾지 못했습니다"}
    if not hasattr(os, "startfile"):
        return {"ok": False, "error": "Windows PC 에서만 열 수 있습니다"}
    os.startfile(target)  # type: ignore[attr-defined]
    return {"ok": True}


# --- 메일 ------------------------------------------------------------------------

def mails(limit: int = MAIL_LIMIT) -> list[dict[str, Any]]:
    data = _safe(lambda: _sib("mail_log").load(), {"mails": {}})
    rows = sorted(data.get("mails", {}).items(), key=lambda kv: kv[1].get("date", ""), reverse=True)[:limit]
    ma = _safe(lambda: _sib("mail_actions"), None)
    asked = _safe(lambda: ma._read_offers().get("mails") or {}, {}) if ma else {}
    att = _safe(lambda: _sib("mail_attach"), None)
    by_mail = _safe(lambda: att.files_by_mail([_fid("mail", k) for k, _ in rows]), {}) if att else {}
    out = []
    for key, m in rows:
        fid = _fid("mail", key)
        extra = _safe(lambda: ma.view(m), {}) if ma else {}
        out.append({"id": fid, "subject": m.get("subject", ""), "from": m.get("from_name") or m.get("from_email") or "",
                    "email": m.get("from_email", ""), "date": m.get("date", ""), "seen": bool(m.get("seen")), "attach": bool(m.get("attach")),
                    "preview": str(m.get("preview") or "")[:300], "box": m.get("box", ""),
                    "reply": extra.get("reply") or [], "guess": extra.get("guess"), "has_body": bool(extra.get("has_body")),
                    "answer": str((asked.get(fid) or {}).get("answer") or ""),
                    "files": by_mail.get(fid, [])})
    _annotated([f for m in out for f in m["files"]], "a-")
    return out


# --- 작업·일정 -------------------------------------------------------------------

def tasks(snapshot: dict[str, Any], progress: dict[str, Any]) -> list[dict[str, Any]]:
    prog = progress.get("tasks") or {}
    out = []
    for it in snapshot.get("items") or []:
        p = prog.get(it.get("key")) or {}
        out.append({k: it.get(k) for k in ("key", "summary", "type", "status", "status_name", "start", "end", "epic_key", "project", "url")}
                   | {"epic": str(it.get("epic_summary") or "")[:120], "state": p.get("state", ""), "elapsed": p.get("elapsed"),
                      "note": str(p.get("text") or "")[:160]})
    return out


def leave_events() -> list[dict[str, Any]]:
    summary = _safe(lambda: _sib("leave_ledger").summary(), {})
    out = []
    for rec in summary.get("items") or []:
        if rec.get("status") == "rejected" or not rec.get("date"):
            continue
        kind = "trip" if rec.get("kind") == "trip" else "leave"
        out.append({"id": "l-" + str(rec.get("doc_id") or rec.get("date")), "kind": kind, "title": rec.get("label") or "근태",
                    "start": rec["date"], "end": rec.get("end") or rec["date"], "all_day": True,
                    "status": rec.get("status", ""), "place": str(rec.get("place") or "")[:80]})
    return out


LEAVE_DIR = REPO_ROOT / "reports" / "leave"
PLACES_JSON = LEAVE_DIR / "places.json"
VISIT_LOG_JSON = LEAVE_DIR / "visit_log.json"


def _read(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def _write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def archive_visits(visits: list[dict[str, Any]], keep_days: int = 800) -> None:
    """출장지 기록용: 방문·회의 일정 이름과 장소를 날짜별로 PC 에 남긴다 (포털은 지난 일정을 지운다)."""
    log = _read(VISIT_LOG_JSON, {})
    changed = False
    for v in visits:
        try:
            start = datetime.fromisoformat(str(v.get("start") or "").replace("Z", "+00:00"))
        except ValueError:
            continue
        day = (start.astimezone().date() if start.tzinfo else start.date()).isoformat()
        row = {"name": str(v.get("title") or v.get("name") or "")[:60], "place": str(v.get("place") or "")[:80], "kind": v.get("kind") or ""}
        if row["name"] and row not in log.get(day, []):
            log.setdefault(day, []).append(row)
            changed = True
    cutoff = (date.today() - timedelta(days=keep_days)).isoformat()
    if changed or any(d < cutoff for d in log):
        _write(VISIT_LOG_JSON, {d: rows for d, rows in log.items() if d >= cutoff})


def set_trip_place(doc_id: str, place: str) -> dict[str, Any]:
    doc_id = str(doc_id or "")[:60]
    if not doc_id:
        return {"ok": False, "error": "근태 번호가 없습니다"}
    places = _read(PLACES_JSON, {})
    place = str(place or "").strip()[:200]
    if place:
        places[doc_id] = {"place": place, "by": "me", "at": datetime.now().isoformat(timespec="seconds")}
    else:
        places.pop(doc_id, None)
    _write(PLACES_JSON, places)
    return {"ok": True}


def leave_view(year: int | None = None) -> dict[str, Any]:
    s = _safe(lambda: _sib("leave_ledger").summary(year), {})
    if not s:
        return {}
    places, log = _read(PLACES_JSON, {}), _read(VISIT_LOG_JSON, {})
    items = []
    for r in s.get("items") or []:
        place, by = "", ""
        if r.get("kind") == "trip":
            mine = places.get(str(r.get("doc_id")))
            doc = r.get("trip") or {}
            if mine:
                place, by = mine.get("place", ""), "me"
            elif doc.get("place") or doc.get("reason"):
                place, by = doc.get("place") or doc["reason"], "doc"
            else:
                start, end = r.get("date", ""), r.get("end") or r.get("date", "")
                names = []
                for d, rows in sorted(log.items()):
                    if start <= d <= end:
                        names += [x["name"] + (f" ({x['place']})" if x.get("place") else "") for x in rows if x.get("kind") in ("visit", "meeting", "")]
                if names:
                    place, by = ", ".join(dict.fromkeys(names))[:120], "visit"
        item = {"id": str(r.get("doc_id")), "kind": r.get("kind"), "label": r.get("label") or "", "date": r.get("date", ""),
                "end": r.get("end") or r.get("date", ""), "days": r.get("days", 0), "status": r.get("status", ""),
                "place": place, "place_by": by, "source": r.get("source", "groupware")}
        if r.get("kind") == "trip":
            item["route"] = _safe(lambda: _sib("trip_route").summary(_sib("trip_route").get(item["id"])), None)
            doc = r.get("trip") or {}
            item.update(direct_out=bool(doc.get("direct_out")), direct_in=bool(doc.get("direct_in")), doc_read=bool(doc),
                        doc_place=doc.get("place", ""), times=" ~ ".join(x for x in (doc.get("start_time"), doc.get("end_time")) if x))
        items.append(item)
    items.sort(key=lambda r: r["date"], reverse=True)
    return {"year": s.get("year"), "used": s.get("used_days"), "total": s.get("total_days"), "remaining": s.get("remaining_days"),
            "scheduled": s.get("scheduled_days") or 0, "pending": s.get("pending_days"), "official": s.get("official"), "trip_count": s.get("trip_count"), "trip_days": s.get("trip_days"),
            "months": s.get("months") or [], "items": items, "upcoming": [x.get("doc_id") for x in s.get("upcoming") or []],
            "trip_defaults": _safe(lambda: _sib("trip_route").settings(), {})}


def _refresh_visits() -> None:
    res = _safe(lambda: _sib("hub_chat").visit_api("list"), {"ok": False, "error": "방문 일정을 가져오지 못했습니다"})
    if res.get("ok"):
        _safe(lambda: archive_visits([public_visit(v) for v in res.get("items") or []]), None)
    with _lock:
        if res.get("ok"):
            _visit_cache.update(items=[public_visit(v) for v in res.get("items") or []], error="")
        else:
            _visit_cache.update(error=str(res.get("error") or ""))
        _visit_cache.update(at=time.time(), busy=False)


def visit_events(force: bool = False, wait: bool = False) -> tuple[list[dict[str, Any]], str]:
    """포털 왕복이 몇 초 걸리므로 옛 값을 바로 주고 뒤에서 새로 받는다 (wait=True 면 처음 한 번은 기다린다)."""
    with _lock:
        stale = force or time.time() - _visit_cache["at"] >= VISIT_CACHE_SECONDS
        first = _visit_cache["at"] == 0.0
        start_bg = stale and not (first and wait) and not _visit_cache.get("busy")
        if start_bg:
            _visit_cache["busy"] = True
    if stale and first and wait:
        _refresh_visits()
    elif start_bg:
        threading.Thread(target=_refresh_visits, daemon=True).start()
    with _lock:
        return list(_visit_cache["items"]), _visit_cache["error"]


def visits_loading() -> bool:
    with _lock:
        return _visit_cache["at"] == 0.0


def public_visit(v: dict[str, Any]) -> dict[str, Any]:
    return {"id": "v-" + str(v.get("id") or v.get("code")), "kind": v.get("kind") or "visit", "title": v.get("name") or "",
            "start": v.get("start") or "", "end": v.get("end") or "", "all_day": False, "place": v.get("label") or v.get("address") or "",
            "code": v.get("code") or "", "confirmed": bool(v.get("confirmed")), "map": v.get("map") or "", "kakao": v.get("kakao") or ""}


# --- 대시보드 -------------------------------------------------------------------

def dashboard(hub: Any, snapshot: dict[str, Any], changes: list[dict[str, Any]], mail_rows: list[dict[str, Any]]) -> dict[str, Any]:
    stats = snapshot.get("stats") or {}
    usage = _safe(hub.usage_summary, {})
    extras = _safe(lambda: _sib("portal_sync").brief_extras(_sib("report_view").cached("week"), snapshot,
                                                          hub.usage_summary(30)["days"], changes, _sib("mail_requests").load()), {})
    leave = _safe(lambda: _sib("leave_ledger").summary(), {})
    refresh = _safe(lambda: hub.read_json(hub.REFRESH_STATUS_JSON, {}), {})
    cal = _safe(lambda: hub.read_json(hub.CALENDAR_STATUS_JSON, {}), {})
    mail_stats = _safe(lambda: _sib("mail_log").stats(), {})
    weekly = _safe(hub._weekly_info, {})
    return {
        "kpis": {"overdue": stats.get("overdue", 0), "due_today": stats.get("due_today", 0), "in_progress": stats.get("open_tasks", 0),
                 "pending": sum(1 for c in changes if c.get("status") == "pending"),
                 "unread": sum(1 for m in mail_rows if not m.get("seen"))},
        "recap": extras.get("recap", ""),
        "projects": extras.get("projects", []),
        "metrics": (extras.get("metrics") or {}).get("days", [])[-14:],
        "leave": {"used": leave.get("used_days", 0), "total": leave.get("total_days", 0), "remaining": leave.get("remaining_days", 0),
                  "trips": leave.get("trip_count", 0)},
        "mail": {"today": mail_stats.get("today", 0), "week": mail_stats.get("week", 0), "box_total": mail_stats.get("box_total", 0)},
        "weekly": weekly,
        "status": {
            "refresh_ok": refresh.get("ok", True) is not False, "refresh_at": refresh.get("finished_at", ""), "refresh_error": refresh.get("error", ""),
            "calendar_ok": cal.get("ok", True) is not False and not cal.get("error"), "calendar_at": cal.get("received_at", ""),
            "tokens": usage.get("today_tokens", 0), "budget": usage.get("budget", 0),
        },
    }


def _approvals(changes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for c in changes:
        if c.get("status") not in ("pending", "failed"):
            continue
        out.append({"id": c.get("id"), "kind": "change", "key": c.get("key") or c.get("issue_key") or "", "type": c.get("type") or "",
                    "summary": str(c.get("summary") or "")[:200], "start": c.get("start") or c.get("start_date") or "",
                    "end": c.get("end") or c.get("end_date") or "", "current_end": c.get("current_end") or "",
                    "label": c.get("label") or "", "status": c.get("status"), "error": str(c.get("error") or "")[:160]})
    return out


def snapshot(*, include_visits: bool = True) -> dict[str, Any]:
    hub = _sib("hub_routes")
    sched = _safe(lambda: hub.read_json(hub.TASKS_JSON, {}), {})
    progress = _safe(lambda: _sib("task_progress").cached(), {"tasks": {}})
    changes = _safe(hub.load_changes, [])
    mail_rows = mails()
    events = leave_events()
    visit_error = ""
    if include_visits:
        visits, visit_error = visit_events()
        events += visits
    events.sort(key=lambda e: e.get("start") or "")
    return {
        "app": "kims-hub", "version": 1, "source": "pc",
        "generated_at": datetime.now().isoformat(timespec="seconds"), "today": date.today().isoformat(),
        "jira_base": sched.get("jira_base", ""),
        "tasks": tasks(sched, progress),
        "events": events, "visit_error": visit_error, "loading": (include_visits and visits_loading()) or folders_loading(),
        "mails": mail_rows,
        "files": _annotated(all_files()),
        "approvals": _approvals(changes),
        "prep": _safe(lambda: _sib("prep_work").listing(), []),
        "leave": leave_view(),
        "dev": _safe(lambda: _sib("dev_flow").listing(), []),
        "meetings": _annotated(_safe(lambda: _sib("meeting_notes").listing(), []), "m-"),
        "dev_repos": [c["name"] for c in _safe(lambda: _sib("dev_flow").repo_choices(), [])],
        "dashboard": dashboard(hub, sched, changes, mail_rows),
    }


def cloud_payload() -> dict[str, Any]:
    folder_files(wait=folders_loading())
    data = snapshot(include_visits=False)
    data.pop("approvals", None)
    data.pop("visit_error", None)
    data.pop("loading", None)
    data["files"] = [{k: v for k, v in f.items() if k != "path"} for f in data["files"]]
    for item in data.get("prep") or []:
        for f in item.get("files") or []:
            if f.get("role") == "code":
                f.update(text="", cut=False, pc_only=True)
    return data


def payload_hash(data: dict[str, Any]) -> str:
    stable = {k: v for k, v in data.items() if k != "generated_at"}
    return hashlib.sha1(json.dumps(stable, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
