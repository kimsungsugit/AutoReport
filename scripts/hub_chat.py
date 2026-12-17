"""킴스 허브 챗: 허브에서 말로 시키면 허브 기능을 찾아 실행한다.

1. 규칙으로 먼저 알아듣는다 (근태 기입, 할 일, 연차, 커밋 리포트, 승인 대기, 일정 갱신, 주간보고, 폰 링크). Gemini 호출 없음.
2. 규칙에 안 맞으면 Gemini(gemini-3.5-flash-lite) 함수 호출로 허브 도구를 고른다. 하루 토큰 예산을 따르고 사용량을 기록한다.
3. 읽기 도구와 PC 안에서 끝나는 일(일정 갱신, 주간보고 초안, Claude 대기열)은 바로 한다.
   Jira 반영, 근태신청서 기입, 메일 요청 처리, 설정 변경은 확인 카드를 만들고 사용자가 단추를 눌러야 실행한다.
4. 바깥(Gemini)에는 제목·키·날짜·숫자만 보낸다. 메일 본문 발췌는 보내지 않는다.
5. 그룹웨어 일(메일함 요약, 메일 초안, 일정 등록·수정, 메일 전체 기록, 메일함 이동)은 허브가 직접 못 하므로
   명령 대기열(gw_chat)에 넣고, 그룹웨어 탭의 메일 확장이 자기 챗 도구로 처리해 결과를 돌려준다.
   상신, 결재 승인, 메일 발송은 하지 않는다.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent
CHAT_DIR = REPO_ROOT / "reports" / "chat"
HISTORY_LOG = CHAT_DIR / "history.jsonl"
PENDING_JSON = CHAT_DIR / "pending.json"
PENDING_TTL = timedelta(hours=2)
MAX_TOOL_ROUNDS = 4
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
WEEKDAYS = "월화수목금토일"
_lock = threading.Lock()


# --- 모듈 찾기 ------------------------------------------------------------------

def _hub():
    module = sys.modules.get("scripts.hub_routes") or sys.modules.get("hub_routes")
    if module is None:
        try:
            from scripts import hub_routes as module  # type: ignore
        except ImportError:
            import hub_routes as module  # type: ignore
    return module


def _mod(name: str):
    return _hub()._sibling(name)


# --- 확인 카드 보관 ----------------------------------------------------------------

def _load_pending() -> dict[str, Any]:
    try:
        data = json.loads(PENDING_JSON.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    cutoff = (datetime.now() - PENDING_TTL).isoformat()
    return {k: v for k, v in data.items() if v.get("created_at", "") >= cutoff and v.get("status") == "pending"}


def _save_pending(data: dict[str, Any]) -> None:
    CHAT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = PENDING_JSON.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, PENDING_JSON)


def _card(action: str, args: dict[str, Any], title: str, detail: str, button: str, warnings: list[str] | None = None) -> dict[str, Any]:
    card = {"id": secrets.token_hex(6), "action": action, "args": args, "title": title, "detail": detail,
            "button": button, "warnings": warnings or [], "status": "pending",
            "created_at": datetime.now().isoformat(timespec="seconds")}
    with _lock:
        pending = _load_pending()
        pending[card["id"]] = card
        _save_pending(pending)
    return {k: card[k] for k in ("id", "title", "detail", "button", "warnings")}


def _log(entry: dict[str, Any]) -> None:
    try:
        CHAT_DIR.mkdir(parents=True, exist_ok=True)
        with HISTORY_LOG.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"ts": datetime.now().isoformat(timespec="seconds"), **entry}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def history(limit: int = 40) -> list[dict[str, Any]]:
    if not HISTORY_LOG.exists():
        return []
    lines = HISTORY_LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-limit:]
    out = []
    for line in lines:
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        out.append({k: item.get(k) for k in ("ts", "role", "text", "cards") if item.get(k) is not None})
    return out


# --- 읽기 도구 ------------------------------------------------------------------

def _md(day: str) -> str:
    return f"{int(day[5:7])}/{int(day[8:10])}" if day and len(day) >= 10 else "-"


def tool_tasks(scope: str = "today") -> dict[str, Any]:
    hub = _hub()
    snap = hub.read_json(hub.TASKS_JSON, {})
    progress = (_mod("task_progress").cached() or {}).get("tasks", {})
    today = date.today()
    week_end = (today + timedelta(days=6 - today.weekday())).isoformat()
    rows = []
    for it in snap.get("items") or []:
        if it.get("type") != "task" or it.get("status") == "done":
            continue
        end = it.get("end") or ""
        if scope == "overdue" and not (end and end < today.isoformat()):
            continue
        if scope == "today" and not (end and end <= today.isoformat()):
            continue
        if scope == "week" and not (end and end <= week_end):
            continue
        rows.append({"key": it.get("key"), "summary": str(it.get("summary") or "")[:90], "end": end,
                     "status": it.get("status_name") or it.get("status"), "project": it.get("project") or "",
                     "overdue": bool(end and end < today.isoformat()),
                     "progress": (progress.get(it.get("key")) or {}).get("text", "")})
    rows.sort(key=lambda r: (not r["overdue"], r["end"] or "9999"))
    return {"scope": scope, "count": len(rows), "items": rows[:20], "jira_fetched_at": snap.get("generated_at", "")}


def tool_task(key: str) -> dict[str, Any]:
    hub = _hub()
    key = str(key or "").strip().upper()
    for it in (hub.read_json(hub.TASKS_JSON, {}).get("items") or []):
        if it.get("key") == key:
            prog = ((_mod("task_progress").cached() or {}).get("tasks", {}) or {}).get(key, {})
            return {k: it.get(k) for k in ("key", "type", "summary", "status_name", "start", "end", "project", "parent", "url")} | {"progress": prog.get("text", "")}
    return {"error": f"{key} 를 일정에서 찾지 못했습니다. 일정 새로고침이 필요할 수 있습니다"}


def tool_leave(year: int | None = None) -> dict[str, Any]:
    s = _mod("leave_ledger").summary(int(year) if year else None) or {}
    items = [{k: i.get(k) for k in ("date", "end", "kind", "label", "days", "status")} for i in (s.get("items") or [])][-8:]
    out = {k: s.get(k) for k in ("year", "used_days", "scheduled_days", "pending_days", "total_days", "remaining_days", "trip_count", "trip_days", "counts")}
    official = s.get("official") or {}
    if official:
        out["hr_official"] = {k: official.get(k) for k in ("basis", "data_until", "total", "used", "remaining", "added", "after_basis", "estimated_remaining")}
        out["hr_official"]["missing"] = [f"{m['date']} {m['label']}" for m in (official.get("missing") or [])][:10]
    out["recent"] = items
    return out


def tool_report(period: str = "week", project: str = "") -> dict[str, Any]:
    d = _mod("report_view").cached(period if period in ("day", "week", "month") else "week")
    rows = []
    for p in d.get("projects") or []:
        if project and project.lower() not in p["name"].lower():
            continue
        c = p["current"]
        rows.append({"project": p["name"], "commits": c["commits"], "previous_commits": p["previous_commits"],
                     "files": c["files"], "added": c["added"], "removed": c["removed"], "uncommitted": p["dirty"],
                     "last_commit": p["last_commit"], "areas": [a["name"] for a in c["areas"][:3]],
                     "recent": [r["subject"][:80] for r in c["recent"][:5]], "jira_open": p.get("jira_open", 0),
                     "jira_late": p.get("jira_late", 0)})
    return {"period": d.get("label"), "start": d.get("start"), "end": d.get("end"), "total": d.get("total"),
            "projects": rows, "skipped": [s["name"] for s in d.get("skipped") or []]}


def tool_approvals() -> dict[str, Any]:
    hub = _hub()
    changes = [{"id": c["id"], "key": c.get("key"), "type": c.get("type"), "end": c.get("end"), "summary": c.get("summary"),
                "text": str(c.get("text") or "")[:80], "status": c.get("status"), "source": c.get("source")}
               for c in hub.load_changes() if c.get("status") in ("pending", "failed")]
    mails = [{"id": m.get("id"), "subject": m.get("subject"), "sender": m.get("sender"), "due": m.get("due"),
              "status": m.get("status")} for m in _mod("mail_requests").load() if m.get("status") in ("pending", "review", "failed")]
    prep = [r for r in tool_prep()["items"] if r.get("status_label") == "승인 대기"]
    return {"jira_changes": changes, "mail_requests": mails[-10:], "prep": prep}


def _plan_rows(preview: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"작업": t.get("summary"), "기간": f"{t.get('start')}~{t.get('end')}", "완료로 등록": bool(t.get("done")),
             "부작업": [{"이름": s.get("summary"), "기간": f"{s.get('start')}~{s.get('end')}", "완료로 등록": bool(s.get("done"))}
                      for s in t.get("subs") or []]} for t in preview.get("tasks") or []]


def tool_dev(name: str = "") -> dict[str, Any]:
    """새 개발 프로젝트: 단계, 등록된 Jira, 승인 대기 중인 계획서의 'Jira 에 만들 것'(작업·부작업)."""
    dev, prep = _mod("dev_flow"), _mod("prep_work")
    out = []
    for v in dev.listing():
        if name and name.replace(" ", "").lower() not in str(v.get("name") or "").replace(" ", "").lower():
            continue
        steps = {s["stage"]: s for s in v.get("steps") or []}
        item = {"name": v.get("name"), "repo": v.get("repo_name"), "now": dev.LABEL.get(v.get("stage"), v.get("stage")),
                "steps": [f"{s['label']}: {prep.STATUS.get(s.get('status'), '-') if s.get('status') else '-'}" for s in v.get("steps") or []],
                "epic": v.get("epic_key"), "jira": [{k: j.get(k) for k in ("key", "kind", "summary", "start", "end")} for j in v.get("jira") or []]}
        pid = (steps.get("plan") or {}).get("prep_id")
        pi = prep.get(pid) if pid else None
        if pi and pi.get("status") in ("review", "preparing"):
            pv = dev.plan_preview(pi) if pi.get("status") == "review" else {}
            item["plan_pending"] = {"status": prep.STATUS.get(pi.get("status")), "title": pi.get("title"),
                                    "epic": pv.get("epic_key") or pv.get("epic"), "tasks": _plan_rows(pv),
                                    "note": "승인하면 이대로 Jira 에 만든다" if pv else "Claude 가 쓰는 중"}
        out.append(item)
    return {"projects": out}


def tool_prep() -> dict[str, Any]:
    """준비함(승인 대기·준비 중·최근 완료): 종류·제목·상태·메모. 초안 본문은 넣지 않는다."""
    rows = []
    for i in _mod("prep_work").listing():
        rows.append({k: i.get(k) for k in ("id", "label", "title", "status_label", "due", "note")})
    return {"items": rows[:25]}


def tool_find_files(query: str) -> dict[str, Any]:
    """PC 파일·문서 기록부·저장된 메일 첨부를 이름으로 찾는다 (내용은 돌려주지 않음)."""
    files = []
    q = [w for w in str(query or "").lower().split() if w]
    for f in _mod("app_data").all_files():
        title = str(f.get("title") or "").lower()
        if q and all(w in title for w in q):
            files.append({k: f.get(k) for k in ("title", "folder", "modified", "source")})
    return {"files": files[:15], "note": "열기·보내기·AI 요약은 '<이름> 파일 찾아줘' → 'N번 열어줘/보내줘/요약해줘'"}


def tool_mails(query: str = "", days: int = 30) -> dict[str, Any]:
    rows = _mod("mail_log").search(str(query or ""), int(days or 30), 15)
    return {"count": len(rows), "mails": [{k: m.get(k) for k in ("subject", "from_name", "date", "seen", "attach")} for m in rows]}


def tool_docs() -> dict[str, Any]:
    return {"docs": [{k: d.get(k) for k in ("id", "title", "kind", "author", "updated_at", "versions")} for d in _mod("doc_registry").listing(10)]}


def tool_status() -> dict[str, Any]:
    hub = _hub()
    r = hub.read_json(hub.REFRESH_STATUS_JSON, {})
    c = hub.read_json(hub.CALENDAR_STATUS_JSON, {})
    u = hub.usage_summary()
    return {"schedule_refresh": {"ok": r.get("ok"), "finished_at": r.get("finished_at"), "error": r.get("error")},
            "calendar": {"ok": c.get("ok"), "last_sync_at": c.get("received_at"), "error": c.get("error")},
            "portal": {k: v for k, v in hub._portal_info().items() if k in ("enabled", "ok", "last_sync_at", "error")},
            "claude_jobs": _mod("claude_jobs").summary(), "llm_today_tokens": u.get("today_tokens"), "llm_budget": u.get("budget")}


# --- 바로 하는 일 (PC 안에서 끝남) ---------------------------------------------------

def act_refresh() -> dict[str, Any]:
    return {"started": _hub().start_refresh(), "note": "Jira에서 일정을 다시 가져옵니다. 1분쯤 걸립니다"}


def act_weekly() -> dict[str, Any]:
    rc = _mod("weekly_digest").run([])
    info = _hub()._weekly_info()
    return {"ok": rc == 0, "week": info.get("week"), "items": info.get("items"), "view": "/hub/weekly",
            "note": "Jira 댓글은 승인 대기에 올라가고, 승인해야 반영됩니다"}


def act_phone_link() -> dict[str, Any]:
    return _hub()._portal_module().send_login_link()


def act_ask_claude(request: str) -> dict[str, Any]:
    jobs = _mod("claude_jobs")
    job_id = secrets.token_hex(4)
    path = REPO_ROOT / "reports" / "claude_jobs" / "results" / f"chat-{date.today().isoformat()}-{job_id}.md"
    job = jobs.enqueue("chat_request", f"chat-{job_id}", {"request": str(request)[:2000], "path": str(path)})
    return {"queued": True, "job_id": job["id"], "result_path": str(path),
            "note": "Claude 예약 작업(평일 08:40, 12:40, 17:40)이 처리해 결과 파일을 만들고 문서 기록부에 남깁니다"}


def act_annual_review() -> dict[str, Any]:
    return _mod("annual_review").build()


def _fmt_review(res: dict[str, Any]) -> str:
    commits = ", ".join(f"{p} {n}건" for p, n in (res.get("commits") or {}).items()) or "없음"
    lines = [f"연말 성과 정리 초안을 만들었습니다. 끝낸 Jira 작업 {res.get('done', 0)}건, 커밋 {commits}."]
    if res.get("jira_note"):
        lines.append(f"{res['jira_note']}. 회사망에서 다시 시키면 Jira 작업이 채워집니다.")
    if res.get("doc_id"):
        lines.append(f"보기: /hub/doc/{res['doc_id']}")
    if res.get("job"):
        lines.append("요약 문단은 Claude 예약 작업(평일 08:40·12:40·17:40)이 채웁니다.")
    return "\n".join(lines)


def act_meetings() -> dict[str, Any]:
    hub = _hub()
    state = hub.meeting_status()
    if not (state.get("setup") or {}).get("ok"):
        started = hub.start_meeting_job("setup") if not state.get("job_running") else {"started": False}
        return {"stage": "setup", "started": bool(started.get("started")), "error": started.get("error", ""), "state": state}
    if state.get("waiting") and not state.get("running"):
        started = hub.start_meeting_job("run")
        return {"stage": "run", "started": bool(started.get("started")), "error": started.get("error", ""), "state": state}
    return {"stage": "idle", "state": state}


def _fmt_meetings(res: dict[str, Any]) -> str:
    state = res.get("state") or {}
    if res.get("error"):
        return f"회의록 처리를 시작하지 못했습니다: {res['error']}"
    if res["stage"] == "setup":
        return ("회의 녹음 전사 도구(faster-whisper)를 설치하는 중입니다. 처음 한 번만 하며 프로그램과 모델을 받는 데 몇 분 걸립니다. "
                "끝나면 같은 말을 다시 해 주세요.")
    lines = []
    if res["stage"] == "run":
        lines.append(f"녹음 {len(state.get('waiting') or [])}개를 받아 적기 시작했습니다. 1시간 녹음에 10~30분쯤 걸리며, 끝나면 앱 '회의' 탭에 회의록이 올라옵니다.")
    elif state.get("running"):
        lines.append("지금 녹음을 받아 적는 중입니다.")
    else:
        lines.append(f"받은 녹음이 없습니다. 녹음 파일을 {state.get('inbox')} 폴더에 넣고 다시 말해 주세요.")
    notes = state.get("notes") or []
    if notes:
        lines.append("최근 회의록: " + ", ".join(f"{n['name']}{'' if n['filled'] else '(요약 대기)'}" for n in notes[:5]))
    lines.append("회의 목록·요약·녹음 듣기는 앱의 '회의' 탭에서 볼 수 있습니다.")
    return "\n".join(lines)


def act_groupware(request: str) -> dict[str, Any]:
    cmd = _hub().queue_command({"action": "gw_chat", "message": str(request or "")})
    return {"queued": True, "command_id": cmd["id"],
            "note": "그룹웨어 탭의 메일 확장이 처리합니다. 30초~1분 뒤 결과가 챗에 표시됩니다"}


GW_STATUS = {"90": "종결", "10": "임시", "20": "진행", "30": "진행"}


def tool_gw_docs(only_open: bool = False) -> dict[str, Any]:
    out = []
    for src in _hub().gw_docs():
        docs = [d for d in src.get("docs") or [] if not only_open or d.get("sts") != "90"]
        out.append({"list": src.get("label"), "captured_at": src.get("captured_at"), "count": len(docs),
                    "docs": [{"title": d.get("title"), "status": GW_STATUS.get(d.get("sts"), d.get("sts")), "date": d.get("rep"),
                              "mine": d.get("mine"), "rejected": d.get("reject") in ("Y", "1")} for d in docs[:15]]})
    if not out:
        return {"lists": [], "note": "아직 받은 목록이 없습니다. 그룹웨어 홈이나 결재수신함 시행문서를 한 번 열면 메일 확장이 목록을 보내 줍니다"}
    return {"lists": out}


# --- 방문·약속 일정 (폰 포털 Worker 가 주소 후보, 출발 알림, 카카오톡 캘린더를 맡는다) -------------------
# 허브 챗, 텔레그램, Gemini 어느 쪽에서 넣어도 같은 Worker 일정 목록 하나에 들어간다.

VISIT_PREFIX_RE = re.compile(r"^(?:일정|방문|출장|약속|미팅|회의)\s*[:：]?\s*\d{1,2}[/.\-]\d{1,2}\s+\d{1,2}\s*(?::\d{2}|시)")
VISIT_NATURAL_RE = re.compile(
    r"^(?:(?P<rel>오늘|내일|모레)|(?P<m>\d{1,2})[/.\-](?P<d>\d{1,2})|(?P<m2>\d{1,2})월\s*(?P<d2>\d{1,2})일)\s*"
    r"(?:(?P<ampm>오전|오후)\s*)?(?P<h>\d{1,2})\s*(?::(?P<min>\d{2})|시(?:\s*(?P<min2>\d{1,2})\s*분|\s*(?P<half>반))?)\s*(?:에\s+|에(?=\S))?"
    r"(?P<rest>.*?)\s*(?:에서|에|으로|로)?\s*(?P<kind>방문|출장|미팅|약속|회의)\s*(?P<dur>\(?\s*\d{1,3}\s*(?:분|시간)(?:\s*\d{1,2}\s*분)?\s*\)?)?\s*"
    r"(?:일정\s*)?(?:잡아\s*줘|등록(?:해\s*줘)?|넣어\s*줘|추가(?:해\s*줘)?|해\s*줘)?\s*$")
VISIT_ADDR_RE = re.compile(r"^주소\s*(?P<code>[0-9a-f]{4,12})?\s*[:：]\s*(?P<query>.+)$", re.S)
VISIT_CANCEL_RE = re.compile(r"^(?:일정|방문|약속)\s*취소\s+(?P<code>[0-9a-f]{4,12})$")
VISIT_LIST_RE = re.compile(r"^(?:/?일정|(?:방문|약속|회의)\s*일정(?:\s*목록)?|일정\s*목록|약속\s*목록|방문\s*목록|회의\s*목록|예정된?\s*(?:방문|약속|일정|회의))\s*(?:보여\s*줘|알려\s*줘)?\s*\??$")


def canonical_visit(text: str, today: date | None = None) -> str | None:
    raw = str(text or "").strip()
    if VISIT_PREFIX_RE.match(raw):
        return re.sub(r"^미팅", "일정", raw)
    m = VISIT_NATURAL_RE.match(raw)
    if not m:
        return None
    today = today or date.today()
    if m.group("rel"):
        day = today + timedelta(days={"오늘": 0, "내일": 1, "모레": 2}[m.group("rel")])
        month, dom = day.month, day.day
    else:
        month, dom = int(m.group("m") or m.group("m2")), int(m.group("d") or m.group("d2"))
    hour = int(m.group("h"))
    minute = int(m.group("min") or m.group("min2") or (30 if m.group("half") else 0))
    if m.group("ampm") == "오후" and hour < 12:
        hour += 12
    elif not m.group("ampm") and 1 <= hour <= 6:
        hour += 12
    if hour > 23 or minute > 59:
        return None
    place = re.sub(r"(?:에서|에|으로|로)$", "", m.group("rest").strip()).strip()
    when = f"{month}/{dom} {hour:02d}:{minute:02d}"
    dur_text = re.sub(r"[()\s]", "", m.group("dur") or "")
    dur = f" ({dur_text})" if dur_text else ""
    if m.group("kind") == "회의":
        name = place if place.endswith("회의") else (f"{place} 회의" if place else "회의")
        return f"회의: {when} {name}{dur}"
    if not place:
        return None
    return f"{'약속' if m.group('kind') == '약속' else '일정'}: {when} {place}{dur}"


def visit_api(action: str, **payload: Any) -> dict[str, Any]:
    ps = _mod("portal_sync")
    cfg = ps.portal_config()
    if not cfg.get("enabled"):
        return {"ok": False, "error": "폰 포털 설정(PORTAL_URL, PORTAL_PC_SECRET)이 없어 방문 일정을 넣을 수 없습니다"}
    try:
        return ps._post(cfg, "/api/pc/visit", {"action": action, **payload})
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {"ok": False, "error": "폰 포털이 아직 방문 일정 기능이 없는 옛 버전입니다. 포털을 배포하면 됩니다."}
        return {"ok": False, "error": f"폰 포털 오류 ({exc.code})"}
    except Exception as exc:
        return {"ok": False, "error": f"폰 포털에 연결하지 못했습니다 ({type(exc).__name__})"}


def _visit_cards(item: dict[str, Any]) -> list[dict[str, Any]]:
    return [_card("visit_pick", {"id": item["id"], "rev": item.get("rev", 1), "index": c["index"]},
                  f"{c['index'] + 1}번: {c['label']}", f"{item['when']} {item['name']} 주소로 확정하고 출발 알림을 겁니다", "확정")
            for c in item.get("candidates") or []]


RECORD_LINE = "시작 시각에 폰의 '회의 녹음' 앱이 녹음할지 묻고, 녹음은 PC로 넘어가 회의록이 됩니다."


def _visit_text(item: dict[str, Any]) -> str:
    code = item.get("code") or item["id"][:4]
    if item.get("kind") == "meeting" and item.get("lat") is None:
        kakao = {"ok": "\n카카오톡 캘린더에도 넣었습니다."}.get(item.get("kakao", ""), f"\n카카오톡 캘린더: {item['kakao']}" if item.get("kakao") else "")
        return f"{item['when']}~{item.get('until', '')} {item['name']} 등록\n{RECORD_LINE}{kakao}\n취소는 \"일정 취소 {code}\""
    if item.get("candidates"):
        lines = [f"{item['when']} {item['name']}: 어느 곳이 맞나요? 지도로 확인하고 아래 카드에서 확정하세요."]
        lines += [f"{c['index'] + 1}. {c['label']} {c['map']}" for c in item["candidates"]]
        if item.get("confirmed"):
            lines.append(f"지금 주소는 {item['label']} 입니다.")
        else:
            lines.append("확정 전에는 1번 기준으로 출발 시간을 계산합니다.")
        lines.append(f"목록에 없으면 \"주소 {code}: 정확한 도로명 주소\"로 다시 찾거나, 텔레그램에서 📎 → 위치로 지도에서 찍어 보내세요.")
        return "\n".join(lines)
    if item.get("lat") is None:
        return (f"{item['when']} {item['name']} 일정을 넣었지만 위치를 찾지 못했습니다.\n"
                f"\"주소 {code}: 경기 화성시 동탄대로 123\"처럼 도로명 주소를 보내 주세요.")
    kakao = {"ok": "\n카카오톡 캘린더에도 넣었습니다."}.get(item.get("kakao", ""), f"\n카카오톡 캘린더: {item['kakao']}" if item.get("kakao") else "")
    record = "" if item.get("kind") == "appt" else "\n" + RECORD_LINE
    return (f"{item['when']} {item['name']} 등록\n주소: {item['label']} {item.get('map', '')}\n"
            f"출발 1시간 전과 출발할 때 폰(텔레그램·ntfy)으로 차 이동 시간을 알려 드립니다.{record}{kakao}\n"
            f"주소가 다르면 \"주소 {code}: 정확한 주소\", 취소는 \"일정 취소 {code}\"")


def _visit_out(res: dict[str, Any]) -> dict[str, Any]:
    if not res.get("ok"):
        return {"text": res.get("error") or "방문 일정을 처리하지 못했습니다."}
    item = res["item"]
    return {"text": _visit_text(item), "cards": _visit_cards(item)}


def act_visit(text: str) -> dict[str, Any]:
    canon = canonical_visit(text)
    if not canon:
        return {"text": "날짜와 시각을 알아보지 못했습니다. 예: \"일정: 12/15 14:00 그린코어, 경기 화성시 동탄대로 123\" 또는 \"내일 오후 2시 그린코어 방문\""}
    return _visit_out(visit_api("add", text=canon))


def act_visit_address(code: str, query: str) -> dict[str, Any]:
    return _visit_out(visit_api("address", code=code or "", query=query))


def tool_visits() -> dict[str, Any]:
    res = visit_api("list")
    if not res.get("ok"):
        return {"error": res.get("error", "")}
    return {"items": [{k: v.get(k) for k in ("code", "when", "until", "name", "label", "confirmed", "kakao", "kind")} for v in res.get("items") or []]}


def _fmt_visits(res: dict[str, Any]) -> str:
    if res.get("error"):
        return res["error"]
    items = res.get("items") or []
    if not items:
        return "예정된 회의·방문·약속이 없습니다."
    marks = lambda v: " (주소 확인 필요)" if not v.get("confirmed") else ""  # noqa: E731
    tag = lambda v: "[회의] " if v.get("kind") == "meeting" else ""  # noqa: E731
    return "예정된 회의·방문·약속\n" + "\n".join(f"- {v['when']} {tag(v)}{v['name']}{marks(v)} [{v['code']}]" for v in items)


def add_visit_tool(date_str: str, time_str: str, place: str, address: str = "", kind: str = "visit", minutes: int = 0) -> dict[str, Any]:
    try:
        day = date.fromisoformat(str(date_str))
        hh, mm = (int(x) for x in str(time_str).split(":")[:2])
    except ValueError:
        return {"error": "date 는 YYYY-MM-DD, time 은 HH:MM"}
    prefix = {"meeting": "회의", "appt": "약속"}.get(str(kind), "일정")
    dur = f" ({int(minutes)}분)" if minutes and 5 <= int(minutes) <= 720 else ""
    text = f"{prefix}: {day.month}/{day.day} {hh:02d}:{mm:02d} {place}" + (f", {address}" if address else "") + dur
    out = _visit_out(visit_api("add", text=text))
    return {"cards": out.get("cards") or [], "summary": out["text"]}


def card_visit_cancel(code: str) -> dict[str, Any]:
    items = (visit_api("list").get("items") or [])
    hit = next((v for v in items if v.get("code") == str(code)[:4] or v.get("id", "").startswith(str(code))), None)
    if not hit:
        return {"error": "그 번호의 방문 일정이 없습니다"}
    card = _card("visit_cancel", {"code": hit["code"]}, f"{hit['when']} {hit['name']} 일정 취소", "출발 알림과 카카오톡 캘린더 일정도 함께 지웁니다.", "취소하기")
    return {"card": card, "status": "사용자 확인을 기다림"}


def act_kakao() -> dict[str, Any]:
    res = visit_api("kakao")
    if not res.get("ok"):
        return {"text": res.get("error") or "카카오 연결 상태를 가져오지 못했습니다."}
    st = res.get("status") or {}
    if not st.get("key"):
        return {"text": res.get("guide", "") + "\n\n(PC에서 하려면 .env 에 KAKAO_REST_KEY 를 넣고 포털 시크릿 올리기를 실행해도 됩니다.)"}
    if st.get("linked") and "talk_calendar" not in str(st.get("scope", "")):
        return {"text": f"카카오 로그인은 됐지만 톡캘린더 권한 동의가 빠졌습니다 (받은 권한: {st.get('scope') or '없음'}). 아래 링크로 다시 로그인하고 '톡캘린더' 항목에 동의해 주세요.\n{res.get('link', '')}"}
    if st.get("linked"):
        return {"text": f"카카오톡 캘린더 연결됨 ({str(st.get('linked_at', ''))[:10]}). 확정한 방문 일정이 카카오톡 캘린더에도 들어갑니다.\n다시 로그인하려면: {res.get('link', '')}"}
    return {"text": f"카카오 앱 키는 있고 로그인만 남았습니다. 폰이나 이 PC에서 아래 링크를 열어 카카오 로그인 후 톡캘린더에 동의하세요 (12시간 유효).\n{res.get('link', '')}"}


# --- 확인 카드가 필요한 일 -----------------------------------------------------------

def card_attendance(kind: str = "", start: str = "", end: str = "", reason: str = "", place: str = "", text: str = "",
                    approvers: str = "") -> dict[str, Any]:
    hc = _mod("hub_command")
    if text:
        intent = hc.parse_command(text)
    else:
        if kind not in hc.LABELS:
            return {"error": "kind 는 annual, half_am, half_pm, quarter_am, quarter_pm, trip 중 하나"}
        intent = hc.parse_command(f"{start} ~ {end or start} {hc.LABELS[kind]}")
        if intent.get("action") in ("leave", "trip"):
            intent["reason"], intent["place"] = str(reason or "")[:100], str(place or "")[:60] if kind == "trip" else ""
            extra = (f", 장소 {intent['place']}" if intent["place"] else "") + \
                    (f", {'목적' if kind == 'trip' else '사유'} {intent['reason']}" if intent["reason"] else "")
            intent["message"] = intent["message"].split(",")[0] + extra
            names = hc.parse_approvers("결재 " + str(approvers))[0] if approvers else []
            if names:
                intent["approvers"], intent["approvers_default"] = names, False
            if intent.get("approvers"):
                intent["message"] += ", 결재 " + " → ".join(intent["approvers"]) + (" (기본)" if intent.get("approvers_default") else "")
    if intent.get("action") not in ("leave", "trip"):
        return {"error": intent.get("message") or "근태 내용을 알아듣지 못했습니다"}
    card = _card("attendance", {"intent": intent}, intent["message"],
                 "근태신청서 팝업을 열어 채워 둡니다" + (" (결재선 1차·2차까지)" if intent.get("approvers") else "") +
                 ". 근무일 근무 시간이 아니면 다음 근무일 08:40에 하고, 같은 근태가 이미 있으면 건너뜁니다. 상신은 직접 누르세요.",
                 "근태신청서 채우기", intent.get("warnings") or [])
    return {"card": card, "status": "사용자 확인을 기다림"}


def card_jira(key: str, type: str, end: str = "", start: str = "", text: str = "") -> dict[str, Any]:  # noqa: A002
    key = str(key or "").strip().upper()
    item = tool_task(key)
    summary = item.get("summary") or ""
    if type == "dates":
        what = f"마감 {_md(item.get('end') or '')} → {_md(end)}"
    elif type == "complete":
        what = "완료로 바꾸기"
    elif type == "comment":
        what = "댓글: " + str(text or "")[:120]
    else:
        return {"error": "type 은 dates, complete, comment 중 하나"}
    args = {"key": key, "type": type, "end": end, "start": start, "text": text, "summary": summary}
    card = _card("jira_change", args, f"{key} {what}", summary or "Jira에 바로 반영합니다", "Jira에 반영")
    return {"card": card, "status": "사용자 확인을 기다림"}


def card_decide_change(id: str, approve: bool) -> dict[str, Any]:  # noqa: A002
    change = next((c for c in _hub().load_changes() if c.get("id") == id), None)
    if not change:
        return {"error": "승인 대기에서 그 항목을 찾지 못했습니다"}
    title = f"{change.get('key')} {'승인' if approve else '거절'}"
    card = _card("decide_change", {"id": id, "approve": bool(approve)}, title, str(change.get("summary") or ""),
                 "승인하고 Jira에 반영" if approve else "거절")
    return {"card": card, "status": "사용자 확인을 기다림"}


def card_decide_mail(id: str, approve: bool) -> dict[str, Any]:  # noqa: A002
    item = next((m for m in _mod("mail_requests").load() if m.get("id") == id), None)
    if not item:
        return {"error": "메일 요청을 찾지 못했습니다"}
    card = _card("decide_mail", {"id": id, "approve": bool(approve)}, ("작업 만들기: " if approve else "무시: ") + str(item.get("subject") or ""),
                 "승인하면 Jira 작업을 만듭니다" if approve else "요청 목록에서 뺍니다", "Jira 작업 만들기" if approve else "무시")
    return {"card": card, "status": "사용자 확인을 기다림"}


def card_project_report(project: str, include: bool) -> dict[str, Any]:
    names = [p["name"] for p in _mod("report_view").load_projects()]
    match = next((n for n in names if n.lower() == str(project).lower()), None)
    if not match:
        return {"error": f"프로젝트 이름은 {', '.join(names)} 중 하나"}
    card = _card("project_report", {"name": match, "include": bool(include)}, f"{match} {'리포트에 넣기' if include else '건너뛰기'}",
                 "리포트, 주간보고, 브리핑에 적용됩니다. 자동 커밋과 Jira 연동은 그대로입니다.", "바꾸기")
    return {"card": card, "status": "사용자 확인을 기다림"}


def confirm(card_id: str, ctx: Any) -> dict[str, Any]:
    with _lock:
        pending = _load_pending()
        card = pending.get(card_id)
        if not card:
            return {"ok": False, "message": "확인 카드가 없거나 시간이 지났습니다. 다시 말해 주세요"}
        card["status"] = "running"
        _save_pending({k: v for k, v in pending.items() if k != card_id})
    hub, args = _hub(), card["args"]
    try:
        if card["action"] == "attendance":
            cmd = hub.queue_command(args["intent"])
            run_at = cmd.get("run_at", "")
            later = run_at and datetime.fromisoformat(run_at) > datetime.now() + timedelta(minutes=2)
            message = (f"{run_at[5:16].replace('T', ' ')}에 근태신청서를 채우도록 예약했습니다" if later
                       else "메일 확장에 보냈습니다. 30초 안에 근태신청서 팝업이 열리고 채워집니다. 상신은 직접 누르세요")
            result = {"ok": True, "message": message}
        elif card["action"] == "jira_change":
            change = hub.create_change({**args, "source": "chat"})
            done = hub.decide_change(change["id"], True, ctx, via="chat")
            ok = done.get("status") == "approved"
            result = {"ok": ok, "message": f"{args['key']} Jira에 반영했습니다" if ok else f"반영하지 못했습니다: {done.get('error', '')}"}
        elif card["action"] == "decide_change":
            done = hub.decide_change(args["id"], args["approve"], ctx, via="chat")
            ok = done.get("status") in ("approved", "rejected")
            result = {"ok": ok, "message": ("Jira에 반영했습니다" if args["approve"] else "거절했습니다") if ok else f"처리하지 못했습니다: {done.get('error', '')}"}
        elif card["action"] == "decide_mail":
            item = _mod("mail_requests").decide(args["id"], args["approve"], ctx.provider_getter() if args["approve"] else None)
            ok = item.get("status") in ("approved", "dismissed")
            result = {"ok": ok, "message": (f"{item.get('created_key')} 작업을 만들었습니다" if item.get("created_key") else "무시했습니다") if ok else f"처리하지 못했습니다: {item.get('error', '')}"}
        elif card["action"] == "visit_pick":
            res = visit_api("pick", **args)
            result = {"ok": bool(res.get("ok")), "message": _visit_text(res["item"]) if res.get("ok") else res.get("error", "확정하지 못했습니다")}
        elif card["action"] == "visit_cancel":
            res = visit_api("cancel", code=args["code"])
            result = {"ok": bool(res.get("ok")), "message": "방문 일정을 취소했습니다" if res.get("ok") else "취소하지 못했습니다 (이미 지났거나 없는 일정)"}
        elif card["action"] == "project_report":
            _mod("report_view").set_report(args["name"], args["include"])
            result = {"ok": True, "message": f"{args['name']}: {'리포트에 넣었습니다' if args['include'] else '건너뜁니다'}"}
        else:
            result = {"ok": False, "message": "알 수 없는 카드입니다"}
    except Exception as exc:
        result = {"ok": False, "message": f"실패했습니다: {exc}"[:300]}
    _log({"role": "system", "text": f"[{card['title']}] {result['message']}"})
    return result


def cancel(card_id: str) -> dict[str, Any]:
    with _lock:
        pending = _load_pending()
        existed = pending.pop(card_id, None) is not None
        _save_pending(pending)
    return {"ok": existed}


# --- 도구 목록 (Gemini 함수 선언과 실행 함수) -----------------------------------------------

def _p(props: dict[str, Any] | None = None, required: list[str] | None = None) -> dict[str, Any]:
    schema: dict[str, Any] = {"type": "OBJECT", "properties": props or {}}
    if required:
        schema["required"] = required
    return schema


S = {"type": "STRING"}
TOOLS: dict[str, tuple[str, dict[str, Any], Callable[..., dict[str, Any]]]] = {
    "get_tasks": ("Jira 작업 목록. scope: today(오늘까지 마감, 지난 것 포함), week(이번 주까지), overdue(지연만), all(열린 작업 전부)",
                  _p({"scope": {"type": "STRING", "enum": ["today", "week", "overdue", "all"]}}), tool_tasks),
    "get_task": ("Jira 작업 하나의 일정·상태·진척", _p({"key": S}, ["key"]), tool_task),
    "get_leave": ("연차·반차·출장 사용 현황과 남은 연차", _p({"year": {"type": "INTEGER"}}), tool_leave),
    "get_activity_report": ("프로젝트별 커밋 활동 리포트 (커밋 수, 바뀐 파일·줄, 많이 바뀐 곳, 최근 커밋, 커밋 안 한 변경)",
                            _p({"period": {"type": "STRING", "enum": ["day", "week", "month"]}, "project": S}), tool_report),
    "list_approvals": ("승인 대기 중인 Jira 변경과 메일 요청 목록 (id 포함)", _p(), tool_approvals),
    "search_mails": ("기록된 메일을 제목·보낸 사람으로 찾기", _p({"query": S, "days": {"type": "INTEGER"}}), tool_mails),
    "search_all": ("커밋·메일 제목·Jira·문서·활동 기록을 한 번에 찾기 (PC 색인, 메일 본문은 돌려주지 않음). sources: commit, mail, jira, doc, activity",
                   _p({"query": S, "sources": {"type": "ARRAY", "items": S}}, ["query"]),
                   lambda query, sources=None: _mod("hub_search").search(query, 15, sources or None, for_llm=True)),
    "list_docs": ("문서 기록부의 최근 문서", _p(), tool_docs),
    "get_dev": ("새 개발 프로젝트 현황: 단계(요구사항→계획서→설계→코드→매뉴얼→발표), 등록된 Jira(큰틀·작업·부작업 키), "
                "승인 대기 중인 프로그램 계획서가 Jira 에 만들 작업·부작업(이름·기간·완료로 등록). 'Jira 에 뭐가 올라가?' 같은 질문에 쓴다",
                _p({"name": S}), tool_dev),
    "list_prep": ("준비함(Claude 가 미리 만든 회신 초안·문서·개발 산출물·근태 상신)의 승인 대기·준비 중 목록", _p(), tool_prep),
    "find_files": ("PC 파일·문서 기록부·그룹웨어 문서를 이름으로 찾기(내용 없음)", _p({"query": S}, ["query"]), tool_find_files),
    "get_status": ("자동화 상태 (일정 갱신, 캘린더, 폰 포털, Claude 작업, LLM 사용량)", _p(), tool_status),
    "refresh_schedule": ("Jira에서 일정을 다시 가져오기 (읽기만 함)", _p(), lambda: act_refresh()),
    "make_weekly_report": ("이번 주 주간보고 초안 만들기 (PC 파일, Jira 댓글은 승인 대기로)", _p(), lambda: act_weekly()),
    "send_phone_link": ("폰 승인 포털 링크를 내 폰으로 보내기", _p(), lambda: act_phone_link()),
    "groupware": ("그룹웨어(아마란스) 일을 메일 확장에 맡기기: 메일함·안 읽은 메일 요약, 메일 초안 쓰기, 메일함 이동, 메일 전체 기록, "
                  "확장 일정 등록·조회·수정·삭제. request 에 사용자 말을 그대로 넣는다. 메일 발송·상신·결재 승인은 안 됨",
                  _p({"request": S}, ["request"]), act_groupware),
    "list_gw_docs": ("메일 확장이 받아 둔 그룹웨어 결재 문서 목록 (홈 결재함, 결재수신함 시행문서). only_open=true 면 종결 아닌 것만",
                     _p({"only_open": {"type": "BOOLEAN"}}), tool_gw_docs),
    "process_meetings": ("회의 녹음 파일을 PC 안에서 받아 적어 회의록 만들기 (처음엔 전사 도구 설치). 요약·액션 아이템은 Claude 가 채움",
                         _p(), lambda: act_meetings()),
    "make_annual_review": ("올해 업무 성과 정리 초안 만들기 (월별 성과표, 끝낸 Jira, 프로젝트별 커밋, 근태). 요약 문단은 Claude 대기열이 채움",
                           _p(), lambda: act_annual_review()),
    "ask_claude": ("생각이 필요한 글쓰기·정리·분석을 Claude 대기열에 맡기기 (다음 예약 시간에 처리, 결과는 PC 파일)",
                   _p({"request": S}, ["request"]), act_ask_claude),
    "fill_attendance": ("근태신청서 기입 확인 카드 만들기. kind: annual(연차), half_am(오전 반차), half_pm(오후 반차), quarter_am(오전 반반차), quarter_pm(오후 반반차), trip(출장). 날짜는 YYYY-MM-DD. "
                        "approvers: 사용자가 결재자 이름을 말했을 때만, 1차·2차 순서로 쉼표로 (예: '이류환 책임, 이영우 상무')",
                        _p({"kind": {"type": "STRING", "enum": ["annual", "half_am", "half_pm", "quarter_am", "quarter_pm", "trip"]},
                            "start": S, "end": S, "reason": S, "place": S, "approvers": S}, ["kind", "start"]), card_attendance),
    "change_jira": ("Jira 작업 변경 확인 카드 만들기. type: dates(마감 바꾸기, end=YYYY-MM-DD), complete(완료), comment(댓글, text)",
                    _p({"key": S, "type": {"type": "STRING", "enum": ["dates", "complete", "comment"]}, "end": S, "start": S, "text": S},
                       ["key", "type"]), card_jira),
    "decide_approval": ("승인 대기 Jira 변경을 승인·거절하는 확인 카드 만들기", _p({"id": S, "approve": {"type": "BOOLEAN"}}, ["id", "approve"]), card_decide_change),
    "decide_mail_request": ("메일 요청으로 Jira 작업 만들기(approve=true) 또는 무시하는 확인 카드 만들기",
                            _p({"id": S, "approve": {"type": "BOOLEAN"}}, ["id", "approve"]), card_decide_mail),
    "add_visit": ("회의·방문·출장·미팅·개인 약속 일정 넣기. kind: meeting(회의: 시작 시각에 폰 '회의 녹음' 앱이 녹음할지 묻고 회의록까지, 장소 없어도 됨), "
                  "visit(업무 방문: 주소 후보 확인 카드, 출발 1시간 전·출발 시각에 차 이동 시간 알림), appt(개인 약속: 이동 알림만). "
                  "date YYYY-MM-DD, time HH:MM(24시간), place 회의 이름이나 장소 이름, address 도로명 주소(알면), minutes 길이(분, 회의 기본 60)",
                  _p({"date": S, "time": S, "place": S, "address": S, "kind": {"type": "STRING", "enum": ["meeting", "visit", "appt"]},
                      "minutes": {"type": "INTEGER"}}, ["date", "time", "place"]),
                  lambda date, time, place, address="", kind="visit", minutes=0: add_visit_tool(date, time, place, address, kind, minutes)),
    "list_visits": ("예정된 방문·약속 일정 목록 (code 포함)", _p(), tool_visits),
    "cancel_visit": ("방문·약속 일정 취소 확인 카드 만들기 (code 4자리)", _p({"code": S}, ["code"]), card_visit_cancel),
    "kakao_calendar_status": ("카카오톡 캘린더 연결 상태와 로그인 링크", _p(), lambda: act_kakao()),
    "set_project_report": ("프로젝트를 리포트에 넣거나 건너뛰는 확인 카드 만들기", _p({"project": S, "include": {"type": "BOOLEAN"}}, ["project", "include"]), card_project_report),
}


def run_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name not in TOOLS:
        return {"error": f"없는 도구 {name}"}
    try:
        return TOOLS[name][2](**(args or {}))
    except TypeError as exc:
        return {"error": f"인자가 맞지 않습니다: {exc}"}
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"[:300]}


# --- 규칙으로 먼저 알아듣기 ----------------------------------------------------------------

HELP = ("이런 말을 알아듣습니다.\n"
        "- 근태: \"다음 주 화요일 오후 반차, 사유 병원\", \"12/15~17 부산 출장\"\n"
        "- 찾기: \"검색 MCP\", \"자산 조사 메일 찾아줘\", \"회의록 납기 찾아줘\", \"파일 견적서 찾아줘\" (커밋·메일·Jira·문서·회의록·PC 파일·결재 문서를 한 번에, 걸린 줄까지)\n"
        "- 파일: \"그린코어 견적 파일 찾아줘\" (메일 첨부·PC 파일을 이름·내용으로) → \"1번 열어줘\" (PC에서 열기), \"1번 요약해줘\" (Claude AI 요약)\n"
        "- 회의록: \"회의록\" (최근 목록), \"지난 회의에서 납기 뭐라고 했어?\" (찾아서 걸린 줄을 보여 줌)\n"
        "- Claude 에게 맡기기: \"클로드에게: 이번 주 회의록 정리해서 보고서로\"\n"
        "- 조회: \"오늘 할 일\", \"지연된 작업\", \"마감 위험\", \"연차 몇 개 남았어\", \"이번 주 커밋\", \"승인 대기\"\n"
        "- 개발·Jira 계획: \"지라에 올라갈 EOL 작업이랑 부작업 뭐야\", \"개발 현황\", \"계획서 승인됐어?\"\n"
        "- 실행: \"일정 새로고침\", \"주간보고 만들어\", \"연말 성과 정리 만들어줘\", \"회의 녹음 정리해줘\", \"폰 링크 보내\"\n"
        "- 그룹웨어(메일 확장이 처리): \"안 읽은 메일 요약\", \"김OO에게 보낼 회신 초안 써줘\", \"확장 일정 목록 보여줘\", \"결재 문서 목록\"\n"
        "- 회의 녹음: \"내일 오후 2시 주간 회의\", \"회의: 12/15 14:00 설계 리뷰 (90분)\" → 시작 시각에 폰이 녹음할지 묻고, 녹음은 회의록으로\n"
        "- 방문·약속(출발 알림 + 카카오톡 캘린더): \"내일 오후 2시 그린코어 방문\", \"일정: 12/15 14:00 그린코어, 경기 화성시 동탄대로 123\", "
        "\"방문 일정\", \"주소 abcd: 정확한 주소\", \"일정 취소 abcd\", \"카카오 연결\"\n"
        "- 그 밖의 말은 Gemini가 허브 기능을 골라 처리합니다. Jira 반영과 근태신청서는 확인 단추를 눌러야 실행됩니다.")


def _period_of(text: str) -> str:
    if re.search(r"오늘|금일", text):
        return "day"
    if re.search(r"이번\s*달|이달|월간|한\s*달", text):
        return "month"
    return "week"


def _fmt_tasks(res: dict[str, Any], title: str) -> str:
    if not res["count"]:
        return f"{title}: 없습니다."
    lines = [f"{title} {res['count']}건" + (", 지연 " + str(sum(1 for r in res["items"] if r["overdue"])) + "건" if any(r["overdue"] for r in res["items"]) else "")]
    for r in res["items"][:8]:
        lines.append(f"- {r['key']} {r['summary']} ({_md(r['end'])} 마감{', 지연' if r['overdue'] else ''})")
    if res["count"] > 8:
        lines.append(f"- 그 밖에 {res['count'] - 8}건")
    return "\n".join(lines)


def _fmt_leave(s: dict[str, Any]) -> str:
    def days(v: Any) -> str:
        return f"{round(float(v), 2):g}일" if v is not None else "-"
    head = f"{s.get('year')}년 연차 {days(s.get('used_days'))} 사용"
    if s.get("scheduled_days"):
        head += f"(예정 {days(s.get('scheduled_days'))} 별도)"
    parts = [head]
    if s.get("hr_official"):
        o = s["hr_official"]
        added = o.get("added", o.get("after_basis"))
        line = f"인사팀 안내는 {_md(o.get('data_until') or o.get('basis') or '')}까지 자료로 총 {days(o.get('total'))} 중 남은 {days(o.get('remaining'))}"
        if added:
            line += f", 그 뒤 결재된 {days(added)}을 빼면 {days(o.get('estimated_remaining'))} 남음"
        parts.append(line)
    elif s.get("remaining_days") is not None:
        parts.append(f"남은 {days(s.get('remaining_days'))}")
    if s.get("trip_count"):
        parts.append(f"출장 {s['trip_count']}회")
    return ", ".join(parts) + ". 킴스 허브 홈의 근태 칸에서 날짜별로 볼 수 있습니다."


def _fmt_report(r: dict[str, Any]) -> str:
    t = r.get("total") or {}
    lines = [f"{r['period']}({_md(r['start'])}~{_md(r['end'])}) 커밋 {t.get('commits', 0)}건, 파일 {t.get('files', 0)}개, +{t.get('added', 0)} -{t.get('removed', 0)}줄"]
    for p in r["projects"]:
        lines.append(f"- {p['project']}: 커밋 {p['commits']}건" + (f", 많이 바뀐 곳 {', '.join(p['areas'])}" if p["areas"] else "") +
                     (f", 커밋 안 한 변경 {p['uncommitted']}개" if p["uncommitted"] else ""))
    lines.append("자세한 내용은 리포트 화면(/hub/report)에 있습니다.")
    return "\n".join(lines)


def _fmt_approvals(a: dict[str, Any]) -> str:
    if not a["jira_changes"] and not a["mail_requests"] and not a.get("prep"):
        return "승인할 항목이 없습니다."
    lines = [f"- 준비함 [{r.get('label')}] {r.get('title')}" for r in a.get("prep") or []]
    for c in a["jira_changes"]:
        lines.append(f"- Jira {c['key']} {c['type']}: {c.get('summary') or ''}")
    for m in a["mail_requests"]:
        lines.append(f"- 메일 요청: {m.get('subject')}")
    return "승인 대기\n" + "\n".join(lines)


FILL_ONLY_RE = re.compile(r"\s*,?\s*(채워만|채우기만|작성만|초안(?:으로|만)?|상신\s*(?:은|하지|말고|안)[^,]*?)\s*(?:해\s*)?(?:줘|주세요|둬|둬줘)?\s*$")


def submit_request_reply(intent: dict[str, Any], via: str = "hub") -> str:
    res = _mod("gw_submit").request(intent, via)
    if not res.get("ok"):
        return res.get("error") or "근태 상신 요청을 만들지 못했습니다"
    place = res.get("place") or {}
    hint = _mod("gw_submit").fill_hint(intent)
    return (f"근태 상신 승인 요청을 만들었습니다: {res['item']['title']}\n"
            + (f"출장지 주소: {place.get('label', '')}\n" if place else "")
            + (f"{hint}\n" if hint else "")
            + "폰 알림이나 킴스 허브 승인 대기에서 내용을 보고 승인하면 그룹웨어에 상신합니다. 채워만 두려면 \"…채워만 줘\"라고 하세요.")


ASK_CLAUDE_RE = re.compile(r"^(?:클로드|claude)\s*(?:에게|한테)?\s*[:：]\s*(.+)$", re.I | re.S)
GW_RE = re.compile(r"(메일함|안\s*읽은|받은\s*메일|보낸\s*메일|메일.{0,8}(요약|써|작성|초안|답장|정리|기록)|답장|"
                   r"일정.{0,6}(등록|추가|잡아|넣어|삭제|지워|바꿔|옮겨|변경)|(내|오늘|내일|이번\s*주)\s*일정|그룹웨어|아마란스)")


def _fmt_gw_docs(res: dict[str, Any]) -> str:
    if not res.get("lists"):
        return res.get("note") or "받은 결재 문서 목록이 없습니다."
    lines = []
    for lst in res["lists"]:
        lines.append(f"{lst['list']} {lst['count']}건 ({_md(str(lst.get('captured_at') or ''))} 받음)")
        for d in lst["docs"][:8]:
            lines.append(f"- {d['title']} ({d['status']}{', 내 문서' if d['mine'] else ''}{', 반려' if d['rejected'] else ''})")
    lines.append("결재 승인과 상신은 그룹웨어에서 직접 하세요.")
    return "\n".join(lines)


SEARCH_SOURCES = {"메일": "mail", "커밋": "commit", "문서": "doc", "회의록": "doc", "지라": "jira", "jira": "jira", "작업": "jira",
                  "활동": "activity", "파일": "file", "결재": "gw", "결재문서": "gw"}
SOURCE_WORDS = {"mail": "메일", "commit": "커밋", "doc": "문서·회의록", "jira": "Jira", "activity": "활동", "file": "PC 파일", "gw": "결재 문서"}
_PARTICLE_TAIL = ("에서는", "에서", "에게", "으로", "까지", "부터", "로", "은", "는", "이", "가", "을", "를", "의", "도", "와", "과", "랑")
_QUESTION_STOP = {"무슨", "어떤", "무엇", "뭐", "뭘", "지난주", "이번주", "저번주", "어제", "오늘", "그제", "아까", "우리", "내가", "제가", "그때", "관련", "뭐라고", "뭐였지", "뭐였어",
                  "언제", "누가", "어떻게", "얘기", "얘기했", "말했", "했어", "했지", "했었지", "했던", "나왔", "내용", "정했", "결정", "알려줘",
                  "찾아줘", "있었", "회의", "미팅", "메일", "문서", "회의록", "에서", "대해", "대한"}
CONTENT_Q_RE = re.compile(r"(회의|미팅|회의록|메일|문서|자료).*(뭐라고|뭐였|라고했|누가|얘기|말했|결정|정했|내용|나왔|했었|했던|했지)")


def _keywords(text: str, limit: int = 3) -> list[str]:
    out = []
    for token in re.findall(r"[가-힣A-Za-z0-9][가-힣A-Za-z0-9._-]+", text):
        word = token
        for tail in _PARTICLE_TAIL:
            if word.endswith(tail) and len(word) - len(tail) >= 2:
                word = word[: -len(tail)]
                break
        if (len(word) < 2 or word in _QUESTION_STOP or any(word.startswith(s) for s in ("뭐라", "했", "얘기", "말했"))
                or re.search(r"(었|았|했|냈|왔|겠)(지|어|나|니|요|는지|던가)?$", word)):
            continue
        if word not in out:
            out.append(word)
    return out[:limit]


def _result_lines(results: list[dict[str, Any]]) -> list[str]:
    lines = []
    for r in results:
        line = f"- [{r['label']}] {r['title']}" + (f" ({_md(r['date'])})" if r.get("date") else "")
        if r.get("url", "").startswith("/hub/"):
            line += f" {r['url']}"
        lines.append(line)
        snippet = str(r.get("snippet") or "").strip()
        if snippet and snippet != r["title"][: len(snippet)]:
            lines.append(f"  └ {snippet[:90]}")
    return lines


def meeting_list_reply(limit: int = 8) -> str:
    notes = _mod("meeting_notes").notes(limit)
    if not notes:
        return "아직 회의록이 없습니다. 폰 '회의 녹음' 앱으로 녹음하면 근무 시간 매시간 받아 적어 회의록을 만듭니다."
    lines = [f"최근 회의록 {len(notes)}건"]
    for n in notes:
        lines.append(f"- {n['name']}" + ("" if n["filled"] else " (Claude 정리 전)") + (f", 할 일 {n['actions']}개" if n["actions"] else ""))
    lines.append("내용으로 찾으려면 \"회의록 <낱말> 찾아줘\".")
    return "\n".join(lines)


def search_reply(query: str) -> str:
    words = [w for w in query.split() if w]
    sources = sorted({SEARCH_SOURCES[w.lower()] for w in words if w.lower() in SEARCH_SOURCES})
    terms = " ".join(w for w in words if w.lower() not in SEARCH_SOURCES and w not in ("에서", "중에", "관련"))
    if not terms:
        if "회의록" in words:
            return meeting_list_reply()
        return "무엇을 찾을지 낱말을 같이 써 주세요. 예: \"검색 MCP 메일\""
    res = _mod("hub_search").search(terms, 12, sources or None)
    if not res["results"]:
        return f"\"{terms}\"(으)로 찾은 것이 없습니다."
    head = f"\"{terms}\" 검색 {len(res['results'])}건" + (f" ({', '.join(SOURCE_WORDS.get(s, s) for s in sources)})" if sources else "")
    return "\n".join([head, *_result_lines(res["results"])])


def content_question_reply(text: str) -> dict[str, Any] | None:
    """'지난주 회의에서 납기 뭐라고 했어?' 같은 질문: Gemini 를 부르지 않고 PC 색인에서 찾아 걸린 줄을 보여 준다."""
    words = _keywords(text)
    if not words:
        return None
    sources = ["doc"] if re.search(r"회의|미팅", text) else (["mail"] if "메일" in text else None)
    res = _mod("hub_search").search(" ".join(words), 8, sources)
    if not res["results"] and len(words) > 1:
        res = _mod("hub_search").search(words[0], 8, sources)
    lines = [f"\"{' '.join(words)}\"(으)로 PC 기록에서 찾았습니다." if res["results"] else f"\"{' '.join(words)}\"(으)로 찾은 기록이 없습니다."]
    lines += _result_lines(res["results"])
    lines.append("자세한 답은 Claude 앱에서 같은 질문을 하면 회의록·메일을 직접 읽고 답합니다. "
                 "여기서 맡기려면 \"클로드에게: <질문>\"이라고 쓰면 다음 Claude 차례에 정리해 둡니다.")
    return {"text": "\n".join(lines)}


SUB_RE = re.compile(r"서브\s*작업|서브작업|하위\s*작업|sub\s*-?\s*task", re.I)
JIRA_PLAN_RE = re.compile(r"(지라|jira).{0,25}(올라갈|올라가|올릴|등록될|등록할|등록되|만들어질|만들\s*거|만들것|생길|생성될|미리\s*보|어떻게\s*(올라|등록|만들|생))|"
                          r"부작업.{0,12}(뭐|뭔|무엇|목록|알려|보여|구성|구조|어떻게)|(계획서|플랜).{0,12}(작업|부작업|지라|jira)", re.I)
DEV_RE = re.compile(r"(개발|프로젝트)\s*(현황|진행|상황|단계|어디까지|어때)|(계획서|설계서|설계\s*문서|요구사항\s*분석서).{0,10}(어디|언제|됐|상태|승인)")


def _norm(text: str) -> str:
    return SUB_RE.sub("부작업", text)


def dev_reply(text: str) -> str | None:
    """'지라에 올라갈 EOL 작업이랑 부작업이 뭐야' · '개발 현황' — 새 개발 프로젝트와 계획서 미리보기를 규칙으로 답한다."""
    data = tool_dev()["projects"]
    if not data:
        return None
    words = [w for w in re.findall(r"[A-Za-z0-9가-힣]{2,}", text) if w.lower() not in ("지라", "jira", "작업", "부작업", "뭐야", "뭐니", "알려줘", "보여줘", "올라갈", "등록될", "개발", "현황", "프로젝트")]
    pick = [d for d in data if any(w.lower() in str(d.get("name") or "").lower() for w in words)] or data
    lines = []
    for d in pick[:3]:
        lines.append(f"■ {d['name']} — 지금 단계: {d['now']}" + (f" · 큰틀 {d['epic']}" if d.get("epic") else ""))
        plan = d.get("plan_pending")
        if plan and plan.get("tasks"):
            lines.append(f"승인 대기 중인 {plan['title']}: 승인하면 Jira 에" + (f" 큰틀 {plan['epic']} 아래" if plan.get("epic") else "") +
                         f" 작업 {len(plan['tasks'])}개, 부작업 {sum(len(t['부작업']) for t in plan['tasks'])}개를 만듭니다.")
            for i, t in enumerate(plan["tasks"], 1):
                lines.append(f"{i}. {t['작업']} ({t['기간'].replace('2026-', '')})" + (" · 완료로 등록" if t["완료로 등록"] else ""))
                for sub in t["부작업"]:
                    lines.append(f"   - {sub['이름']} ({sub['기간'].replace('2026-', '')})")
        elif plan:
            lines.append(f"{plan['title']}: {plan['status']} (Claude 가 쓰는 중)")
        elif d.get("jira"):
            lines.append("등록된 Jira:")
            for j in d["jira"][:30]:
                lines.append(f"- {j.get('key')} [{j.get('kind')}] {j.get('summary')} ({str(j.get('start') or '')[5:]}~{str(j.get('end') or '')[5:]})")
        else:
            lines.append("아직 Jira 에 올릴 계획이 없습니다. 계획서가 만들어지면 준비함에 올라옵니다.")
        lines.append("단계: " + " → ".join(d["steps"]))
    return "\n".join(lines)


def rule_reply(text: str, via: str = "hub") -> dict[str, Any] | None:
    raw = text.strip()
    compact = re.sub(r"\s+", "", raw)
    if re.fullmatch(r"(도움말|help|\?|뭐할수있어\??|사용법)", compact, re.I):
        return {"text": HELP}
    filled = _mod("gw_submit").fill_reply(raw, via)
    if filled:
        return {"text": filled}
    att = _mod("mail_attach")
    picked = att.pick_reply(raw, via) or att.find_reply(raw, via)
    if picked:
        return {"text": picked}
    m = ASK_CLAUDE_RE.match(raw)
    if m:
        res = act_ask_claude(m.group(1).strip())
        return {"text": "Claude 에게 맡겼습니다. 다음 Claude 차례(평일 08:40·12:40·17:40)에 정리해 문서 기록부에 남기고, 끝나면 알려 드립니다."
                if res.get("queued") else "Claude 에게 맡기지 못했습니다."}
    normed = _norm(raw)
    if JIRA_PLAN_RE.search(normed) or DEV_RE.search(normed):
        answer = dev_reply(normed)
        if answer:
            return {"text": answer}
    if re.fullmatch(r"(회의록|회의록\s*(목록|리스트|보여\s*줘|보기))", raw):
        return {"text": meeting_list_reply()}
    m = re.match(r"^(?:검색|찾기)\s*[:：]?\s*(.+)$", raw) or re.match(r"^(.+?)\s*(?:찾아\s*줘|찾아\s*봐|검색해\s*줘|검색)\s*$", raw)
    if m:
        return {"text": search_reply(m.group(1))}
    if CONTENT_Q_RE.search(compact):
        found = content_question_reply(raw)
        if found:
            return found
    if canonical_visit(raw):
        return act_visit(raw)
    m = VISIT_ADDR_RE.match(raw)
    if m:
        return act_visit_address(m.group("code") or "", m.group("query").strip())
    m = VISIT_CANCEL_RE.match(raw)
    if m:
        res = visit_api("cancel", code=m.group("code"))
        return {"text": "방문 일정을 취소했습니다. 출발 알림도 꺼지고, 카카오톡 캘린더에 넣었던 일정이면 함께 지워집니다." if res.get("ok") else (res.get("error") or "그 번호의 일정을 찾지 못했습니다.")}
    if VISIT_LIST_RE.match(raw):
        return {"text": _fmt_visits(tool_visits())}
    if re.search(r"카카오", raw) and re.search(r"(연결|로그인|상태|캘린더|톡캘|연동)", raw):
        return act_kakao()
    hc = _mod("hub_command")
    intent = hc.parse_command(raw)
    if intent.get("action") in ("leave", "trip"):
        if FILL_ONLY_RE.search(raw):
            res = card_attendance(text=FILL_ONLY_RE.sub("", raw).strip())
            if res.get("card"):
                return {"text": "아래 내용으로 근태신청서를 채울까요? (상신은 직접)", "cards": [res["card"]]}
        else:
            return {"text": submit_request_reply(intent, via)}
    if intent.get("action") == "query_leave":
        return {"text": _fmt_leave(tool_leave())}
    if re.search(r"회의", raw) and re.search(r"(녹음|전사|회의록|받아\s*적)", raw):
        return {"text": _fmt_meetings(act_meetings())}
    if re.search(r"(연말|올해|1년|연간)", raw) and re.search(r"(성과|실적|평가)", raw):
        return {"text": _fmt_review(act_annual_review())}
    if re.search(r"마감\s*위험|위험한\s*(작업|일)", raw):
        res = _mod("deadline_risk").compute()
        if not res["items"]:
            return {"text": f"{_md(res['until'])}까지 마감인데 활동이 없는 작업은 없습니다."}
        return {"text": f"마감 위험 {len(res['items'])}건 ({_md(res['until'])}까지 마감, 최근 7일 관련 활동 없음)\n" +
                "\n".join(f"- {r['key']} {r['summary']} ({_md(r['end'])} 마감, {r['reason']})" for r in res["items"])}
    if re.search(r"(지연|밀린|늦은|기한\s*지난)", raw) and re.search(r"(작업|일|태스크|이슈)", raw):
        return {"text": _fmt_tasks(tool_tasks("overdue"), "지연된 작업")}
    if intent.get("action") == "query_today" or re.fullmatch(r"(오늘)?할일(보여줘|알려줘)?", compact):
        scope = "week" if intent.get("scope") == "week" else "today"
        return {"text": _fmt_tasks(tool_tasks(scope), "이번 주까지 할 일" if scope == "week" else "오늘까지 할 일")}
    if re.search(r"메일\s*요청", raw):
        return {"text": _fmt_approvals(tool_approvals())}
    if re.search(r"결재", raw) and re.search(r"(문서|목록|대기|함|뭐|있어|보여)", raw) and not re.search(r"(올려|상신|승인해)", raw):
        return {"text": _fmt_gw_docs(tool_gw_docs())}
    if GW_RE.search(raw):
        res = act_groupware(raw)
        return {"text": "그룹웨어 탭의 메일 확장에 맡겼습니다. 30초~1분 뒤 결과가 여기 표시됩니다.", "pending": [res["command_id"]]}
    if re.search(r"승인", raw) and re.search(r"(대기|목록|뭐|할\s*것|있어)", raw):
        return {"text": _fmt_approvals(tool_approvals())}
    if re.search(r"(일정|지라|jira)", raw, re.I) and re.search(r"(새로\s*고침|갱신|다시\s*가져|불러)", raw):
        res = act_refresh()
        return {"text": "Jira에서 일정을 다시 가져옵니다. 1분쯤 뒤 화면이 바뀝니다." if res["started"] else "이미 가져오는 중입니다."}
    if re.search(r"주간\s*보고", raw) and re.search(r"(만들|작성|써|생성)", raw):
        res = act_weekly()
        return {"text": f"{res.get('week') or '이번 주'} 주간보고 초안을 만들었습니다. /hub/weekly 에서 볼 수 있고, Jira 댓글은 승인 대기에 올라갑니다." if res["ok"] else "주간보고 초안을 만들지 못했습니다."}
    if re.search(r"폰", raw) and re.search(r"링크", raw):
        res = act_phone_link()
        return {"text": "폰으로 포털 링크를 보냈습니다." if res.get("ok") else f"링크를 보내지 못했습니다: {res.get('error', '')}"}
    if re.search(r"(커밋|리포트|활동|작업량)", raw) and not re.search(r"(만들|작성|써|빼|넣|건너|제외|포함)", raw):
        return {"text": _fmt_report(tool_report(_period_of(raw)))}
    return None


# --- 폰에서 질문 (계획서 C4) -----------------------------------------------------------
# 폰 포털에서 온 질문은 읽기만 하는 규칙으로 PC 안에서 답한다. Gemini 는 부르지 않고(비용 없음),
# 실행(근태 기입, Jira, 그룹웨어 메일, 회의록 등)은 PC 허브로 돌린다. 메일 본문은 답에 넣지 않는다.

PHONE_HELP = ("폰에서는 조회, 근태 상신 요청, Claude 에게 맡기기가 됩니다. 이렇게 물어보세요.\n"
              "- \"GreencoreMaster 이번 주 어때?\" (프로젝트 이름 + 오늘/이번 주/이번 달)\n"
              "- \"오늘 할 일\", \"지연된 작업\", \"마감 위험\"\n"
              "- \"지라에 올라갈 EOL 작업이랑 부작업 뭐야\", \"개발 현황\"\n"
              "- 그 밖의 질문은 Gemini 가 허브 조회 도구로 답합니다(메일 본문·첨부 내용은 보지 않음)\n"
              "- \"승인 대기 뭐 있어?\", \"결재 문서\", \"연차 얼마 남았어?\", \"검색 매뉴얼\", \"방문 일정?\"\n"
              "- \"클로드에게: 오늘 받은 메일 본문까지 정리해줘\" (다음 Claude 차례에 정리해 둠)\n"
              "- \"12월 18일 그린코어로 출장 직퇴, 사유 시료 전달\" (근태 상신 승인 요청 → 승인하면 상신)\n"
              "- \"EOL 사양서 파일 찾아줘\" → \"1번 보내줘\" (메일 첨부·PC 파일을 텔레그램으로, 20MB까지), \"1번 요약해줘\"\n"
              "근태 기입, Jira 반영, 메일, 회의록 같은 실행은 PC 킴스 허브에서 해 주세요.")
PHONE_BLOCK_RE = re.compile(r"(회의.{0,6}(녹음|전사|회의록)|성과\s*정리|새로\s*고침|갱신|링크|만들어|만들기|작성해|써\s*줘|등록|추가|삭제|지워|"
                            r"바꿔|옮겨|변경|신청|올려|상신|승인해|거절해|반영|보내|요약해)")


def _project_in(text: str) -> str:
    compact = re.sub(r"\s+", "", text).lower()
    try:
        names = [str(p.get("name") or "") for p in _mod("report_view").load_projects()]
    except Exception:
        names = []
    for name in sorted(names, key=len, reverse=True):
        if name and name.lower() in compact:
            return name
    return ""


def _fmt_project(r: dict[str, Any], name: str) -> str:
    rows = r.get("projects") or []
    if not rows:
        skipped = name in (r.get("skipped") or [])
        return f"{name}은(는) " + ("리포트에서 빠져 있어 집계하지 않습니다." if skipped else "이 기간 기록을 찾지 못했습니다.")
    p = rows[0]
    trend = p["commits"] - p["previous_commits"]
    lines = [f"{p['project']} {r['period']}({_md(r['start'])}~{_md(r['end'])})",
             f"- 커밋 {p['commits']}건 (지난 기간보다 {'+' if trend >= 0 else ''}{trend}), 마지막 커밋 {_md(str(p.get('last_commit') or '')[:10]) or '-'}"]
    if p["areas"]:
        lines.append("- 많이 바뀐 곳: " + ", ".join(p["areas"]))
    if p["recent"]:
        lines.append("- 최근 커밋: " + " / ".join(r_[:50] + ("…" if len(r_) > 50 else "") for r_ in p["recent"][:3]))
    lines.append(f"- 열린 Jira 작업 {p['jira_open']}건" + (f", 그중 지연 {p['jira_late']}건" if p["jira_late"] else ""))
    if p["uncommitted"]:
        lines.append(f"- 아직 커밋 안 한 변경 {p['uncommitted']}개")
    return "\n".join(lines)


def phone_reply(message: str) -> dict[str, Any]:
    text = str(message or "").strip()[:300]
    if not text:
        return {"text": PHONE_HELP, "via": "phone"}
    blocked = {"text": "이 일은 PC 킴스 허브 챗에서 해 주세요.\n\n" + PHONE_HELP, "via": "phone"}
    if ASK_CLAUDE_RE.match(text):
        return {"text": rule_reply(text)["text"], "via": "phone"}
    filled = _mod("gw_submit").fill_reply(text, "phone")
    if filled:
        return {"text": filled, "via": "phone"}
    try:
        att = _mod("mail_attach")
        picked = att.pick_reply(text, "phone") or att.find_reply(text, "phone")
    except Exception as exc:
        picked = f"파일을 찾다 오류가 났습니다: {type(exc).__name__}"
    if picked:
        return {"text": picked, "via": "phone"}
    try:
        intent = _mod("hub_command").parse_command(text)
    except Exception:
        intent = {}
    if intent.get("action") in ("leave", "trip"):
        return {"text": submit_request_reply(intent, "phone"), "via": "phone"}
    normed = _norm(text)
    if JIRA_PLAN_RE.search(normed) or DEV_RE.search(normed):
        answer = dev_reply(normed)
        if answer:
            return {"text": answer, "via": "phone"}
    if PHONE_BLOCK_RE.search(text) or GW_RE.search(text):
        return blocked
    if canonical_visit(text) or VISIT_ADDR_RE.match(text) or VISIT_CANCEL_RE.match(text):
        return {"text": "방문·약속 일정은 텔레그램에 \"내일 오후 2시 그린코어 방문\"이나 \"일정: 12/15 14:00 장소, 주소\"로 보내 주세요(물음표 없이). 주소 후보 버튼이 바로 나옵니다.", "via": "phone"}
    project = _project_in(text)
    if project and not re.search(r"(검색|찾아)", text):
        return {"text": _fmt_project(tool_report(_period_of(text), project), project), "via": "phone"}
    try:
        out = rule_reply(text)
    except Exception as exc:
        return {"text": f"답을 만들다 오류가 났습니다: {type(exc).__name__}", "via": "phone"}
    if out is not None and (out.get("cards") or out.get("pending")):
        return {"text": "확인 단추를 눌러야 하는 일이라 PC 킴스 허브 챗에서 해 주세요.\n\n" + PHONE_HELP, "via": "phone"}
    if out is None:
        # 규칙으로 못 알아들으면 Gemini 가 조회 도구만 골라 답한다 (메일 본문·첨부·회의 전사는 도구가 돌려주지 않음).
        g = gemini_reply(text, [], tool_names=PHONE_TOOLS, extra=PHONE_LLM_NOTE)
        if g.get("via") == "gemini" and g.get("text") and not g.get("cards"):
            _log({"role": "phone", "text": text, "answer": g["text"][:500], "tools": g.get("tools")})
            return {"text": g["text"], "via": "phone-gemini"}
        _log({"role": "phone", "text": text, "answer": "알아듣지 못함"})
        return {"text": "알아듣지 못했습니다.\n\n" + PHONE_HELP, "via": "phone"}
    return {"text": out["text"], "via": "phone"}


PHONE_TOOLS = ["get_tasks", "get_task", "get_leave", "get_activity_report", "list_approvals", "list_docs", "get_status",
               "list_visits", "list_gw_docs", "get_dev", "list_prep", "find_files"]
PHONE_LLM_NOTE = ("지금은 폰·텔레그램에서 온 질문이다. 조회 도구만 쓸 수 있다. Jira 반영·근태·메일·일정 등록처럼 실행이 필요한 일이면 "
                  "'그 일은 PC 킴스 허브 챗이나 승인 화면에서 해 주세요'라고 한 줄로 안내한다. 답은 15줄 이내, 목록은 '- '로.")


# --- Gemini --------------------------------------------------------------------------

def gemini_config() -> dict[str, Any] | None:
    """기본 일 모델(gemini-3.5-flash-lite). 추론 모델은 챗에서 쓰지 않는다 (llm_models 참고)."""
    try:
        return _mod("llm_models").gemini_config("basic")
    except Exception:
        return None


def _llm():
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    from workflow import llm_adapters  # type: ignore

    return llm_adapters


def _post_gemini(cfg: dict[str, Any], body: dict[str, Any], timeout: float = 45.0) -> dict[str, Any]:
    req = urllib.request.Request(GEMINI_URL.format(model=cfg["model"]), data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "x-goog-api-key": str(cfg["api_key"])})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def system_prompt(today: date) -> str:
    return ("너는 김성수의 킴스 허브 비서다. 한국어로 짧고 정확하게 답한다. 사실은 도구 결과로만 말하고 지어내지 않는다.\n"
            f"오늘은 {today.isoformat()}({WEEKDAYS[today.weekday()]}요일)이다. 날짜는 YYYY-MM-DD 로 계산해 도구에 넘긴다.\n"
            "Jira 반영, 근태신청서 기입, 메일 요청 처리, 프로젝트 설정 변경은 확인 카드 도구만 부른다. "
            "카드를 만들면 '아래 단추를 누르면 실행합니다'라고 안내하고, 실행했다고 말하지 않는다.\n"
            "근태신청서 상신, 메일 발송, 그룹웨어 결재는 하지 않는다. 사용자가 직접 한다.\n"
            "생각이 많이 필요한 글쓰기·정리는 ask_claude 로 Claude 대기열에 맡긴다.\n"
            "그룹웨어(메일함, 메일 초안, 확장 일정) 일은 groupware 도구로 메일 확장에 맡기고, 결과는 잠시 뒤 챗에 뜬다고 안내한다.\n"
            "할 수 없는 일이면 할 수 없다고 말하고 허브에서 할 수 있는 방법을 한 줄로 알려 준다.\n"
            "말이 짧거나 맞춤법이 틀려도 뜻을 짐작해 맞는 도구를 먼저 불러 본다(되묻기보다 조회가 먼저). 용어: 서브작업·하위 작업 = 부작업, 큰틀 = 에픽, "
            "준비함 = Claude 가 미리 만든 초안의 승인 대기, 계획서 = 새 개발의 프로그램 계획서(승인하면 Jira 등록). "
            "'Jira 에 뭐가 올라가', '작업·부작업 구성' 같은 질문은 get_dev 를 부른다.")


def gemini_reply(text: str, past: list[dict[str, Any]], today: date | None = None,
                 post: Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]] | None = None,
                 cfg: dict[str, Any] | None = None, tool_names: list[str] | None = None, extra: str = "") -> dict[str, Any]:
    cfg = cfg or gemini_config()
    if not cfg:
        return {"text": "규칙으로 알아듣지 못했고, Gemini 키가 없어 더 처리할 수 없습니다.\n\n" + HELP, "via": "rule"}
    llm = None
    try:
        llm = _llm()
        budget = llm.daily_token_budget()
        if budget > 0 and llm.tokens_used_on() >= budget:
            return {"text": "오늘 LLM 토큰 예산을 다 써서 Gemini를 부르지 않았습니다. 규칙으로 되는 말을 써 주세요.\n\n" + HELP, "via": "rule"}
    except Exception:
        llm = None
    post = post or _post_gemini
    today = today or date.today()
    contents = []
    for m in past[-10:]:
        role = "model" if m.get("role") == "assistant" else "user"
        if m.get("text") and m.get("role") in ("user", "assistant"):
            contents.append({"role": role, "parts": [{"text": str(m["text"])[:1500]}]})
    contents.append({"role": "user", "parts": [{"text": text[:2000]}]})
    decls = [{"name": n, "description": d, "parameters": p} for n, (d, p, _) in TOOLS.items() if tool_names is None or n in tool_names]
    cards: list[dict[str, Any]] = []
    pending_cmds: list[str] = []
    used_tools: list[str] = []
    prompt_tokens = completion_tokens = 0
    started = time.monotonic()
    answer = ""
    error = ""
    try:
        for _ in range(MAX_TOOL_ROUNDS + 1):
            body = {"systemInstruction": {"parts": [{"text": system_prompt(today) + ("\n" + extra if extra else "")}]}, "contents": contents,
                    "tools": [{"functionDeclarations": decls}], "generationConfig": {"temperature": 1.0, "maxOutputTokens": 1200}}
            data = post(cfg, body)
            usage = data.get("usageMetadata") or {}
            prompt_tokens += int(usage.get("promptTokenCount") or 0)
            completion_tokens += int(usage.get("candidatesTokenCount") or 0) + int(usage.get("thoughtsTokenCount") or 0)
            content = ((data.get("candidates") or [{}])[0].get("content") or {})
            parts = content.get("parts") or []
            calls = [p["functionCall"] for p in parts if "functionCall" in p]
            if not calls:
                answer = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
                break
            contents.append({"role": "model", "parts": parts})
            responses = []
            for call in calls:
                name, args = call.get("name", ""), call.get("args") or {}
                result = run_tool(name, args) if tool_names is None or name in tool_names else {"error": "폰에서는 쓸 수 없는 도구"}
                used_tools.append(name)
                if result.get("card"):
                    cards.append(result["card"])
                    result = {"status": result.get("status"), "card_title": result["card"]["title"]}
                elif result.get("cards"):
                    cards.extend(result["cards"])
                    result = {"status": "사용자가 카드에서 고르기를 기다림", "summary": result.get("summary", ""),
                              "card_titles": [c["title"] for c in result["cards"]]}
                if result.get("command_id"):
                    pending_cmds.append(result["command_id"])
                responses.append({"functionResponse": {"name": name, "response": result}})
            contents.append({"role": "user", "parts": responses})
        else:
            answer = "도구를 너무 여러 번 불러 멈췄습니다. 더 구체적으로 말해 주세요."
    except urllib.error.HTTPError as exc:
        error = f"Gemini 호출 실패 ({exc.code})"
    except Exception as exc:
        error = f"Gemini 호출 실패: {type(exc).__name__}"
    if llm is not None:
        try:
            llm.record_llm_call({"ts": datetime.now().isoformat(timespec="seconds"), "date": today.isoformat(),
                                 "provider": "GeminiREST", "model": cfg.get("model"), "caller": "hub_chat", "ok": not error,
                                 "prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens,
                                 "duration_ms": int((time.monotonic() - started) * 1000), "tools": used_tools,
                                 **({"error": error} if error else {})})
        except Exception:
            pass
    if error:
        return {"text": error + ". 규칙으로 되는 말은 계속 쓸 수 있습니다.\n\n" + HELP, "via": "rule", "cards": cards, "pending": pending_cmds}
    if not answer:
        answer = "아래 단추를 누르면 실행합니다." if cards else "답을 만들지 못했습니다."
    return {"text": answer, "cards": cards, "via": "gemini", "tools": used_tools, "pending": pending_cmds}


def respond(message: str, past: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    text = str(message or "").strip()[:2000]
    if not text:
        return {"text": "말을 입력하세요.\n\n" + HELP, "via": "rule", "cards": []}
    _log({"role": "user", "text": text})
    try:
        out = rule_reply(text)
    except Exception as exc:
        out = {"text": f"처리하다 오류가 났습니다: {exc}"[:300]}
    if out is not None:
        out.setdefault("cards", [])
        out.setdefault("pending", [])
        out["via"] = "rule"
    else:
        out = gemini_reply(text, past or [])
    _log({"role": "assistant", "text": out["text"], "via": out.get("via"), "cards": [c["title"] for c in out.get("cards") or []]})
    return out
