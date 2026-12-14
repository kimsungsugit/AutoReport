"""요청 메일 → Jira 작업 제안(B3)과 완료 회신 초안(B4).

- 메일 확장이 연 메일을 규칙으로 점수 매겨 '요청'이면 POST /api/mail-requests 로 보낸다.
  애매한 메일(review)은 Claude 작업 대기열(mail_triage)로 넘겨 Claude 가 판단한다.
- 킴스 허브에서 사람이 승인하면 그때 Jira 작업을 만든다(승인 전에는 Jira 에 아무것도 쓰지 않는다).
- 메일에서 만든 Jira 작업이 완료되면 보낸 사람에게 보낼 회신 초안을 reports/replies/<키>.md 로 만든다.
  발송은 하지 않는다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import sys
import threading
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent
for p in (SCRIPTS_DIR, REPO_ROOT):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

REQ_DIR = REPO_ROOT / "reports" / "mail_requests"
QUEUE_JSON = REQ_DIR / "queue.json"
REPLIES_DIR = REPO_ROOT / "reports" / "replies"
BODIES_DIR = REQ_DIR / "bodies"  # 회신 초안용 메일 본문 앞부분(4000자). PC 에만 둔다.
TASKS_JSON = REPO_ROOT / "reports" / "schedule" / "tasks.json"
ACTIVITY_DIR = REPO_ROOT / "reports" / "activity"
_lock = threading.Lock()


def _mod(name: str):
    module = sys.modules.get(f"scripts.{name}") or sys.modules.get(name)
    if module is not None:
        return module
    import importlib

    return importlib.import_module(name)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def load() -> list[dict[str, Any]]:
    try:
        return list(json.loads(QUEUE_JSON.read_text(encoding="utf-8")).get("requests") or [])
    except (OSError, json.JSONDecodeError):
        return []


def _save(items: list[dict[str, Any]]) -> None:
    REQ_DIR.mkdir(parents=True, exist_ok=True)
    cutoff = (date.today() - timedelta(days=90)).isoformat()
    items = [i for i in items if i.get("status") in ("pending", "review") or i.get("updated_at", "") >= cutoff]
    tmp = QUEUE_JSON.with_suffix(".tmp")
    tmp.write_text(json.dumps({"requests": items}, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, QUEUE_JSON)


def clean_subject(subject: str) -> str:
    text = re.sub(r"^\s*((re|fw|fwd|회신|전달)\s*[:：]\s*)+", "", str(subject or ""), flags=re.I)
    text = re.sub(r"^\s*\[(요청|회신\s*요청|협조\s*요청|업무\s*요청)\]\s*", "", text)
    return text.strip()[:150]


def add(body: dict[str, Any]) -> dict[str, Any]:
    subject = str(body.get("subject") or "").strip()
    if not subject:
        raise ValueError("subject 가 필요합니다")
    mail_key = str(body.get("mail_key") or "") or hashlib.sha1((str(body.get("mail_url")) + subject).encode("utf-8")).hexdigest()[:16]
    due = str(body.get("due") or "")
    if due and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", due):
        due = ""
    status = "review" if body.get("ambiguous") else "pending"
    with _lock:
        items = load()
        for item in items:
            if item.get("mail_key") == mail_key:
                return item
        item = {
            "id": secrets.token_hex(6), "mail_key": mail_key, "status": status,
            "subject": subject[:200], "summary": clean_subject(subject), "sender": str(body.get("sender") or "")[:80],
            "received": str(body.get("received") or "")[:10], "due": due, "score": int(body.get("score") or 0),
            "reasons": [str(r)[:40] for r in (body.get("reasons") or [])][:6], "mail_url": str(body.get("mail_url") or "")[:500],
            "excerpt": str(body.get("excerpt") or "")[:600], "source": str(body.get("source") or "mail")[:20],
            "created_at": _now(), "updated_at": _now(),
        }
        items.append(item)
        _save(items)
    body = str(body.get("body") or "").strip()
    if body:
        BODIES_DIR.mkdir(parents=True, exist_ok=True)
        body_path(item["id"]).write_text(body[:4000], encoding="utf-8")
    if status == "review":
        try:
            _mod("claude_jobs").enqueue("mail_triage", item["id"], {"subject": item["subject"], "sender": item["sender"], "excerpt": item["excerpt"]}, fallback_hours=24)
        except Exception:
            pass
    return item


def body_path(request_id: str) -> Path:
    return BODIES_DIR / f"{re.sub(r'[^0-9a-f]', '', request_id)[:12]}.txt"


def triage(request_id: str, is_request: bool, *, summary: str = "", due: str = "") -> dict[str, Any]:
    with _lock:
        items = load()
        for item in items:
            if item["id"] == request_id:
                item["status"] = "pending" if is_request else "dismissed"
                if summary:
                    item["summary"] = summary[:150]
                if re.fullmatch(r"\d{4}-\d{2}-\d{2}", due or ""):
                    item["due"] = due
                item["updated_at"] = _now()
                _save(items)
                return item
    raise KeyError(request_id)


def _workdays_after(start: date, n: int) -> date:
    day = start
    while n > 0:
        day += timedelta(days=1)
        if day.weekday() < 5:
            n -= 1
    return day


def decide(request_id: str, approve: bool, provider: Any = None, overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    overrides = overrides or {}
    with _lock:
        items = load()
        item = next((i for i in items if i["id"] == request_id), None)
        if item is None:
            raise KeyError("요청을 찾을 수 없습니다")
        if item.get("status") == "approved":
            return item
        if not approve:
            item.update(status="dismissed", updated_at=_now())
            _save(items)
            return item
        summary = str(overrides.get("summary") or item["summary"] or item["subject"]).strip()[:150]
        start = date.today().isoformat()
        end = str(overrides.get("end") or item.get("due") or _workdays_after(date.today(), 3).isoformat())
        if end < start:
            end = start
        if item.get("source") == "meeting":
            description = f"회의록 액션 아이템에서 만든 작업\n회의: {item['sender']}\n원래 내용: {item['subject']}"
        else:
            description = (f"메일 요청에서 만든 작업\n보낸 사람: {item['sender']}\n받은 날: {item['received']}\n원래 제목: {item['subject']}")
        try:
            key = provider.create_issue("task", summary, description, start, end, str(overrides.get("epic_key") or ""),
                                        project_key=os.environ.get("JIRA_PROJECT_KEY", "APPL"), report_required="no") if provider else ""
        except Exception as exc:
            key, error = "", str(exc)
        else:
            error = "" if key else "Jira 작업을 만들지 못했습니다"
        item.update(status="approved" if key else "failed", created_key=key, error=error[:200], start=start, end=end,
                    summary=summary, updated_at=_now())
        _save(items)
    if item.get("created_key"):
        try:
            hub = sys.modules.get("scripts.hub_routes") or sys.modules.get("hub_routes")
            if hub is None:
                import hub_routes as hub
            hub.record_activity({"type": "jira_created", "title": f"{item['created_key']} {summary}", "summary": "메일 요청에서 승인해 만든 작업",
                             "metadata": {"jiraKey": item["created_key"], "mailUrl": item["mail_url"], "mailSubject": item["subject"],
                                          "sender": item["sender"], "source": "mail_request"}, "dedup": f"mailreq|{item['id']}"})
        except Exception:
            pass
    return item


def mail_links(days: int = 120) -> dict[str, dict[str, str]]:
    links: dict[str, dict[str, str]] = {}
    for offset in range(days):
        path = ACTIVITY_DIR / f"{(date.today() - timedelta(days=offset)).isoformat()}.jsonl"
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                meta = json.loads(line).get("metadata") or {}
            except json.JSONDecodeError:
                continue
            key = meta.get("jiraKey")
            if key and (meta.get("mailSubject") or meta.get("mailUrl")) and key not in links:
                links[key] = {"subject": meta.get("mailSubject", ""), "sender": meta.get("sender", ""), "mail_url": meta.get("mailUrl", "")}
    for item in load():
        if item.get("created_key"):
            links.setdefault(item["created_key"], {"subject": item["subject"], "sender": item["sender"], "mail_url": item["mail_url"]})
    return links


def reply_text(key: str, task: dict[str, Any], link: dict[str, str]) -> str:
    subject = clean_subject(link.get("subject") or task.get("summary") or key)
    sender = (link.get("sender") or "").split("<")[0].strip()
    greet = f"{sender}님, 안녕하세요." if sender else "안녕하세요."
    return "\n".join([
        f"# RE: {subject}", "",
        f"받는 사람: {link.get('sender') or '(원 메일 보낸 사람)'}",
        f"원 메일: {link.get('mail_url') or '(링크 없음)'}", "",
        "## 본문", "",
        greet, "",
        f"요청하신 '{subject}' 건을 마무리하여 알려 드립니다.", "",
        "- 처리 내용: (작성)",
        f"- 완료일: {task.get('end') or date.today().isoformat()}",
        "- 참고 사항: (작성)", "",
        "확인 부탁드립니다. 추가로 필요한 부분이 있으면 말씀해 주세요.", "",
        "감사합니다.", "",
        f"<!-- Jira {key}, 자동 작성 초안. 보내기 전에 내용을 확인하세요. -->", ""])


def make_replies(snapshot: dict[str, Any] | None = None) -> list[str]:
    snapshot = snapshot if snapshot is not None else json.loads(TASKS_JSON.read_text(encoding="utf-8")) if TASKS_JSON.exists() else {}
    done = {it["key"]: it for it in snapshot.get("items") or [] if it.get("status") == "done" and it.get("key")}
    made = []
    for key, link in mail_links().items():
        target = REPLIES_DIR / f"{key}.md"
        if key not in done or target.exists():
            continue
        REPLIES_DIR.mkdir(parents=True, exist_ok=True)
        target.write_text(reply_text(key, done[key], link), encoding="utf-8")
        try:
            _mod("doc_registry").register(target, by="claude", title=f"회신 초안 {key}", kind="reply", note="Jira 완료로 자동 작성")
            _mod("claude_jobs").enqueue("reply_draft", key, {"path": str(target), "subject": link.get("subject", "")}, fallback_hours=12)
        except Exception:
            pass
        made.append(key)
    if made:
        try:
            from notify import send_notification

            send_notification(f"완료 회신 초안 {len(made)}건", ", ".join(made) + " 회신 초안을 킴스 허브에서 확인하세요. 보내기는 직접 하세요.", priority=3, tags=["envelope"])
        except Exception:
            pass
    return made


def list_replies() -> list[dict[str, Any]]:
    if not REPLIES_DIR.exists():
        return []
    return [{"key": p.stem, "title": (p.read_text(encoding="utf-8", errors="replace").splitlines() or [p.stem])[0].lstrip("# ").strip(),
             "updated_at": datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="minutes")}
            for p in sorted(REPLIES_DIR.glob("*.md"), key=lambda x: x.stat().st_mtime, reverse=True)[:10]]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="요청 메일 제안과 완료 회신 초안")
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("replies")
    sub.add_parser("list")
    tri = sub.add_parser("triage")
    tri.add_argument("request_id")
    tri.add_argument("--request", choices=["yes", "no"], required=True)
    tri.add_argument("--summary", default="")
    tri.add_argument("--due", default="")
    args = parser.parse_args(argv)
    if args.cmd == "replies":
        print(json.dumps({"replies": make_replies()}, ensure_ascii=False))
    elif args.cmd == "triage":
        print(json.dumps(triage(args.request_id, args.request == "yes", summary=args.summary, due=args.due), ensure_ascii=False))
    else:
        print(json.dumps([i for i in load() if i.get("status") in ("pending", "review")], ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
