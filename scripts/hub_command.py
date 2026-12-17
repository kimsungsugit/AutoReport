"""킴스 허브 명령 칸 해석기 (LLM 없이 규칙으로).

"다음 주 화요일 오후 반차, 사유 병원", "12/15~17 부산 출장, 고객사 점검", "연차 몇 개 남았어" 같은 문장을
근태 기입 요청(leave/trip) 또는 조회(query_leave/query_today)로 바꾼다. 해석이 안 되면 action=unknown.
"""
from __future__ import annotations

import json
import os
import re
from datetime import date, timedelta
from typing import Any

WEEKDAYS = "월화수목금토일"
DEFAULT_SLOTS = {
    "annual": ("08:30", "17:40"), "trip": ("08:30", "17:40"),
    "half_am": ("08:30", "12:40"), "half_pm": ("13:30", "17:40"),
    "quarter_am": ("08:30", "10:30"), "quarter_pm": ("15:40", "17:40"),
}
FORM_LABELS = {"annual": "연차", "half_am": "반차(오전)", "half_pm": "반차(오후)", "quarter_am": "반반차(오전)",
               "quarter_pm": "반반차(오후)", "trip": "출장(외근)"}
TITLE_TAGS = {"annual": "연차", "half_am": "반차", "half_pm": "반차", "quarter_am": "반반차", "quarter_pm": "반반차(오후)", "trip": "출장"}
LABELS = {"annual": "연차", "half_am": "오전 반차", "half_pm": "오후 반차", "quarter_am": "오전 반반차",
          "quarter_pm": "오후 반반차", "trip": "출장"}


def slot_times() -> dict[str, tuple[str, str]]:
    slots = dict(DEFAULT_SLOTS)
    try:
        custom = json.loads(os.environ.get("LEAVE_SLOT_TIMES", "") or "{}")
        for key, value in custom.items():
            if key in slots and isinstance(value, list) and len(value) == 2:
                slots[key] = (str(value[0]), str(value[1]))
    except (ValueError, AttributeError):
        pass
    return slots


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _near_year(month: int, day: int, today: date) -> date | None:
    found = _safe_date(today.year, month, day)
    if found and found < today - timedelta(days=60):
        found = _safe_date(today.year + 1, month, day)
    return found


def parse_dates(text: str, today: date) -> tuple[date | None, date | None]:
    t = text.replace(" ", "")
    m = re.search(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})(?:(?:~|-|부터)(?:(\d{4})[-./])?(?:(\d{1,2})[-./])?(\d{1,2})(?:일)?(?:까지)?)?", t)
    if m:
        start = _safe_date(int(m[1]), int(m[2]), int(m[3]))
        end = _safe_date(int(m[4] or m[1]), int(m[5] or m[2]), int(m[6])) if m[6] else None
        return start, end
    m = re.search(r"(\d{1,2})(?:월|/|\.)(\d{1,2})일?(?:(?:~|-|부터)(?:(\d{1,2})(?:월|/|\.))?(\d{1,2})일?(?:까지)?)?", t)
    if m:
        start = _near_year(int(m[1]), int(m[2]), today)
        end = None
        if m[4] and start:
            end = _safe_date(start.year, int(m[3] or m[1]), int(m[4]))
            if end and end < start:
                end = _safe_date(start.year + 1, end.month, end.day)
        return start, end
    for word, offset in (("모레", 2), ("내일", 1), ("오늘", 0)):
        if word in t:
            return today + timedelta(days=offset), None
    m = re.search(r"(다다음주|다음주|담주|이번주|금주)?([월화수목금토일])요일", t)
    if m:
        target = WEEKDAYS.index(m[2])
        monday = today - timedelta(days=today.weekday())
        weeks = {"다음주": 1, "담주": 1, "다다음주": 2, "이번주": 0, "금주": 0}.get(m[1] or "", None)
        if weeks is None:
            found = today + timedelta(days=(target - today.weekday()) % 7 or 7)
        else:
            found = monday + timedelta(days=7 * weeks + target)
        return found, None
    return None, None


def detect_kind(text: str) -> str:
    t = text.replace(" ", "")
    pm = "오후" in t
    if "반반차" in t:
        return "quarter_pm" if pm else "quarter_am"
    if "반차" in t:
        return "half_pm" if pm else "half_am"
    if "출장" in t:
        return "trip"
    if "연차" in t or "휴가" in t:
        return "annual"
    return ""


