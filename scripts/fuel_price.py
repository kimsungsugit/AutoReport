"""오늘의 유가: 오피넷(한국석유공사) 첫 화면의 "유가추이" 자료(최근 30일 전국 평균, 원/L)를 하루 한 번 읽어 날짜별로 남긴다.

오피넷 첫 화면은 접속 대기(NetFunnel) 때문에 스크립트로 못 읽어서, 첫 화면 그래프가 부르는 공개 자료만 읽는다(키 없음).
유종별 1번씩, 오늘 값이 없을 때만, 실패하면 1시간 뒤 다시. 출장 유류비는 그날(없으면 가장 가까운 앞날) 값을 쓴다.
키를 받은 공식 무료 API(오피넷 오픈 API)로 바꾸려면 _fetch 만 바꾸면 된다.
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parent.parent
CACHE_JSON = REPO_ROOT / "reports" / "trips" / "fuel_price.json"
URL = "https://www.opinet.co.kr/user/main/mainLineChartNewAjax.do"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
FUELS = {"gasoline": ("휘발유", "B027"), "diesel": ("경유", "D047"), "lpg": ("LPG", "K015")}
RETRY_MINUTES = 60


def fuel_name(fuel: str) -> str:
    return FUELS.get(fuel, FUELS["gasoline"])[0]


def parse(text: str) -> dict[str, float]:
    """유가추이 JSON → {"YYYY-MM-DD": 전국 평균 원/L}. 이상한 값은 버린다."""
    out: dict[str, float] = {}
    rows = ((json.loads(text) or {}).get("result") or {}).get("chartData") or []
    for row in rows:
        d, price = str(row.get("STD_DT_FULL") or ""), row.get("PRICE")
        try:
            price = float(price)
        except (TypeError, ValueError):
            continue
        if len(d) == 8 and d.isdigit() and 300 <= price <= 5000:
            out[f"{d[:4]}-{d[4:6]}-{d[6:]}"] = round(price, 2)
    return out


def _fetch(code: str) -> str:
    body = urllib.parse.urlencode({"DIV_CD": "M", "SIDO_CD": "02", "KNOC_PD_CD": code}).encode()
    req = urllib.request.Request(URL, data=body, method="POST", headers={
        "User-Agent": UA, "Accept": "application/json, text/javascript, */*; q=0.01",
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8", "Referer": "https://www.opinet.co.kr/user/main/mainView.do"})
    with urllib.request.urlopen(req, timeout=10) as res:
        return res.read().decode("utf-8", "replace")


def _read() -> dict[str, Any]:
    try:
        data = json.loads(CACHE_JSON.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(data: dict[str, Any]) -> None:
    CACHE_JSON.parent.mkdir(parents=True, exist_ok=True)
    tmp = CACHE_JSON.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(CACHE_JSON)


def refresh(now: datetime | None = None, fetch: Callable[[str], str] | None = None) -> dict[str, Any]:
    """오늘 값이 없으면 읽어 온다. 오늘 값이 아직 없으면 1시간에 한 번만 다시 시도."""
    now = now or datetime.now()
    data = _read()
    days = data.get("days") if isinstance(data.get("days"), dict) else {}
    today = now.date().isoformat()
    if today in days:
        return {"ok": True, "fetched": False}
    last = str(data.get("last_try") or "")
    try:
        recent = bool(last) and now - datetime.fromisoformat(last) < timedelta(minutes=RETRY_MINUTES)
    except ValueError:
        recent = False
    if recent:
        return {"ok": bool(days), "fetched": False, "error": data.get("last_error", "")}
    data["last_try"] = now.isoformat(timespec="seconds")
    errors, got_any = [], False
    for fuel, (_, code) in FUELS.items():
        try:
            series = parse((fetch or _fetch)(code))
        except Exception as exc:
            errors.append(f"{fuel}: {type(exc).__name__}: {exc}"[:120])
            continue
        if not series:
            errors.append(f"{fuel}: 자료 없음")
        for day, price in series.items():
            got_any = True
            days.setdefault(day, {})[fuel] = price
    data["last_error"] = "; ".join(errors)[:300]
    data["days"] = dict(sorted(days.items())[-400:])
    _write(data)
    return {"ok": got_any, "fetched": True, "error": data["last_error"]}


def for_day(day: str = "", fuel: str = "gasoline", now: datetime | None = None, fetch: Callable[[str], str] | None = None) -> dict[str, Any] | None:
    """그날의 전국 평균(원/L). 그날 값이 없으면 그 앞 가장 가까운 날, 그것도 없으면 가장 이른 날 값. 아무것도 없으면 None."""
    fuel = fuel if fuel in FUELS else "gasoline"
    refresh(now, fetch)
    days = _read().get("days") or {}
    day = (day or (now or datetime.now()).date().isoformat())[:10]
    known = sorted(d for d, v in days.items() if isinstance(v, dict) and v.get(fuel))
    if not known:
        return None
    before = [d for d in known if d <= day]
    used = before[-1] if before else known[0]
    return {"price": float(days[used][fuel]), "date": used, "fuel": fuel,
            "source": f"오피넷 {int(used[5:7])}/{int(used[8:10])} 전국 평균 {fuel_name(fuel)}"}


if __name__ == "__main__":
    print(json.dumps({"refresh": refresh(), "today": for_day(date.today().isoformat())}, ensure_ascii=False))
