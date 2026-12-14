"""메일 기록: 그룹웨어 메일함 목록에 뜬 메일(제목, 보낸 사람, 날짜, 미리보기 300자)을 PC 에 남긴다.

메일 확장이 목록 화면이 받는 응답을 옆에서 받아 POST /api/mails 로 보낸다. 메일을 열지 않으므로
읽음 표시는 바뀌지 않는다.
메일을 열면 확장이 본문(앞 2만 자)을 POST /api/mails/body 로 보내 reports/mail/bodies 에 남긴다 (2026-12-14~).
본문은 이 PC 안에서 검색과 Claude(Claude 앱 도구·예약 작업)만 읽는다. Gemini·폰 포털로는 보내지 않는다.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
MAIL_DIR = REPO_ROOT / "reports" / "mail"
INDEX_JSON = MAIL_DIR / "index.json"
BODIES_DIR = MAIL_DIR / "bodies"
BODY_LIMIT = 20000
BODY_KEEP = 3000
_lock = threading.Lock()


def load() -> dict[str, Any]:
    try:
        data = json.loads(INDEX_JSON.read_text(encoding="utf-8"))
        return data if isinstance(data.get("mails"), dict) else {"mails": {}}
    except (OSError, json.JSONDecodeError):
        return {"mails": {}}


def upsert(items: list[dict[str, Any]], total: int = 0) -> dict[str, Any]:
    added = updated = 0
    now = datetime.now().isoformat(timespec="seconds")
    with _lock:
        data = load()
        mails = data["mails"]
        for raw in items[:500]:
            muid, mbox = str(raw.get("muid") or "").strip(), str(raw.get("mbox") or "").strip()
            subject = str(raw.get("subject") or "").strip()
            if not muid or not subject or len(muid) > 40 or len(mbox) > 40:
                continue
            key = f"{mbox}:{muid}"
            rec = {"subject": subject[:300], "from_name": str(raw.get("fromName") or "")[:80], "from_email": str(raw.get("fromEmail") or "")[:120],
                   "date": str(raw.get("date") or "")[:19], "seen": bool(raw.get("seen")), "attach": bool(raw.get("attach")),
                   "size": int(raw.get("size") or 0), "preview": str(raw.get("preview") or "")[:300], "box": str(raw.get("box") or "")[:40]}
            if key in mails:
                changes = {k: v for k, v in rec.items() if (v not in ("", 0) or k in ("seen", "attach")) and mails[key].get(k) != v}
                if changes:
                    mails[key].update(changes, updated_at=now)
                    updated += 1
            else:
                mails[key] = {**rec, "first_seen": now, "updated_at": now}
                added += 1
        if total:
            data["box_total"] = int(total)
        data["updated_at"] = now
        MAIL_DIR.mkdir(parents=True, exist_ok=True)
        tmp = INDEX_JSON.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, INDEX_JSON)
    return {"ok": True, "added": added, "updated": updated, "count": len(data["mails"])}


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().lower()


def save_body(body: dict[str, Any]) -> dict[str, Any]:
    """열어 본 메일의 본문을 저장하고, 같은 제목의 메일 기록에 연결한다."""
    subject = str(body.get("subject") or "").strip()[:300]
    text = str(body.get("body") or "")[:BODY_LIMIT]
    if not subject or len(text.strip()) < 20:
        raise ValueError("제목과 본문이 필요합니다")
    sender = str(body.get("sender") or "").strip()[:120]
    when = str(body.get("date") or "").strip()[:19]
    key = hashlib.sha1(f"{_norm(subject)}|{_norm(text[:500])}".encode("utf-8")).hexdigest()[:16]
    BODIES_DIR.mkdir(parents=True, exist_ok=True)
    path = BODIES_DIR / f"{key}.txt"
    path.write_text(f"제목: {subject}\n보낸 사람: {sender}\n날짜: {when}\n\n{text}", encoding="utf-8")
    linked = ""
    with _lock:
        data = load()
        target = _norm(subject)
        candidates = [(k, m) for k, m in data["mails"].items() if _norm(m.get("subject")) == target]
        if sender:
            named = [(k, m) for k, m in candidates if _norm(sender) in _norm(f"{m.get('from_name')} {m.get('from_email')}") or
                     _norm(m.get("from_name")) in _norm(sender)]
            candidates = named or candidates
        if candidates:
            linked, rec = max(candidates, key=lambda km: km[1].get("date", ""))
            if rec.get("body") != key:
                rec["body"] = key
                tmp = INDEX_JSON.with_suffix(".tmp")
                tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                os.replace(tmp, INDEX_JSON)
    files = sorted(BODIES_DIR.glob("*.txt"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in files[BODY_KEEP:]:
        try:
            old.unlink()
        except OSError:
            pass
    return {"ok": True, "key": key, "linked": linked, "chars": len(text)}


def body_text(key: str) -> str:
    key = re.sub(r"[^0-9a-f]", "", str(key or ""))[:16]
    path = BODIES_DIR / f"{key}.txt"
    try:
        return path.read_text(encoding="utf-8") if key and path.exists() else ""
    except OSError:
        return ""


def find_body(query: str) -> list[dict[str, Any]]:
    """제목(일부)이나 메일 기록 id 로 저장된 본문을 찾는다. 최신 순."""
    q = _norm(query)
    out = []
    for k, m in load()["mails"].items():
        if m.get("body") and (q in _norm(m.get("subject")) or q == k):
            out.append({"id": k, "subject": m.get("subject"), "from": m.get("from_name") or m.get("from_email"), "date": m.get("date"),
                        "text": body_text(m["body"])})
    if not out and BODIES_DIR.exists():
        for path in BODIES_DIR.glob("*.txt"):
            text = path.read_text(encoding="utf-8", errors="replace")
            head = text.split("\n", 1)[0]
            if q and q in _norm(head):
                out.append({"id": path.stem, "subject": head.replace("제목: ", ""), "from": "", "date": "", "text": text})
    out.sort(key=lambda r: str(r.get("date") or ""), reverse=True)
    return out


def stats(today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    data = load()
    mails = list(data["mails"].values())
    week = (today - timedelta(days=7)).isoformat()
    return {"count": len(mails), "box_total": data.get("box_total", 0), "unseen": sum(1 for m in mails if not m.get("seen")),
            "today": sum(1 for m in mails if m.get("date", "")[:10] == today.isoformat()),
            "week": sum(1 for m in mails if m.get("date", "")[:10] >= week), "updated_at": data.get("updated_at", "")}


def search(query: str = "", days: int = 30, limit: int = 100) -> list[dict[str, Any]]:
    since = (date.today() - timedelta(days=days)).isoformat()
    q = query.strip().lower()
    rows = [m for m in load()["mails"].values() if m.get("date", "")[:10] >= since
            and (not q or q in (m.get("subject", "") + m.get("from_name", "") + m.get("preview", "")).lower())]
    rows.sort(key=lambda m: m.get("date", ""), reverse=True)
    return rows[:limit]