def _reason(text: str) -> str:
    m = re.search(r"(?:사유|이유|목적)\s*[:은는]?\s*(.+)$", text)
    if m:
        return m.group(1).strip(" ,.")[:100]
    parts = [p.strip() for p in re.split(r"[,，]", text) if p.strip()]
    return parts[-1][:100] if len(parts) > 1 else ""


def _place(text: str) -> str:
    m = re.search(r"([가-힣A-Za-z0-9]+?)\s*(?:으로|로|에)?\s*출장", text)
    if not m:
        return ""
    word = m.group(1)
    if re.fullmatch(r"\d+일?|오늘|내일|모레|[월화수목금토일]요일|주|까지", word):
        return ""
    return word[:40]


def default_approvers() -> list[str]:
    """결재자를 말하지 않았을 때 넣는 결재자 (기본 1차 남주영). .env LEAVE_DEFAULT_APPROVERS="이름, 이름" 으로 바꾼다."""
    raw = os.environ.get("LEAVE_DEFAULT_APPROVERS")
    names = [n.strip() for n in (raw if raw is not None else "남주영").split(",") if n.strip()]
    return names[:2]


GRADES = ("부사장", "본부장", "센터장", "연구소장", "상무", "전무", "이사", "부장", "차장", "과장", "대리", "주임", "사원", "책임", "선임",
          "수석", "팀장", "소장", "실장", "대표", "사장", "연구원", "매니저")
_NOT_NAMES = {"결재", "결재자", "결재라인", "결재선", "결재권자", "순서", "순서로", "차례", "차례로", "먼저", "다음", "그리고", "해줘", "해주세요",
              "넣어", "넣어줘", "넣어주세요", "부탁", "부탁해", "지정", "지정해줘", "으로", "에게", "님께", "올려", "올려줘", "합니다", "입니다"}
_PARTICLES = ("으로", "께서", "에게", "이랑", "하고", "이고", "로", "님", "께", "랑", "와", "과", "은", "는", "이", "가")
_TAIL_RE = re.compile(r"(?:님|께서|께|에게|으로|로|이랑|랑|하고|이고|과|와|은|는|이|가)*")


def _bare(token: str) -> str:
    """조사·'님'을 뗀다. 세 글자 이하로는 줄이지 않는다(지은, 하은 같은 이름 보호)."""
    for _ in range(2):
        for suffix in _PARTICLES:
            if token.endswith(suffix) and len(token) - len(suffix) >= 3:
                token = token[: -len(suffix)]
                break
    return token


def _grade(token: str) -> str:
    for g in sorted(GRADES, key=len, reverse=True):
        if token.startswith(g) and _TAIL_RE.fullmatch(token[len(g):]):
            return g
    return ""


def _person(token: str) -> str:
    word = _bare(token)
    return word if 2 <= len(word) <= 4 and word not in _NOT_NAMES and not _grade(word) else ""


def parse_approvers(text: str) -> tuple[list[str], str]:
    """"1차 홍길동 2차 김철수", "결재 홍길동, 김철수 책임" → (["홍길동", "김철수 책임"], 결재자 부분을 뺀 글)."""
    grade = "|".join(GRADES)
    ordinal: dict[int, str] = {}
    spans: list[tuple[int, int]] = []
    for m in re.finditer(r"([12])\s*차\s*(?:결재자|결재권자|결재)?\s*[:：은는]?\s*([가-힣]{2,6})(?:\s*(" + grade + r"))?", text):
        name = _person(m.group(2))
        if name:
            ordinal.setdefault(int(m.group(1)), name + (f" {m.group(3)}" if m.group(3) else ""))
            spans.append(m.span())
    if ordinal:
        names = [ordinal[k] for k in sorted(ordinal)][:2]
    else:
        names = []
        m = re.search(r"결재(?:자|라인|선|권자)?(?:는|은)?\s*[:：]?\s*", text)
        if m:
            tail = text[m.end():]
            cut = re.search(r"(사유|이유|목적)", tail)
            segment = tail[: cut.start()] if cut else tail
            for token in re.findall(r"[가-힣]{2,6}", segment):
                if _grade(token):
                    if names and " " not in names[-1]:
                        names[-1] += f" {_grade(token)}"
                    continue
                name = _person(token)
                if name and len(names) < 2:
                    names.append(name)
            if names:
                spans.append((m.start(), m.end() + len(segment)))
    rest = text
    for start, end in sorted(spans, reverse=True):
        rest = rest[:start] + " " + rest[end:]
    return names, re.sub(r"\s*,\s*(,\s*)+", ", ", rest).strip(" ,")


