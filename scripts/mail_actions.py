"""메일 → 다음 할 일. 사람이 고른 것만 한다(2026-12-17 사용자 요청).

- 회신이 필요해 보이는 새 메일은 텔레그램으로 먼저 묻는다: [회신 초안] [회신 + 필요한 자료 초안] [괜찮아요].
- 허브 앱(PC·폰) 메일 화면과 텔레그램 "메일 요약"에서 메일마다 [일정 등록] [회신 초안] [새 개발] 을 고르고, 단계마다 묻는다.
- 회신 초안·자료 초안은 Claude 가 PC 에 저장된 본문으로 쓴다(prep_work mail_reply → 승인 대기). 본문은 밖으로 보내지 않고, 메일은 보내지 않는다.
- 일정은 방문·회의 일정(폰 포털 visits: 출발·시작 알림), 새 개발은 dev_flow(메일 본문이 요구사항 원문).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import threading
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
OFFERS_JSON = REPO_ROOT / "reports" / "mail" / "offers.json"
MY_MAIL = os.environ.get("MY_MAIL_ADDRESS", "kss1119@hyunbo.com").lower()
OFFER_WINDOW_HOURS = 36
OFFERS_PER_RUN = 3
OFFERS_PER_DAY = 12
STYLES = {0: "", 1: "확인·수락", 2: "일정 조율", 3: "자료 요청"}
_lock = threading.Lock()

AUTO_FROM = re.compile(r"(no-?reply|donotreply|mailer|발신전용|newsletter|webmaster|알림)", re.I)
AUTO_SUBJ = re.compile(r"(^\s*[\[(]\s*광고\s*[\])]|스팸\s*관리|뉴스레터|웹진|webzine|수신\s*거부|근태\s*알림|발신\s*전용)", re.I)
NOTICE = re.compile(r"(공\s*지|웨비나|webinar|설문|세미나|콘테스트|공모|응모|모집|이벤트|시스템\s*점검)", re.I)
REPLY_PREFIX = re.compile(r"^\s*(re|회신|답장)\s*[:：]", re.I)
TAGS = [("긴급", re.compile(r"(긴급|급히|시급|ASAP|필독|오늘\s*중)", re.I)),
        ("요청", re.compile(r"(요청|부탁|요망|바랍니다|주시기|해\s*주세요|해\s*주십시오|협조|제출)")),
        ("회신", re.compile(r"(회신|답변|답장|의견\s*(을\s*)?(주|부탁|요청))")),
        ("검토", re.compile(r"(검토|리뷰|확인\s*(부탁|요청|바랍|해\s*주))"))]
DUE = re.compile(r"((?:\d{4}\s*[-./]\s*)?\d{1,2}\s*[-/.]\s*\d{1,2}|\d{1,2}\s*월\s*\d{1,2}\s*일)\s*(\([월화수목금토일]\))?\s*(까지|마감|중|전)|"
                 r"(오늘|금일|내일|명일|이번\s*주|금주|차주|다음\s*주)\s*(중|까지|내)|(마감|기한|due)\s*[:：]?\s*(\d{1,2}\s*[/.]\s*\d{1,2}|\d{1,2}\s*월\s*\d{1,2}\s*일)", re.I)

DATE_RES = [re.compile(r"(?<!\d)(20\d\d)\s*[-./년]\s*(\d{1,2})\s*[-./월]\s*(\d{1,2})\s*일?(?!\d)"),
            re.compile(r"(?<![\d.])(\d{1,2})\s*월\s*(\d{1,2})\s*일"),
            re.compile(r"(?<![\d./])(\d{1,2})\s*/\s*(\d{1,2})(?![\d/])(?:\s*\([월화수목금토일]\))?")]
REL_DATE = re.compile(r"(오늘|금일|내일|명일|모레)")
TIME_RES = [re.compile(r"(오전|오후|AM|PM)?\s*(\d{1,2})\s*:\s*(\d{2})(?!\d)", re.I),
            re.compile(r"(오전|오후)?\s*(\d{1,2})\s*시(?:\s*(\d{1,2})\s*분|\s*(반))?")]
PLACE_RE = re.compile(r"(?:장\s*소|위\s*치|회의실|방문\s*처)\s*[:：]\s*([^\n,/|]{2,40})")
EVENT_HINT = re.compile(r"(회의|미팅|meeting|방문|참석|일시|일정|세미나|교육|면담|검토\s*회|킥오프|kick.?off|점검)", re.I)
SKIP_LINE = re.compile(r"^\s*(보낸\s*(사람|날짜)|받는\s*사람|참조|날짜|sent|date|from|to|cc|subject|제목)\s*[:：]", re.I)


def _sib(name: str):
    module = sys.modules.get(f"scripts.{name}") or sys.modules.get(name)
    if module is not None:
        return module
    import importlib

    return importlib.import_module(f"scripts.{name}" if __package__ == "scripts" else name)


def app_id(key: str) -> str:
    """app_data._fid("mail", key) 와 같은 12자리 id (허브 앱·폰·텔레그램이 쓰는 메일 id)."""
    return hashlib.sha1(f"mail|{key}".encode("utf-8")).hexdigest()[:12]


def find(mail_id: str) -> tuple[str, dict[str, Any]] | tuple[None, None]:
    for key, rec in (_sib("mail_log").load().get("mails") or {}).items():
        if app_id(key) == mail_id:
            return key, rec
    return None, None


def body_for(rec: dict[str, Any]) -> str:
    try:
        return _sib("mail_log").body_text(rec.get("body") or "") if rec.get("body") else ""
    except Exception:
        return ""


def _sender(rec: dict[str, Any]) -> str:
    return str(rec.get("from_name") or rec.get("from_email") or "")


def is_auto(rec: dict[str, Any]) -> bool:
    return bool(AUTO_FROM.search(f"{rec.get('from_email', '')} {rec.get('from_name', '')}") or AUTO_SUBJ.search(str(rec.get("subject") or "")))


def reply_reasons(rec: dict[str, Any]) -> list[str]:
    """회신이 필요해 보이는 이유(태그·기한). 받은 메일이 아니거나 알림·광고·공지·내가 보낸 것이면 []."""
    if str(rec.get("box") or "").upper() == "SENT" or is_auto(rec) or NOTICE.search(str(rec.get("subject") or "")):
        return []
    if MY_MAIL and MY_MAIL in str(rec.get("from_email") or "").lower():
        return []
    subject = str(rec.get("subject") or "")
    text = ("" if REPLY_PREFIX.search(subject) else subject + " ") + str(rec.get("preview") or "")
    out = [name for name, rx in TAGS if rx.search(text)]
    due = DUE.search(text)
    if due:
        out.append("기한 " + re.sub(r"\s+", " ", due.group(0)).strip())
    return out


def clean_subject(subject: str) -> str:
    s = re.sub(r"^\s*((re|fw|fwd|회신|답장|전달)\s*[:：]\s*|\[[^\]]{1,24}\]\s*)+", "", str(subject or ""), flags=re.I)
    return re.sub(r"\s+", " ", s).strip()


def _mail_day(rec: dict[str, Any]) -> date:
    try:
        return datetime.fromisoformat(str(rec.get("date") or "")[:19].replace(" ", "T")).date()
    except ValueError:
        return date.today()


def _find_date(text: str, base: date) -> date | None:
    m = REL_DATE.search(text)
    rel = {"오늘": 0, "금일": 0, "내일": 1, "명일": 1, "모레": 2}.get(m.group(1)) if m else None
    found: list[tuple[int, date]] = []
    for i, rx in enumerate(DATE_RES):
        for g in rx.finditer(text):
            try:
                if i == 0:
                    d = date(int(g.group(1)), int(g.group(2)), int(g.group(3)))
                else:
                    month, day = int(g.group(1)), int(g.group(2))
                    d = date(base.year, month, day)
                    if d < base - timedelta(days=60):
                        d = date(base.year + 1, month, day)
            except ValueError:
                continue
            if base - timedelta(days=1) <= d <= base + timedelta(days=150):
                found.append((g.start(), d))
    if found:
        return min(found)[1]
    if rel is not None:
        return base + timedelta(days=rel)
    return None


def _find_time(text: str) -> str:
    for rx in TIME_RES:
        for g in rx.finditer(text):
            ampm, hour = (g.group(1) or "").upper(), int(g.group(2))
            minute = 30 if len(g.groups()) >= 4 and g.group(4) else int(g.group(3) or 0)
            if hour > 23 or minute > 59:
                continue
            if ampm in ("오후", "PM") and hour < 12:
                hour += 12
            elif not ampm and 1 <= hour <= 6:
                hour += 12
            if 7 <= hour <= 21:
                return f"{hour:02d}:{minute:02d}"
    return ""


def guess_event(rec: dict[str, Any], body: str = "") -> dict[str, Any] | None:
    """메일 제목·본문(없으면 미리보기)에서 일정 후보(날짜·시간·장소·제목). 날짜를 못 찾으면 None. 시간은 비어 있을 수 있다."""
    subject = str(rec.get("subject") or "")
    text = body or str(rec.get("preview") or "")
    lines = [ln for ln in text.splitlines() if not SKIP_LINE.search(ln)]
    body_text = "\n".join(lines)
    base = _mail_day(rec)
    when = _find_date(subject, base)
    near = ""
    if when is None:
        for ln in lines:
            if EVENT_HINT.search(ln) or DUE.search(ln):
                d = _find_date(ln, base)
                if d:
                    when, near = d, ln
                    break
    if when is None:
        when = _find_date(body_text, base)
    if when is None:
        return None
    hm = _find_time(subject) or (_find_time(near) if near else "") or _find_time(body_text)
    place = PLACE_RE.search(body_text)
    title = clean_subject(subject)
    for rx in DATE_RES + TIME_RES + [REL_DATE, re.compile(r"\([월화수목금토일]\)")]:
        title = rx.sub(" ", title)
    title = re.sub(r"\s+", " ", re.sub(r"[,，]", " ", title)).strip(" -·:")[:50] or clean_subject(subject)[:50] or "메일 일정"
    return {"date": when.isoformat(), "time": hm, "place": place.group(1).strip()[:40] if place else "", "title": title, "minutes": 60}


def event_text(date_iso: str, hm: str, title: str, place: str = "", minutes: int = 60) -> str:
    """폰 포털 방문·회의 일정 문장("회의: 12/18 14:00 제목, 장소 (60분)")."""
    d = date.fromisoformat(date_iso)
    title = re.sub(r"\s+", " ", re.sub(r"[,，\n]+", " ", str(title or ""))).strip()[:50] or "메일 일정"
    place = re.sub(r"\s+", " ", re.sub(r"[,，\n]+", " ", str(place or ""))).strip()[:60]
    minutes = max(10, min(int(minutes or 60), 600))
    return f"회의: {d.month}/{d.day} {hm} {title}" + (f", {place}" if place else "") + f" ({minutes}분)"


def view(rec: dict[str, Any], use_body: bool = False) -> dict[str, Any]:
    """메일별 도움 정보. 포털(폰·텔레그램)로 가는 앱 자료에는 제목·앞 300자로만 계산한다(본문에서 뽑은 것도 밖으로 안 보냄).
    use_body=True 는 PC 허브 화면 전용(로컬 API)."""
    body = body_for(rec) if use_body else ""
    return {"reply": reply_reasons(rec), "guess": guess_event(rec, body), "has_body": bool(rec.get("body"))}


def _read_offers() -> dict[str, Any]:
    try:
        data = json.loads(OFFERS_JSON.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_offers(data: dict[str, Any]) -> None:
    OFFERS_JSON.parent.mkdir(parents=True, exist_ok=True)
    items = sorted((data.get("mails") or {}).items(), key=lambda kv: str(kv[1].get("at") or ""))[-500:]
    data["mails"] = dict(items)
    tmp = OFFERS_JSON.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(OFFERS_JSON)


def answered(mail_id: str) -> str:
    return str(((_read_offers().get("mails") or {}).get(mail_id) or {}).get("answer") or "")


def _mark(mail_id: str, **fields: Any) -> None:
    with _lock:
        data = _read_offers()
        mails = data.setdefault("mails", {})
        mails[mail_id] = {**(mails.get(mail_id) or {}), **fields, "at": datetime.now().isoformat(timespec="seconds")}
        _write_offers(data)


def offer_message(rec: dict[str, Any], reasons: list[str]) -> str:
    return (f"{_sender(rec)} · {rec.get('subject', '')}\n회신이 필요해 보입니다 ({', '.join(reasons)}). 회신 초안을 만들까요?\n"
            "Claude가 PC에 저장된 본문으로 쓰고 승인 대기에 둡니다. 메일은 보내지 않습니다.")


def offer_new(now: datetime | None = None) -> list[str]:
    """새로 들어온(36시간 안) 회신이 필요해 보이는 메일을 텔레그램으로 묻는다. 한 번 물은 메일은 다시 묻지 않는다."""
    now = now or datetime.now()
    since = (now - timedelta(hours=OFFER_WINDOW_HOURS)).isoformat(timespec="seconds")
    today = now.date().isoformat()
    data = _read_offers()
    if data.get("paused"):
        return []
    done = data.get("mails") or {}
    sent_today = sum(1 for v in done.values() if str(v.get("asked_at") or "")[:10] == today)
    rows = sorted((_sib("mail_log").load().get("mails") or {}).items(), key=lambda kv: str(kv[1].get("date") or ""))
    out = []
    for key, rec in rows:
        if len(out) >= OFFERS_PER_RUN or sent_today + len(out) >= OFFERS_PER_DAY:
            break
        mid = app_id(key)
        if mid in done or str(rec.get("first_seen") or "") < since:
            continue
        reasons = reply_reasons(rec)
        if not reasons:
            continue
        buttons = [{"text": "✉️ 회신 초안", "data": f"m:{mid}:r0"}, {"text": "📎 회신 + 자료 초안", "data": f"m:{mid}:r1"},
                   {"text": "괜찮아요", "data": f"m:{mid}:x"}]
        _sib("prep_work").notify("회신 초안을 만들까요? · 메일", offer_message(rec, reasons), buttons=buttons)
        _mark(mid, asked_at=now.isoformat(timespec="seconds"), subject=str(rec.get("subject") or "")[:120])
        out.append(mid)
    return out


def _requirements(rec: dict[str, Any], body: str) -> str:
    return (f"메일에서 만든 개발입니다.\n\n- 메일 제목: {rec.get('subject', '')}\n- 보낸 사람: {_sender(rec)} <{rec.get('from_email', '')}>\n"
            f"- 받은 날: {str(rec.get('date') or '')[:16]}\n\n## 메일 본문\n\n" + (body or str(rec.get("preview") or "") + "\n\n(본문 앞 300자만 있음. 그룹웨어에서 메일을 열면 전체 본문이 저장됩니다.)"))


def _attachments(mail_id: str) -> list[dict[str, Any]]:
    """회신 초안을 쓸 때 Claude 가 읽을 첨부(PC 경로·뽑은 글자 파일). PC 안에서만 쓴다."""
    try:
        att = _sib("mail_attach")
        out = []
        for f in att.for_mail(mail_id):
            r = att.get(f["id"]) or {}
            out.append({"name": f["name"], "path": r.get("path", ""), "text_file": str(att.TEXT_DIR / f"{f['id']}.txt") if f.get("text") else ""})
        return out
    except Exception:
        return []


def apply(action: dict[str, Any], via: str = "hub") -> dict[str, Any]:
    """사람이 고른 일 하나를 한다. action: {id, action: reply|dev|event|skip, ...}."""
    mail_id = str(action.get("id") or "")
    what = str(action.get("action") or "")
    if not re.fullmatch(r"[0-9a-f]{12}", mail_id) or what not in ("reply", "dev", "event", "skip"):
        return {"ok": False, "error": "잘못된 요청입니다"}
    key, rec = find(mail_id)
    if not rec:
        return {"ok": False, "error": "메일 기록에서 그 메일을 찾지 못했습니다"}
    if what == "skip":
        _mark(mail_id, answer="skip", via=via)
        return {"ok": True, "message": "알겠습니다. 이 메일은 다시 묻지 않습니다."}
    body = body_for(rec)
    if what == "reply":
        docs = bool(action.get("docs"))
        style = STYLES.get(int(action.get("style") or 0), "") if str(action.get("style") or "0").isdigit() else ""
        note = str(action.get("note") or "").strip()[:300]
        source = {"subject": rec.get("subject", ""), "sender": _sender(rec), "sender_email": rec.get("from_email", ""),
                  "received": str(rec.get("date") or "")[:16], "due": "", "excerpt": str(rec.get("preview") or "")[:300],
                  "body_file": str(_sib("mail_log").BODIES_DIR / f"{rec['body']}.txt") if body else "",
                  "reasons": reply_reasons(rec), "with_docs": docs, "style": style, "note": note, "mail_id": mail_id, "asked_via": via,
                  "attachments": _attachments(mail_id)}
        item = _sib("prep_work").create("mail_reply", f"mail-{mail_id}", f"RE: {rec.get('subject', '')}", source)
        if item is None:
            return {"ok": False, "error": "이 메일의 회신 초안을 이미 맡겼습니다. 승인 대기를 보세요."}
        _mark(mail_id, answer="reply_docs" if docs else "reply", via=via, prep_id=item["id"])
        return {"ok": True, "prep_id": item["id"],
                "message": ("회신 초안" + (" + 필요한 자료 초안" if docs else "") + "을 Claude에게 맡겼습니다. 다음 Claude 차례(평일 08:40·12:40·17:40)에 써서 승인 대기에 두고 알려 드립니다."
                            + ("" if body else " (본문이 아직 PC에 없어 앞 300자만 보고 씁니다. 그룹웨어에서 메일을 한 번 열면 본문이 저장됩니다.)"))}
    if what == "dev":
        name = str(action.get("name") or "").strip()[:60] or clean_subject(rec.get("subject", ""))[:60]
        name = re.sub(r'[\\/:*?"<>|]', " ", name).strip() or "메일 개발"
        project = _sib("dev_flow").create(name, _requirements(rec, body), via=via)
        _mark(mail_id, answer="dev", via=via, dev_id=project.get("id", ""))
        return {"ok": True, "dev_id": project.get("id", ""),
                "message": f"새 개발 '{name}'을 만들었습니다. 메일 본문을 요구사항으로 Claude가 요구사항 분석서를 준비하면 승인 대기로 알려 드립니다."}
    d, hm = str(action.get("date") or "")[:10], str(action.get("time") or "")[:5]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) or not re.fullmatch(r"\d{2}:\d{2}", hm):
        return {"ok": False, "error": "날짜와 시간을 넣어 주세요"}
    try:
        minutes = int(action.get("minutes") or 60)
    except (TypeError, ValueError):
        minutes = 60
    text = event_text(d, hm, str(action.get("title") or rec.get("subject") or ""), str(action.get("place") or ""), minutes)
    res = _sib("hub_chat").visit_api("add", text=text)
    if not res.get("ok"):
        return {"ok": False, "error": res.get("error") or "일정을 넣지 못했습니다"}
    _mark(mail_id, answer="event", via=via)
    return {"ok": True, "text": text, "visit": res.get("item"), "message": f"일정을 넣었습니다: {text.split(': ', 1)[1]}. 시작 전에 폰으로 알려 드립니다."}


if __name__ == "__main__":
    print(json.dumps({"offered": offer_new()}, ensure_ascii=False))
