"""근태(연차·반차·반반차·출장) 기록 원장.

메일 확장이 그룹웨어 화면에서 본 '내가 기안한' 근태신청 문서를 보내 주면 여기에 쌓는다.
제목·이름은 저장하지 않고 문서 번호, 종류, 날짜, 결재 상태만 둔다.
"""
from __future__ import annotations

import json
import os
import re
import threading
from datetime import date, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
LEAVE_DIR = REPO_ROOT / "reports" / "leave"
LEAVE_JSON = LEAVE_DIR / "records.json"
KINDS = {
    "annual": ("연차", 1.0), "half_am": ("오전 반차", 0.5), "half_pm": ("오후 반차", 0.5),
    "quarter_am": ("오전 반반차", 0.25), "quarter_pm": ("오후 반반차", 0.25),
    "trip": ("출장", 0.0), "sick": ("병가", 0.0), "family": ("경조 휴가", 0.0), "other": ("기타 근태", 0.0),
}
STATUSES = ("approved", "pending", "rejected")
DOC_ID_RE = re.compile(r"^[0-9A-Za-z_-]{1,40}$")
_lock = threading.Lock()


def classify(label: str) -> str:
    text = re.sub(r"\s+", "", str(label or ""))
    pm = "오후" in text
    if "반반차" in text:
        return "quarter_pm" if pm else "quarter_am"
    if "반차" in text:
        return "half_pm" if pm else "half_am"
    if "출장" in text:
        return "trip"
    if "연차" in text or "년차" in text or "휴가" == text:
        return "annual"
    if "병가" in text:
        return "sick"
    if "경조" in text:
        return "family"
    return "other"


def _valid_day(value: str) -> bool:
    try:
        date.fromisoformat(value)
        return True
    except (TypeError, ValueError):
        return False


def load() -> dict[str, Any]:
    try:
        data = json.loads(LEAVE_JSON.read_text(encoding="utf-8"))
        return data if isinstance(data.get("records"), dict) else {"records": {}}
    except (OSError, json.JSONDecodeError):
        return {"records": {}}


def upsert(records: list[dict[str, Any]]) -> dict[str, Any]:
    accepted, rejected = 0, 0
    now = datetime.now().isoformat(timespec="seconds")
    with _lock:
        data = load()
        store = data["records"]
        for raw in records[:200]:
            doc_id = str(raw.get("docId") or "").strip()
            kind = str(raw.get("kind") or "").strip() or classify(raw.get("label", ""))
            start = str(raw.get("date") or "").strip()
            end = str(raw.get("end") or start).strip()
            status = str(raw.get("status") or "pending").strip()
            if not DOC_ID_RE.match(doc_id) or kind not in KINDS or not _valid_day(start) or not _valid_day(end) or end < start or status not in STATUSES:
                rejected += 1
                continue
            previous = store.get(doc_id, {})
            store[doc_id] = {
                "doc_id": doc_id, "kind": kind, "date": start, "end": end, "status": status,
                "submitted": str(raw.get("submitted") or previous.get("submitted") or "")[:10],
                "calendar": bool(raw.get("calendar", previous.get("calendar", False))),
                "first_seen": previous.get("first_seen") or now, "updated_at": now,
            }
            if kind == "trip":
                detail = raw.get("trip") if isinstance(raw.get("trip"), dict) else None
                if detail:
                    fields = detail.get("fields") if isinstance(detail.get("fields"), dict) else {}
                    store[doc_id]["trip"] = {
                        "place": str(detail.get("place") or "")[:200], "direct_out": bool(detail.get("direct_out")), "direct_in": bool(detail.get("direct_in")),
                        "start_time": str(detail.get("start_time") or "")[:5], "end_time": str(detail.get("end_time") or "")[:5],
                        "reason": str(detail.get("reason") or "")[:200],
                        "fields": {str(k)[:30]: str(v)[:200] for k, v in list(fields.items())[:20]}, "read_at": now}
                elif previous.get("trip"):
                    store[doc_id]["trip"] = previous["trip"]
            accepted += 1
        LEAVE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = LEAVE_JSON.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, LEAVE_JSON)
    return {"ok": True, "accepted": accepted, "rejected": rejected}


BALANCE_JSON = LEAVE_DIR / "balance.json"


def set_balance(body: dict[str, Any]) -> dict[str, Any]:
    """인사팀 '연차 사용현황 안내' 메일의 공식 숫자와 사용 내역을 저장한다."""
    def num(key: str) -> float | None:
        try:
            return float(body.get(key)) if body.get(key) is not None else None
        except (TypeError, ValueError):
            return None

    basis = str(body.get("basis") or "")[:10]
    if not _valid_day(basis):
        basis = date.today().isoformat()
    history = []
    for row in (body.get("history") or [])[:200]:
        day = str(row.get("date") or "")
        if _valid_day(day):
            history.append({"date": day, "kind": classify(row.get("label", "")), "label": str(row.get("label") or "")[:20],
                            "days": float(row.get("days") or 0)})
    data = {"basis": basis, "carry": num("carry"), "granted": num("granted"), "total": num("total"), "used": num("used"),
            "remaining": num("remaining"), "counts": {k: num(k) for k in ("annual", "half", "quarter", "other")},
            "history": history, "received_at": datetime.now().isoformat(timespec="seconds")}
    if data["total"] is None or data["remaining"] is None:
        raise ValueError("총 연차와 잔여 연차가 필요합니다")
    with _lock:
        previous = load_balance()
        if previous.get("basis", "") > basis:
            return {"ok": True, "kept": previous["basis"]}
        LEAVE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = BALANCE_JSON.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, BALANCE_JSON)
    return {"ok": True, "basis": basis, "history": len(history)}


