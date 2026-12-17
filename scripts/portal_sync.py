"""폰·워치 승인 포털(Cloudflare Worker)과 PC 승인 큐 동기화.

- PC → 포털: 승인 대기 변경(이슈 키·제목·날짜만)과 오늘 브리핑 숫자를 보낸다.
- 포털 → PC: 폰/워치/텔레그램에서 내린 승인·거절을 받아 hub_routes.decide_change 로 Jira 에 반영하고 결과를 돌려준다.
- 새 변경은 ntfy 로 알린다. 알림의 승인/거절 버튼은 12시간짜리 서명 링크라 워치에서 바로 누를 수 있다.

.env: PORTAL_URL, PORTAL_PC_SECRET, PORTAL_SIGNING_SECRET (scripts/setup_portal.py 가 채운다), PORTAL_SYNC_SECONDS(기본 120).
설정이 없으면 모든 함수가 조용히 아무 일도 하지 않는다.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import ssl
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
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

STATUS_JSON = REPO_ROOT / "reports" / "schedule" / "portal_status.json"
ACT_HOURS = 12
LINK_HOURS = 12
RECENT_DAYS = 7
APP_RESEND_SECONDS = 1800  # 킴스 허브 앱 자료: 바뀌었을 때, 아니면 30분마다
_wake = threading.Event()
_sync_lock = threading.Lock()
_thread: threading.Thread | None = None


def _hub():
    """jira_proxy 는 scripts.hub_routes 로 불러온다. 같은 모듈(같은 큐 잠금)을 써야 하므로 이미 있으면 그것을 쓴다."""
    module = sys.modules.get("scripts.hub_routes")
    if module is not None:
        return module
    import hub_routes

    return hub_routes


def _load_env() -> None:
    from notify import _load_env as load

    load()


def portal_config() -> dict[str, Any]:
    _load_env()
    url = os.environ.get("PORTAL_URL", "").strip().rstrip("/")
    pc_secret = os.environ.get("PORTAL_PC_SECRET", "").strip()
    signing_secret = os.environ.get("PORTAL_SIGNING_SECRET", "").strip()
    try:
        interval = max(30, int(os.environ.get("PORTAL_SYNC_SECONDS", "120")))
    except ValueError:
        interval = 120
    return {
        "url": url,
        "pc_secret": pc_secret,
        "signing_secret": signing_secret,
        "interval": interval,
        "enabled": bool(url.startswith("https://") and pc_secret and signing_secret),
    }


def sign(secret: str, purpose: str, parts: list[str], exp: int) -> str:
    message = "|".join([purpose, *parts, str(exp)])
    return hmac.new(secret.encode(), message.encode(), hashlib.sha256).hexdigest()


def act_url(cfg: dict[str, Any], change_id: str, decision: str, hours: int = ACT_HOURS) -> str:
    exp = int(time.time()) + hours * 3600
    return f"{cfg['url']}/act/{change_id}/{decision}?exp={exp}&sig={sign(cfg['signing_secret'], 'act', [change_id, decision], exp)}"


def login_link(cfg: dict[str, Any], hours: int = LINK_HOURS) -> str:
    exp = int(time.time()) + hours * 3600
    return f"{cfg['url']}/login?exp={exp}&sig={sign(cfg['signing_secret'], 'login', [], exp)}"


def _post(cfg: dict[str, Any], path: str, payload: dict[str, Any], timeout: int = 20) -> dict[str, Any]:
    request = urllib.request.Request(
        cfg["url"] + path,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Authorization": f"Bearer {cfg['pc_secret']}", "Content-Type": "application/json", "User-Agent": "AutoReport-portal-sync"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout, context=ssl.create_default_context()) as response:
        return json.loads(response.read().decode("utf-8") or "{}")


def read_status() -> dict[str, Any]:
    try:
        return json.loads(STATUS_JSON.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _write_status(data: dict[str, Any]) -> None:
    STATUS_JSON.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATUS_JSON.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, STATUS_JSON)


def changes_payload(changes: list[dict[str, Any]], today: date | None = None) -> list[dict[str, Any]]:
    cutoff = ((today or date.today()) - timedelta(days=RECENT_DAYS)).isoformat()
    out = []
    for change in changes:
        status = change.get("status")
        recent = str(change.get("decided_at") or change.get("updated_at") or "")[:10] >= cutoff
        if change.get("type") not in ("dates", "complete"):
            continue
        if status == "pending" or (status in ("approved", "rejected", "failed") and recent):
            out.append({
                "id": change.get("id"), "key": change.get("key"), "type": change.get("type"),
                "summary": str(change.get("summary") or "")[:200], "start": change.get("start") or "",
                "end": change.get("end") or "", "current_end": change.get("current_end") or "", "status": status,
            })
    return out


SUGGESTION_LABELS = {"create_task": "신규 작업", "add_subtask": "부작업", "comment": "댓글", "complete": "완료 처리", "transition": "진행 중으로"}


def suggestion_pid(nsid: str) -> str:
    return "s" + hashlib.sha1(nsid.encode("utf-8")).hexdigest()[:11]


def suggestion_dates(record: dict[str, Any]) -> tuple[str, str]:
    if record.get("type") == "create_task":
        return str(record.get("start") or ""), str(record.get("end") or "")
    if record.get("type") == "add_subtask":
        return str(record.get("parent_start") or ""), str(record.get("parent_end") or "")
    return "", ""


def suggestion_revision(record: dict[str, Any]) -> str:
    if record.get("type") == "create_task" and record.get("proposal_revision"):
        return str(record["proposal_revision"])[:80]
    start, end = suggestion_dates(record)
    raw = "|".join(str(x) for x in (record.get("type"), record.get("task_key"), record.get("suggested_text"),
                                     record.get("suggested_description"), start, end))
    return "fp-" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:24]


def suggestion_approvable(record: dict[str, Any]) -> bool:
    stype = record.get("type")
    if stype == "create_task":
        start, end = suggestion_dates(record)
        return bool(record.get("auto_apply_eligible")) and bool(start and end and record.get("project_key") and record.get("suggested_text"))
    if stype == "add_subtask":
        return bool(str(record.get("suggested_text") or "").strip())
    return bool(str(record.get("suggested_text") or "").strip() or str(record.get("suggested_description") or "").strip())


def suggestions_payload(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for entry in entries:
        record = entry.get("record") or {}
        start, end = suggestion_dates(record)
        title = str(record.get("title") or record.get("suggested_text") or "").strip()
        out.append({
            "id": suggestion_pid(entry["nsid"]), "kind": "suggestion", "type": "suggestion",
            "key": str(record.get("task_key") or record.get("project_key") or "NEW")[:40],
            "summary": title[:160], "start": start, "end": end,
            "label": SUGGESTION_LABELS.get(str(record.get("type")), str(record.get("type") or "제안")),
            "project": str(entry.get("project") or "")[:60], "revision": suggestion_revision(record),
            "approvable": suggestion_approvable(record), "status": "pending",
        })
    return out


def suggestion_approve_body(record: dict[str, Any], date_value: str, revision: str) -> dict[str, Any]:
    start, end = suggestion_dates(record)
    text = str(record.get("suggested_text") or "")
    return {
        "task_key": str(record.get("task_key") or ""), "type": str(record.get("type") or ""),
        "text": text, "comment": text, "summary": text,
        "description": str(record.get("suggested_description") or ""),
        "start": start, "end": end, "date": date_value,
        "project_key": str(record.get("project_key") or ""), "epic_key": str(record.get("epic_key") or ""),
        "issue_type": "Task", "issuetype": "Task", "dedupe_marker": str(record.get("dedupe_marker") or ""),
        "proposal_revision": revision if record.get("type") == "create_task" else str(record.get("proposal_revision") or ""),
        "report_required": str(record.get("report_required") or "yes"),
    }


def apply_suggestion_decision(decision: dict[str, Any], entries: list[dict[str, Any]],
                              local_post: Callable[[str, dict[str, Any]], tuple[int, dict[str, Any]]]) -> dict[str, Any]:
    change_id = str(decision.get("id") or "")
    approve = decision.get("status") == "approved"
    entry = next((e for e in entries if suggestion_pid(e["nsid"]) == change_id), None)
    if entry is None:
        return {"id": change_id, "ok": False, "status": "missing", "error": "PC에서 이미 처리됐거나 사라진 제안"}
    record = entry.get("record") or {}
    if approve and suggestion_revision(record) != str(decision.get("revision") or ""):
        return {"id": change_id, "ok": False, "status": "changed", "error": "제안 내용이 바뀌었습니다. 다시 확인하세요"}
    if approve and not suggestion_approvable(record):
        return {"id": change_id, "ok": False, "status": "blocked", "error": "PC에서 보완이 필요한 제안"}
    action = "approve" if approve else "reject"
    body = suggestion_approve_body(record, str(entry.get("date") or ""), str(decision.get("revision") or "")) if approve \
        else {"date": str(entry.get("date") or "")}
    status_code, response = local_post(f"/api/suggestions/{entry['nsid']}/{action}", body)
    ok = status_code == 200 and bool(response.get("ok")) and response.get("status_persisted") is not False
    return {"id": change_id, "ok": ok, "status": "approved" if approve and ok else ("rejected" if ok else "failed"),
            "error": "" if ok else str(response.get("error") or f"HTTP {status_code}")[:200]}


def build_brief(snapshot: dict[str, Any], refresh: dict[str, Any], pending_count: int, usage: dict[str, Any],
                today: date | None = None) -> dict[str, Any]:
    day = (today or date.today()).isoformat()
    week = ((today or date.today()) + timedelta(days=7)).isoformat()
    stats = snapshot.get("stats") or {}
    tasks = [it for it in snapshot.get("items") or [] if it.get("type") == "task" and it.get("status") != "done"]
    buckets: list[dict[str, Any]] = []
    for bucket, rule in (("overdue", lambda e: e and e < day), ("today", lambda e: e == day), ("week", lambda e: e and day < e <= week)):
        for it in sorted((t for t in tasks if rule(t.get("end") or "")), key=lambda t: t.get("end") or ""):
            buckets.append({"key": it.get("key"), "summary": str(it.get("summary") or "")[:160], "end": it.get("end") or "", "bucket": bucket})
    budget = usage.get("budget") or 0
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "kpis": {
            "overdue": stats.get("overdue", 0),
            "due_today": stats.get("due_today", 0),
            "in_progress": stats.get("open_tasks", 0),
            "pending": pending_count,
            "llm_pct": round((usage.get("today_tokens") or 0) * 100 / budget) if budget else 0,
        },
        "today": buckets[:20],
        "refresh": {"ok": refresh.get("ok", True) is not False, "error": refresh.get("error", ""), "finished_at": refresh.get("finished_at", "")},
        "off_days": off_days(today or date.today()),
    }


def off_days(today: date, days: int = 45) -> list[str]:
    """PC 가 꺼져 있어도 되는 날(주말·공휴일·내 근태). 폰 포털이 생존 신호 알림을 건너뛰는 데만 쓴다."""
    out: set[str] = set()
    try:
        hol = _sib("kr_holidays")
        out |= {(today + timedelta(days=n)).isoformat() for n in range(days) if not hol.is_business_day(today + timedelta(days=n))}
    except Exception:
        pass
    try:
        for rec in (_sib("leave_ledger").load().get("records") or {}).values():
            if rec.get("status") not in ("approved", "pending") or not rec.get("date"):
                continue
            start, end = date.fromisoformat(rec["date"]), date.fromisoformat(rec.get("end") or rec["date"])
            out |= {(start + timedelta(days=n)).isoformat() for n in range((end - start).days + 1)}
    except Exception:
        pass
    limit = (today + timedelta(days=days)).isoformat()
    return sorted(d for d in out if today.isoformat() <= d <= limit)[:90]


def _sib(name: str):
    import importlib

    for full in (f"scripts.{name}", name):
        if full in sys.modules:
            return sys.modules[full]
    try:
        return importlib.import_module(f"scripts.{name}")
    except ImportError:
        return importlib.import_module(name)


def notify_new_changes(cfg: dict[str, Any], changes: list[dict[str, Any]], telegram: bool) -> None:
    from notify import http_action, send_notification, view_action

    for change in changes:
        if change.get("type") == "suggestion":
            title = f"Jira 작업 제안: {change.get('label')} {change.get('key')}"
            detail = f"{change.get('start')}~{change.get('end')}" if change.get("start") else ""
        else:
            title = f"Jira 변경 승인 요청: {change.get('key')}"
            detail = "완료 처리" if change.get("type") == "complete" else f"마감 {change.get('current_end') or '?'} → {change.get('end')}"
        actions = []
        if change.get("approvable", True):
            actions.append(http_action("승인", act_url(cfg, change["id"], "approve")))
        actions.append(http_action("거절", act_url(cfg, change["id"], "reject")))
        actions.append(view_action("포털", login_link(cfg)))
        send_notification(
            title=title,
            message=f"{change.get('summary', '')}\n{detail}".strip() + ("\n(텔레그램에도 보냈습니다)" if telegram else ""),
            priority=4,
            tags=["memo"],
            actions=actions,
            icon=f"{cfg['url']}/icon-192.png",
        )


def _provider_context(provider_getter: Callable[[], Any], last_error: Callable[[], str]):
    return _hub().HubContext(
        json_response=lambda *a, **k: None,
        csrf_script=lambda: "",
        provider_getter=provider_getter,
        suggestions_loader=lambda _p: (None, {}),
        last_error=last_error,
    )


QUESTION_LOG = Path(__file__).resolve().parents[1] / "reports" / "portal" / "questions.jsonl"
PLACES_JSON = Path(__file__).resolve().parents[1] / "reports" / "portal" / "places.json"
PLACE_LOG = Path(__file__).resolve().parents[1] / "reports" / "portal" / "places.jsonl"
DEFAULT_PLACES = {"회사": "work"}


def load_places() -> dict[str, str]:
    """OwnTracks 지역 이름 → work 또는 프로젝트 이름. 처음에는 {"회사": "work"} 로 만든다."""
    try:
        data = json.loads(PLACES_JSON.read_text(encoding="utf-8"))
        return {str(k)[:40]: str(v)[:40] for k, v in data.items()} if isinstance(data, dict) else dict(DEFAULT_PLACES)
    except (OSError, ValueError):
        try:
            PLACES_JSON.parent.mkdir(parents=True, exist_ok=True)
            PLACES_JSON.write_text(json.dumps(DEFAULT_PLACES, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass
        return dict(DEFAULT_PLACES)


def brief_extras(report: dict[str, Any], snapshot: dict[str, Any], usage_days: list[dict[str, Any]],
                 changes: list[dict[str, Any]], requests: list[dict[str, Any]], today: date | None = None) -> dict[str, Any]:
    """위치 브리핑(D1~D3)과 지표 화면(E1 대체)에 쓰는 요약. 제목·숫자만 담는다 (메일 본문 없음)."""
    today = today or date.today()
    yday = (today - timedelta(days=1)).isoformat()
    projects = report.get("projects") or []
    per_day: dict[str, int] = {}
    for p in projects:
        for h in p.get("history") or []:
            per_day[h["date"]] = per_day.get(h["date"], 0) + int(h.get("count") or 0)
    y_parts = [(p["name"], next((h["count"] for h in p.get("history") or [] if h["date"] == yday), 0)) for p in projects]
    y_total = sum(n for _, n in y_parts)
    recap = f"어제 커밋 {y_total}건" + (" (" + ", ".join(f"{n_} {c}" for n_, c in y_parts if c) + ")" if y_total else "")
    tasks = [it for it in snapshot.get("items") or [] if it.get("type") == "task" and it.get("status") != "done" and it.get("end")]
    upcoming = sorted((t for t in tasks if t["end"] > today.isoformat()), key=lambda t: t["end"])[:3]
    decided: dict[str, int] = {}
    for c in changes:
        if c.get("status") in ("approved", "rejected") and c.get("decided_at"):
            decided[str(c["decided_at"])[:10]] = decided.get(str(c["decided_at"])[:10], 0) + 1
    for m in requests:
        if m.get("status") in ("approved", "dismissed") and m.get("updated_at"):
            decided[str(m["updated_at"])[:10]] = decided.get(str(m["updated_at"])[:10], 0) + 1
    tokens = {d["date"]: int(d.get("tokens") or 0) for d in usage_days}
    days = [(today - timedelta(days=i)).isoformat() for i in range(29, -1, -1)]
    return {
        "recap": recap,
        "next3": [{"key": t.get("key"), "summary": str(t.get("summary") or "")[:120], "end": t["end"]} for t in upcoming],
        "dirty": [{"project": p["name"], "count": int(p.get("dirty") or 0)} for p in projects if p.get("dirty")],
        "places": load_places(),
        "projects": [{"name": p["name"], "open": p.get("jira_open", 0), "late": p.get("jira_late", 0), "last_commit": str(p.get("last_commit") or "")[:10],
                      "items": [{"key": j["key"], "summary": j["summary"], "end": j["end"]} for j in (p.get("jira") or [])[:3]],
                      "recent": [str(r.get("subject") or "")[:80] for r in (p.get("current") or {}).get("recent", [])[:2]]} for p in projects],
        "metrics": {"days": [{"date": d, "tokens": tokens.get(d, 0), "commits": per_day.get(d, 0), "decided": decided.get(d, 0)} for d in days]},
    }


def take_phone_items(cfg: dict[str, Any], response: dict[str, Any], post: Callable[..., dict[str, Any]]) -> dict[str, int]:
    """폰에서 온 것: 장소 진입·이탈(D4 기록), 텔레그램 할 일(W5 → 승인 대기)·메모(D2 → 활동 기록)·음성(받아 적어 나눔), PC 갱신 요청(D1)."""
    hub = _hub()
    taken: list[str] = []
    counts = {"places": 0, "todos": 0, "memos": 0, "voices": 0, "refresh": 0}
    for e in response.get("places") or []:
        label = "도착" if e.get("event") == "enter" else "떠남"
        try:
            when = datetime.fromisoformat(str(e.get("at") or "").replace("Z", "+00:00")).astimezone().strftime("%Y-%m-%d %H:%M")
        except ValueError:
            when = str(e.get("at") or "")[:16]
        try:
            hub.record_activity({"type": "place", "title": f"{e.get('place')} {label}", "summary": f"{when} 위치 기록",
                                 "metadata": {"place": e.get("place"), "event": e.get("event"), "at": when, "kind": e.get("kind"), "project": e.get("project")},
                                 "dedup": f"place|{e.get('id')}"})
            PLACE_LOG.parent.mkdir(parents=True, exist_ok=True)
            with PLACE_LOG.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({**{k: e.get(k) for k in ("id", "place", "event", "kind", "project")}, "at": when}, ensure_ascii=False) + "\n")
            counts["places"] += 1
            taken.append(str(e.get("id")))
        except Exception:
            pass
    for item in response.get("inbox") or []:
        text = str(item.get("text") or "").strip()
        try:
            if item.get("kind") == "voice" and item.get("file_id"):
                _sib("voice_memo").start(cfg, dict(item), post)
                counts["voices"] += 1
            elif item.get("kind") == "todo" and text:
                _sib("mail_requests").add({"subject": text, "sender": "텔레그램", "source": "telegram", "mail_key": f"tg|{item.get('id')}",
                                           "received": str(item.get("at") or "")[:10], "reasons": ["텔레그램"]})
                counts["todos"] += 1
            elif text:
                hub.record_activity({"type": "memo", "title": text[:200], "summary": "텔레그램 메모", "dedup": f"memo|{item.get('id')}"})
                counts["memos"] += 1
            taken.append(str(item.get("id")))
        except Exception:
            pass
    if (response.get("requests") or {}).get("refresh"):
        try:
            hub.start_refresh()
            counts["refresh"] = 1
        except Exception:
            pass
    if taken:
        post(cfg, "/api/pc/taken", {"ids": taken})
    return counts


def answer_questions(cfg: dict[str, Any], questions: list[dict[str, Any]], post: Callable[..., dict[str, Any]],
                     reply: Callable[[str], dict[str, Any]] | None = None) -> int:
    """폰 포털에 올라온 질문에 PC 규칙(읽기 전용, API 없음)으로 답해 돌려준다 (계획서 C4)."""
    if not questions:
        return 0
    if reply is None:
        reply = _sib("hub_chat").phone_reply
    answers = []
    for q in questions[:10]:
        qid, text = str(q.get("id") or ""), str(q.get("q") or "")
        if not qid:
            continue
        try:
            answer = str(reply(text).get("text") or "")
        except Exception as exc:
            answer = f"PC 에서 답을 만들지 못했습니다: {type(exc).__name__}"
        answers.append({"id": qid, "text": answer[:3000]})
    if not answers:
        return 0
    post(cfg, "/api/pc/answers", {"answers": answers})
    try:
        QUESTION_LOG.parent.mkdir(parents=True, exist_ok=True)
        with QUESTION_LOG.open("a", encoding="utf-8") as fh:
            for q, a in zip(questions, answers):
                fh.write(json.dumps({"at": datetime.now().isoformat(timespec="seconds"), "id": a["id"], "q": str(q.get("q") or "")[:300],
                                     "a": a["text"][:500]}, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return len(answers)


def sync_once(provider_getter: Callable[[], Any] | None = None, last_error: Callable[[], str] | None = None,
              *, cfg: dict[str, Any] | None = None, post: Callable[..., dict[str, Any]] | None = None,
              suggestions: Callable[[], list[dict[str, Any]]] | None = None,
              local_post: Callable[[str, dict[str, Any]], tuple[int, dict[str, Any]]] | None = None) -> dict[str, Any]:
    hub_routes = _hub()
    cfg = cfg or portal_config()
    if not cfg["enabled"]:
        return {"ok": False, "skipped": "not_configured"}
    post = post or _post
    with _sync_lock:
        started = datetime.now().isoformat(timespec="seconds")
        status = read_status()
        try:
            changes = hub_routes.load_changes()
            payload_changes = changes_payload(changes)
            brief = build_brief(
                hub_routes.read_json(hub_routes.TASKS_JSON, {}),
                hub_routes.read_json(hub_routes.REFRESH_STATUS_JSON, {}),
                sum(1 for c in payload_changes if c.get("status") == "pending"),
                hub_routes.usage_summary(),
            )
            entries: list[dict[str, Any]] = []
            if suggestions is not None:
                try:
                    entries = list(suggestions())
                except Exception:
                    entries = []
            sugg_payload = suggestions_payload(entries)
            brief["kpis"]["pending"] += len(sugg_payload)
            try:
                brief.update(brief_extras(_sib("report_view").cached("week"), hub_routes.read_json(hub_routes.TASKS_JSON, {}),
                                          hub_routes.usage_summary(30)["days"], changes, _sib("mail_requests").load()))
            except Exception:
                pass
            app_payload, app_hash = None, status.get("app_hash", "")
            try:
                app_mod = _sib("app_data")
                app = app_mod.cloud_payload()
                fresh_hash = app_mod.payload_hash(app)
                if fresh_hash != app_hash or time.time() - float(status.get("app_sent_ts") or 0) > APP_RESEND_SECONDS:
                    app_payload, app_hash = app, fresh_hash
            except Exception:
                app_payload = None
            response = post(cfg, "/api/pc/sync", {"changes": payload_changes + sugg_payload, "brief": brief,
                                                  "suggestions_included": suggestions is not None,
                                                  **({"app": app_payload} if app_payload else {})})
            inserted = set(response.get("inserted") or [])
            telegram = bool(response.get("telegram"))
            if inserted:
                fresh = [c for c in changes if c.get("id") in inserted]
                fresh += [{"id": p["id"], "key": p["key"], "type": "suggestion", "summary": p["summary"], "label": p["label"],
                           "approvable": p["approvable"], "start": p["start"], "end": p["end"]}
                          for p in sugg_payload if p["id"] in inserted]
                notify_new_changes(cfg, fresh, telegram)
            results = []
            decisions = response.get("decisions") or []
            if decisions:
                ctx = _provider_context(provider_getter or (lambda: None), last_error or (lambda: ""))
                for decision in decisions:
                    if decision.get("kind") == "suggestion":
                        if local_post is None or suggestions is None:
                            results.append({"id": decision.get("id"), "ok": False, "status": "error",
                                            "error": "제안 반영은 킴스 허브 프록시 안에서만 가능"})
                        else:
                            try:
                                results.append(apply_suggestion_decision(decision, entries, local_post))
                            except Exception as exc:
                                results.append({"id": decision.get("id"), "ok": False, "status": "error", "error": str(exc)[:200]})
                        continue
                    change_id = str(decision.get("id") or "")
                    approve = decision.get("status") == "approved"
                    via = f"phone:{decision.get('decided_via') or ''}"
                    try:
                        if approve and provider_getter is None:
                            raise RuntimeError("Jira 연결 없음 (jira_proxy 안에서만 반영)")
                        target = hub_routes.decide_change(change_id, approve, ctx, via=via)
                        final = target.get("status")
                        results.append({"id": change_id, "ok": final != "failed", "status": final, "error": target.get("error", "")})
                    except KeyError:
                        results.append({"id": change_id, "ok": False, "status": "missing", "error": "PC 승인 큐에 없음"})
                    except Exception as exc:
                        results.append({"id": change_id, "ok": False, "status": "error", "error": str(exc)[:200]})
                post(cfg, "/api/pc/ack", {"results": results})
            try:
                _sib("prep_work").flush_notifications()
            except Exception:
                pass
            for act in (response.get("mail_actions") or [])[:10]:
                try:
                    res = _sib("mail_actions").apply(act, via=str(act.get("via") or "phone")[:10])
                    if act.get("action") != "skip":
                        _sib("prep_work").notify("메일 · " + ("처리함" if res.get("ok") else "처리 못 함"), str(res.get("message") or res.get("error") or "")[:400])
                except Exception as exc:
                    _sib("prep_work").notify("메일 · 처리 못 함", str(exc)[:200])
            try:
                _sib("mail_actions").offer_new()
            except Exception:
                pass
            try:
                _sib("portal_docs").sync(cfg, post)
            except Exception:
                pass
            phone_provider = None
            if response.get("prep_decisions") and provider_getter is not None:
                try:
                    phone_provider = provider_getter()
                except Exception:
                    phone_provider = None
            for pd in (response.get("prep_decisions") or [])[:20]:
                try:
                    _sib("prep_work").decide(str(pd.get("id") or ""), str(pd.get("action") or ""), via="phone", comment=str(pd.get("comment") or "")[:300],
                                             provider=phone_provider)
                except Exception:
                    pass
            for dr in (response.get("dev_requests") or [])[:20]:
                try:
                    if dr.get("type") == "file":
                        _sib("file_view").handle_phone(dr, cfg, post)
                    elif dr.get("type") == "meeting":
                        mn, info = _sib("meeting_notes"), dr.get("info") if isinstance(dr.get("info"), dict) else {}
                        res = (mn.add_pending(info, str(dr.get("day") or "")) if dr.get("act") == "pre"
                               else mn.set_info(str(dr.get("id") or ""), info) if dr.get("act") == "info"
                               else mn.set_title(str(dr.get("id") or ""), str(dr.get("title") or "")))
                        if not res.get("ok"):
                            _sib("prep_work").notify("회의 제목을 바꾸지 못했습니다", str(res.get("error") or ""))
                    elif dr.get("type") == "change":
                        _sib("dev_flow").request_change(str(dr.get("id") or ""), str(dr.get("text") or ""), via="phone")
                    elif dr.get("type") == "stage":
                        _sib("dev_flow").restart_stage(str(dr.get("id") or ""), str(dr.get("stage") or ""), via="phone")
                    else:
                        _sib("dev_flow").create(str(dr.get("name") or ""), str(dr.get("requirements") or ""), repo=str(dr.get("repo") or ""),
                                                start=str(dr.get("start") or ""), via="phone")
                except Exception as exc:
                    _sib("prep_work").notify("새 개발 요청 처리 못 함", f"{dr.get('name') or dr.get('id') or ''}: {str(exc)[:200]}")
            try:
                _sib("file_view").poll()
            except Exception:
                pass
            answered = answer_questions(cfg, response.get("questions") or [], post)
            phone = take_phone_items(cfg, response, post)
            summary = {
                "ok": True, "last_sync_at": started, "error": "", "telegram": telegram, "answered": answered, "phone": phone,
                "pending_sent": sum(1 for c in payload_changes if c["status"] == "pending"),
                "applied": len(results), "last_decision_at": started if results else status.get("last_decision_at", ""),
                "app_hash": app_hash if (app_payload is None or response.get("app_saved")) else status.get("app_hash", ""),
                "app_sent_ts": time.time() if (app_payload is not None and response.get("app_saved")) else status.get("app_sent_ts", 0),
            }
        except urllib.error.HTTPError as exc:
            summary = {**status, "ok": False, "last_try_at": started, "error": f"포털 응답 오류 HTTP {exc.code}"}
        except Exception as exc:
            summary = {**status, "ok": False, "last_try_at": started, "error": f"포털 연결 실패: {str(exc)[:160]}"}
        _write_status(summary)
        return summary


def send_login_link(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = cfg or portal_config()
    if not cfg["enabled"]:
        return {"ok": False, "error": "포털이 아직 설정되지 않았습니다 (scripts\\setup_portal.cmd 실행)"}
    try:
        if _post(cfg, "/api/pc/send-link", {}).get("ok"):
            return {"ok": True, "channel": "telegram"}
    except Exception:
        pass
    from notify import ntfy_config, send_notification, view_action

    if not ntfy_config()["topic"]:
        return {"ok": False, "error": "텔레그램·ntfy 둘 다 연결되지 않았습니다"}
    send_notification("킴스 허브 폰 링크", "12시간 동안 쓸 수 있는 포털 링크입니다.", priority=3, tags=["link"],
                      actions=[view_action("포털 열기", login_link(cfg))])
    return {"ok": True, "channel": "ntfy"}


def trigger() -> None:
    _wake.set()


def start_background(provider_getter: Callable[[], Any], last_error: Callable[[], str], *,
                     suggestions: Callable[[], list[dict[str, Any]]] | None = None,
                     local_post: Callable[[str, dict[str, Any]], tuple[int, dict[str, Any]]] | None = None) -> bool:
    global _thread
    cfg = portal_config()
    if not cfg["enabled"] or (_thread is not None and _thread.is_alive()):
        return False

    def loop() -> None:
        time.sleep(3)
        while True:
            try:
                sync_once(provider_getter, last_error, suggestions=suggestions, local_post=local_post)
            except Exception:
                pass
            _wake.wait(portal_config()["interval"])
            _wake.clear()

    _thread = threading.Thread(target=loop, name="portal-sync", daemon=True)
    _thread.start()
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="폰·워치 승인 포털 동기화")
    parser.add_argument("--once", action="store_true", help="한 번 동기화 (승인 결정은 Jira 연결이 필요해 PC 큐 반영만 시도)")
    parser.add_argument("--login-link", action="store_true", help="12시간짜리 포털 로그인 링크 출력")
    parser.add_argument("--send-link", action="store_true", help="포털 링크를 텔레그램(없으면 ntfy)으로 보내기")
    args = parser.parse_args(argv)
    cfg = portal_config()
    if not cfg["enabled"]:
        print("포털 설정이 없습니다. scripts\\setup_portal.cmd 를 먼저 실행하세요.")
        return 1
    if args.login_link:
        print(login_link(cfg))
        return 0
    if args.send_link:
        print(json.dumps(send_login_link(cfg), ensure_ascii=False))
        return 0
    provider_getter = None
    last_error: Callable[[], str] = lambda: ""
    try:
        if str(REPO_ROOT) not in sys.path:
            sys.path.insert(0, str(REPO_ROOT))
        from workflow.task_provider import get_task_provider

        provider = get_task_provider({"jira": {"project_key": os.environ.get("JIRA_PROJECT_KEY", "APPL") or "APPL"}})
        provider_getter = lambda: provider
        last_error = lambda: getattr(provider, "last_error", "") or ""
    except Exception:
        provider_getter = None
    print(json.dumps(sync_once(provider_getter, last_error), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