def parse_command(text: str, today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    raw = str(text or "").strip()[:300]
    compact = raw.replace(" ", "")
    if not raw:
        return {"action": "unknown", "message": "명령을 입력하세요"}
    if re.search(r"(남은|남았|몇\s*개|몇\s*일|얼마나).*(연차|휴가)|(연차|휴가).*(남은|남았|몇|현황|사용)", raw):
        return {"action": "query_leave", "message": "올해 연차 현황"}
    if re.search(r"(오늘|이번주|금주).*(할일|할\s*일|마감|작업)", compact):
        return {"action": "query_today", "message": "할 일 보기", "scope": "week" if "주" in compact else "today"}
    approvers, raw = parse_approvers(raw)
    kind = detect_kind(raw)
    if not kind:
        return {"action": "unknown", "message": "연차, 반차, 반반차, 출장 중 무엇인지 알아듣지 못했습니다"}
    start, end = parse_dates(raw, today)
    if not start:
        return {"action": "unknown", "kind": kind, "message": "날짜를 알아듣지 못했습니다. 예: 12월 22일, 다음 주 화요일"}
    end = end or start
    if end < start:
        return {"action": "unknown", "kind": kind, "message": "끝나는 날이 시작일보다 빠릅니다"}
    if kind != "annual" and kind != "trip":
        end = start
    begin_time, end_time = slot_times()[kind]
    direct_out = kind == "trip" and bool(re.search(r"직출", raw))
    direct_in = kind == "trip" and bool(re.search(r"직퇴", raw))
    if direct_out or direct_in:
        raw = re.sub(r"\s*,?\s*직출\s*(?:하고|후|,|·|및|/)?\s*", " ", raw)
        raw = re.sub(r"\s*,?\s*직퇴\s*", " ", raw).strip()
    reason = _reason(raw)
    place = _place(raw) if kind == "trip" else ""
    if reason and place and reason.startswith(place):
        reason = ""
    days = f"{start.month}월 {start.day}일({WEEKDAYS[start.weekday()]})"
    if end != start:
        days += f" ~ {end.month}월 {end.day}일({WEEKDAYS[end.weekday()]})"
    summary = f"{days} {LABELS[kind]}" + (f" {begin_time}~{end_time}" if begin_time and kind != "annual" else "")
    if place:
        summary += f", 장소 {place}"
    if direct_out or direct_in:
        summary += ", " + " · ".join(x for x in ("직출" if direct_out else "", "직퇴" if direct_in else "") if x)
    if reason:
        summary += f", {'목적' if kind == 'trip' else '사유'} {reason}"
    approvers_default = not approvers
    if approvers_default:
        approvers = default_approvers()
    if approvers:
        summary += ", 결재 " + " → ".join(approvers) + (" (기본)" if approvers_default else "")
    warnings = []
    if start.weekday() >= 5 or end.weekday() >= 5:
        warnings.append("주말이 들어 있습니다")
    try:
        from kr_holidays import holiday_name
    except ImportError:
        from scripts.kr_holidays import holiday_name
    named = [f"{d.month}/{d.day} {holiday_name(d)}" for d in (start + timedelta(days=n) for n in range((end - start).days + 1)) if holiday_name(d)]
    if named:
        warnings.append("공휴일 포함: " + ", ".join(named[:3]))
    if start < today:
        warnings.append("지난 날짜입니다")
    return {"action": "trip" if kind == "trip" else "leave", "kind": kind, "label": LABELS[kind],
            "form_label": FORM_LABELS[kind], "title_tag": TITLE_TAGS[kind],
            "start": start.isoformat(), "end": end.isoformat(), "start_time": begin_time, "end_time": end_time,
            "reason": reason, "place": place, "direct_out": direct_out, "direct_in": direct_in, "approvers": approvers, "approvers_default": approvers_default,
            "message": summary, "warnings": warnings}