def load_balance() -> dict[str, Any]:
    try:
        return json.loads(BALANCE_JSON.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _workdays(start: str, end: str) -> int:
    try:
        from kr_holidays import is_business_day
    except ImportError:
        from scripts.kr_holidays import is_business_day
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    return sum(1 for n in range((last - first).days + 1) if is_business_day(date.fromordinal(first.toordinal() + n)))


def entitlement() -> float | None:
    try:
        value = float(os.environ.get("LEAVE_ANNUAL_DAYS", "") or "nan")
    except ValueError:
        return None
    return value if value == value and value > 0 else None


def summary(year: int | None = None, today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    year = year or today.year
    items = []
    for rec in load()["records"].values():
        if rec.get("status") == "rejected" or not str(rec.get("date", "")).startswith(str(year)):
            continue
        label, weight = KINDS.get(rec["kind"], ("기타 근태", 0.0))
        days = weight * (_workdays(rec["date"], rec.get("end") or rec["date"]) if rec["kind"] == "annual" else 1)
        span = _workdays(rec["date"], rec.get("end") or rec["date"]) if rec["kind"] == "trip" else 0
        items.append({**rec, "label": label, "days": days, "trip_days": span})
    balance = load_balance()
    if balance.get("basis", "").startswith(str(year)):
        seen = {(r["date"], r["kind"].split("_")[0]) for r in items}
        for row in balance.get("history") or []:
            key = (row["date"], row["kind"].split("_")[0])
            if key in seen or row["kind"] not in KINDS:
                continue
            label = KINDS[row["kind"]][0].replace("오전 ", "")
            items.append({"doc_id": f"hr-{row['date']}-{row['kind']}", "kind": row["kind"], "date": row["date"], "end": row["date"],
                          "status": "approved", "label": label, "days": row.get("days") or KINDS[row["kind"]][1], "trip_days": 0, "source": "hr"})
    items.sort(key=lambda r: (r["date"], r["doc_id"]))
    approved = [r for r in items if r["status"] == "approved"]
    today_iso = today.isoformat()
    pending = round(sum(r["days"] for r in items if r["status"] == "pending"), 2)
    used = round(sum(r["days"] for r in approved if r["date"] <= today_iso), 2)
    scheduled = round(sum(r["days"] for r in approved if r["date"] > today_iso), 2)
    total = entitlement()
    official = None
    if balance.get("basis", "").startswith(str(year)) and balance.get("total") is not None:
        total = balance["total"]
        official = _reconcile(balance, approved, today_iso)
        used = round((balance.get("used") or 0) + official["added_to_date"], 2)
        scheduled = official["added_scheduled"]
    remaining = official["estimated_remaining"] if official else (round(total - used - scheduled, 2) if total is not None else None)
    counts: dict[str, int] = {}
    for rec in approved:
        counts[rec["kind"]] = counts.get(rec["kind"], 0) + 1
    months = [{"month": m, "days": round(sum(r["days"] for r in approved if int(r["date"][5:7]) == m), 2),
               "trips": sum(1 for r in approved if r["kind"] == "trip" and int(r["date"][5:7]) == m)} for m in range(1, 13)]
    upcoming = [r for r in items if r["date"] >= today_iso][:3]
    return {
        "year": year, "used_days": used, "scheduled_days": scheduled, "pending_days": pending, "total_days": total, "official": official,
        "remaining_days": remaining,
        "trip_count": counts.get("trip", 0), "trip_days": sum(r["trip_days"] for r in approved),
        "counts": counts, "months": months, "items": items, "upcoming": upcoming,
        "labels": {k: v[0] for k, v in KINDS.items()},
    }


def _family(kind: str) -> str:
    return str(kind or "").split("_")[0]


def _reconcile(balance: dict[str, Any], approved: list[dict[str, Any]], today_iso: str) -> dict[str, Any]:
    """인사 메일 숫자에 그룹웨어 승인 근태 중 인사 내역에 빠진 것을 더한다.

    인사 메일의 기준일(basis)은 보낸 날일 뿐이고, 실제 자료는 그보다 앞에서 끊겨 있을 수 있다.
    내역 합계가 인사 사용일수와 맞으면 내역이 완전하다고 보고, 내역에 없는 승인 근태는 날짜와 상관없이 더한다.
    맞지 않으면 내역 마지막 날 이후 것만 더한다 (이중 계산 방지).
    """
    history = [h for h in balance.get("history") or [] if h.get("kind") in KINDS]
    hr_keys = {(h["date"], _family(h["kind"])) for h in history}
    hist_sum = round(sum(float(h.get("days") or 0) for h in history), 2)
    hr_used = balance.get("used")
    complete = bool(history) and hr_used is not None and abs(hist_sum - float(hr_used)) < 0.01
    data_until = max((h["date"] for h in history), default=balance["basis"])
    missing = [r for r in approved
               if r.get("source") != "hr" and r["days"] > 0 and (r["date"], _family(r["kind"])) not in hr_keys
               and (complete or r["date"] > data_until)]
    added_to_date = round(sum(r["days"] for r in missing if r["date"] <= today_iso), 2)
    added_scheduled = round(sum(r["days"] for r in missing if r["date"] > today_iso), 2)
    added = round(added_to_date + added_scheduled, 2)
    return {"basis": balance["basis"], "data_until": data_until, "history_complete": complete,
            "total": balance["total"], "used": hr_used, "remaining": balance.get("remaining"),
            "carry": balance.get("carry"), "granted": balance.get("granted"),
            "added": added, "added_to_date": added_to_date, "added_scheduled": added_scheduled, "after_basis": added,
            "missing": [{"date": r["date"], "label": r["label"], "days": r["days"], "doc_id": r["doc_id"]} for r in missing],
            "estimated_remaining": round((balance.get("remaining") or 0) - added, 2)}
