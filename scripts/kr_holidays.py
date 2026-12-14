"""한국 공휴일과 근무일 판단 (근태 예약 기입용).

기본값은 우주항공청 2027년 월력요항 기준(2026년 법 개정으로 노동절·제헌절 포함)이다.
회사 휴무일이나 바뀐 날은 reports/holidays.json 에 {"2027-03-02": "회사 창립일"} 처럼 더하고,
{"2027-05-03": null} 처럼 null 로 빼면 된다.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
OVERRIDE_JSON = REPO_ROOT / "reports" / "holidays.json"
DEFAULT_HOLIDAYS = {
    "2026-12-25": "성탄절",
    "2027-01-01": "신정", "2027-02-06": "설날 연휴", "2027-02-07": "설날", "2027-02-08": "설날 연휴", "2027-02-09": "대체공휴일(설날)",
    "2027-03-01": "삼일절", "2027-05-01": "노동절", "2027-05-03": "대체공휴일(노동절)", "2027-05-05": "어린이날",
    "2027-05-13": "부처님오신날", "2027-06-06": "현충일", "2027-07-17": "제헌절", "2027-07-19": "대체공휴일(제헌절)",
    "2027-08-15": "광복절", "2027-08-16": "대체공휴일(광복절)", "2027-09-14": "추석 연휴", "2027-09-15": "추석",
    "2027-09-16": "추석 연휴", "2027-10-03": "개천절", "2027-10-04": "대체공휴일(개천절)", "2027-10-09": "한글날",
    "2027-10-11": "대체공휴일(한글날)", "2027-12-25": "성탄절", "2027-12-27": "대체공휴일(성탄절)",
}


def holidays() -> dict[str, str]:
    table = dict(DEFAULT_HOLIDAYS)
    try:
        for day, name in json.loads(OVERRIDE_JSON.read_text(encoding="utf-8")).items():
            if name is None:
                table.pop(day, None)
            else:
                table[day] = str(name)
    except (OSError, ValueError, AttributeError):
        pass
    return table


def holiday_name(day: date) -> str:
    return holidays().get(day.isoformat(), "")


def is_business_day(day: date) -> bool:
    return day.weekday() < 5 and not holiday_name(day)


def next_business_day(day: date) -> date:
    probe = day + timedelta(days=1)
    while not is_business_day(probe):
        probe += timedelta(days=1)
    return probe


def filing_time(now: datetime | None = None, *, start_hour: int = 8, end_hour: int = 19, run_at: str = "08:40") -> datetime:
    """근태 기입을 실행할 시각: 근무일 근무 시간이면 지금, 아니면 다음 근무일 아침."""
    now = (now or datetime.now()).replace(microsecond=0)
    if is_business_day(now.date()) and start_hour <= now.hour < end_hour:
        return now
    day = now.date() if is_business_day(now.date()) and now.hour < start_hour else next_business_day(now.date())
    hour, minute = (int(x) for x in run_at.split(":"))
    return datetime(day.year, day.month, day.day, hour, minute)
