"""출장 경로 캡처와 유류비.

회사(직출이면 집) → 들르는 곳들(출장지 칸에 "A → B" 로 여럿) → 회사(직퇴면 집) 차 경로를 찾아(포털의 카카오 길찾기, 안 되면 PC 에서 OSM·OSRM)
구간마다 거리·시간·지나가는 주요 도로·IC 를 적고, 지도에 그린 PNG 한 장으로 저장한다. 캡처 전에 lookup 으로 주소 후보를 보여 주고
사람이 고른 좌표(confirmed)로만 경로를 잡는다.
유류비 = 실제 경로 총거리 ÷ 연비(km/L, 기본 7) × 유가(원/L). 회사·집 주소, 연비, 유가 기본값은 reports/trips/settings.json.
저장: reports/trips/<출장 id>.json(기록) + reports/trips/<날짜>_<출장지>.png(캡처). 좌표는 기록에 남기지만 포털에는 올리지 않는다.
그리기는 Pillow 가 있어야 하므로, 지금 Python 에 없으면 Windows 기본 Python 으로 `trip_route.py render <기록 json>` 을 돌린다.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
TRIP_DIR = REPO_ROOT / "reports" / "trips"
SETTINGS_JSON = TRIP_DIR / "settings.json"
TILE_DIR = TRIP_DIR / "tiles"
DEFAULTS = {"origin": "", "home": "", "km_per_l": 7.0, "price_per_l": 0, "fuel": "gasoline", "places": {}}
ROLE_NAME = {"office": "회사", "home": "집"}
UA = "AutoReport-trip-capture/1.0 (personal expense report)"
TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
MAP_W, MAP_H, PAD = 1120, 640, 56


def _sib(name: str):
    module = sys.modules.get(f"scripts.{name}") or sys.modules.get(name)
    if module is not None:
        return module
    import importlib

    return importlib.import_module(f"scripts.{name}" if __package__ == "scripts" else name)


def _read(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def _sib(name: str):
    module = sys.modules.get(f"scripts.{name}") or sys.modules.get(name)
    if module is not None:
        return module
    import importlib

    return importlib.import_module(f"scripts.{name}" if __package__ == "scripts" else name)


def price_for(day: str, fuel_type: str, manual: Any = None) -> tuple[float, str]:
    """유가: 직접 넣은 값 > 오피넷 그날 전국 평균 > 예전에 저장한 기본 유가. 못 찾으면 (0, "")."""
    given = _num(manual, 0.0, 0, 10000)
    if given:
        return given, "직접 입력"
    try:
        auto = _sib("fuel_price").for_day(day, fuel_type)
    except Exception:
        auto = None
    if auto:
        return round(float(auto["price"]), 2), str(auto["source"])
    saved = float(settings().get("price_per_l") or 0)
    return (saved, "저장한 기본 유가") if saved else (0.0, "")


def settings() -> dict[str, Any]:
    return DEFAULTS | {k: v for k, v in _read(SETTINGS_JSON, {}).items() if k in DEFAULTS}


def _alias_key(query: str) -> str:
    return re.sub(r"\s+", " ", str(query or "")).strip().lower()


def remember_places(pairs: list[tuple[str, dict[str, Any]]]) -> None:
    """사람이 "맞아요" 로 고른 주소를 검색어별로 기억한다(최대 60개). 다음 "주소 확인" 때 첫 후보로 나온다."""
    cur = settings()
    places = dict(cur.get("places") or {})
    for query, place in pairs:
        key = _alias_key(query)
        if key and place:
            places.pop(key, None)
            places[key] = {"lat": round(float(place["lat"]), 6), "lon": round(float(place["lon"]), 6), "label": str(place.get("label") or "")[:80]}
    cur["places"] = dict(list(places.items())[-60:])
    _write(SETTINGS_JSON, cur)


def save_settings(**changes: Any) -> dict[str, Any]:
    cur = settings()
    for k, v in changes.items():
        if k in DEFAULTS and v is not None and v != "":
            cur[k] = v
    _write(SETTINGS_JSON, cur)
    return cur


def _num(value: Any, default: float, lo: float, hi: float) -> float:
    try:
        n = float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return default
    return n if lo <= n <= hi else default


STOP_SPLIT = re.compile(r"\s*(?:→|->|⇒|>|,|;|\n)\s*")


def split_stops(text: str) -> list[str]:
    return [x.strip() for x in STOP_SPLIT.split(str(text or "")) if x.strip()][:6]


def major_roads(items: list[tuple[str, float]]) -> list[str]:
    """구간의 (도로 이름, km) 순서에서 주요 도로만: 같은 이름은 합치고, 짧은 길(1 km 또는 4% 미만)은 빼고, 최대 6개. Worker 의 majorRoads 와 같다."""
    merged: list[list[Any]] = []
    for name, km in items:
        name = str(name or "").strip()
        if not name or name == "-":
            continue
        if merged and merged[-1][0] == name:
            merged[-1][1] += km
        else:
            merged.append([name, km])
    total = sum(km for _, km in merged)
    out: list[str] = []
    for name, km in merged:
        if km >= max(1.0, total * 0.04) and name not in out:
            out.append(name)
    return out[:6]


def fuel(km_total: float, km_per_l: float, price_per_l: float) -> dict[str, Any]:
    total = round(km_total, 1)
    liters = total / km_per_l if km_per_l else 0.0
    return {"km_total": total, "liters": round(liters, 2), "cost": int(round(liters * price_per_l)) if price_per_l else None}


def _safe_name(text: str) -> str:
    name = re.sub(r"[^\w가-힣 .-]+", " ", text).strip()
    return re.sub(r"\s+", " ", name)[:40] or "출장"


# --- 경로 찾기 -------------------------------------------------------------------

def _get_json(url: str, timeout: int = 20) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "ko"})
    with urllib.request.urlopen(req, timeout=timeout) as res:
        return json.loads(res.read().decode("utf-8"))


def _osm_place(query: str) -> dict[str, Any] | None:
    hits = _get_json("https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
        {"format": "json", "limit": 1, "countrycodes": "kr", "accept-language": "ko", "q": query}))
    if not hits:
        return None
    h = hits[0]
    return {"lat": float(h["lat"]), "lon": float(h["lon"]), "label": osm_label(str(h.get("display_name") or query)), "via": "osm"}


def osm_label(display_name: str) -> str:
    """OSM 이름(작은 단위부터, 쉼표)을 한국 주소 순서로: "군포시청, 6, 청백리길, 재궁동, 군포시, 경기도, 15829, 대한민국" → "경기도 군포시 재궁동 청백리길 6 군포시청"."""
    parts = [x.strip() for x in display_name.split(",") if x.strip() and x.strip() != "대한민국" and not re.fullmatch(r"\d{5}", x.strip())]
    return " ".join(reversed(parts))[:80]


def _osm_candidates(query: str, limit: int = 3) -> list[dict[str, Any]]:
    hits = _get_json("https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
        {"format": "json", "limit": limit, "countrycodes": "kr", "accept-language": "ko", "q": query}))
    return [{"lat": float(h["lat"]), "lon": float(h["lon"]), "label": osm_label(str(h.get("display_name") or query)), "via": "osm"} for h in hits or []]


def plan_points(to: str, office: str, home: str, direct_out: bool, direct_in: bool) -> list[dict[str, str]]:
    """경로에 들어갈 곳: 출발(회사·직출이면 집) → 출장지들 → 도착(회사·직퇴면 집). name 은 캡처에 쓰는 짧은 이름."""
    start, end = ("home" if direct_out else "office"), ("home" if direct_in else "office")
    addr = {"office": office.strip(), "home": home.strip()}
    pts = [{"role": "start", "kind": start, "name": ROLE_NAME[start], "query": addr[start]}]
    pts += [{"role": "stop", "kind": "stop", "name": x, "query": x} for x in split_stops(to)]
    pts.append({"role": "end", "kind": end, "name": ROLE_NAME[end], "query": addr[end]})
    return pts


LAST_SEARCH: dict[str, str] = {}


def _search(queries: list[str]) -> dict[str, list[dict[str, Any]]]:
    found: dict[str, list[dict[str, Any]]] = {}
    if not queries:
        return found
    try:
        res = _sib("hub_chat").visit_api("places", queries=queries[:8])
    except Exception as exc:
        res = {"ok": False, "error": type(exc).__name__}
    if not res.get("ok"):
        LAST_SEARCH["portal_error"] = str(res.get("error") or "")[:120]
    elif isinstance(res.get("kakao"), dict) and not res["kakao"].get("ok"):
        k = res["kakao"]
        LAST_SEARCH["kakao_error"] = ("카카오 키 없음" if k.get("reason") == "no_key" else f"카카오 {k.get('status', '')} {k.get('error', '')}".strip())[:160]
    for r in res.get("results") or [] if res.get("ok") else []:
        found[str(r.get("query"))] = [c for c in r.get("candidates") or [] if c.get("lat") is not None][:3]
    for q in queries:
        if not found.get(q):
            try:
                found[q] = _osm_candidates(q)
                time.sleep(1.0)
            except Exception:
                found[q] = []
    return found


def shorter(query: str) -> list[str]:
    """근태신청서 사유처럼 "현보 본사 마스터EOL 셋업" 이면 앞 낱말부터 줄여 본다: "현보 본사 마스터EOL", "현보 본사", "현보"."""
    words = query.split()
    return [" ".join(words[:n]) for n in range(len(words) - 1, 0, -1)][:3]


def lookup(points: list[dict[str, str]]) -> dict[str, Any]:
    """곳마다 주소 후보(최대 3)를 찾는다: 포털(카카오) 먼저, 안 되면 PC 에서 OSM. 같은 검색어는 한 번만.
    통째로 못 찾으면 앞 낱말부터 줄여서 찾고, 그때 쓴 말을 matched 로 알려 준다."""
    queries = list(dict.fromkeys(p["query"] for p in points if p.get("query")))
    LAST_SEARCH.clear()
    saved = {q: settings().get("places", {}).get(_alias_key(q)) for q in queries}
    found = _search([q for q in queries if not saved.get(q)])
    retry = {q: shorter(q) for q in queries if not found.get(q)}
    more = _search(list(dict.fromkeys(x for xs in retry.values() for x in xs)))
    matched = {q: q for q in queries if found.get(q)}
    for q, xs in retry.items():
        hit = next((x for x in xs if more.get(x)), "")
        if hit:
            found[q], matched[q] = more[hit], hit
    for q, hit in saved.items():
        if hit:
            found[q], matched[q] = [hit | {"via": "saved", "label": hit["label"] + " (전에 고른 주소)"}], q
    return {"ok": True, "points": [p | {"candidates": found.get(p["query"], []), "matched": matched.get(p["query"], "")} for p in points],
            **{k: v for k, v in LAST_SEARCH.items() if v}}


def _place(x: Any) -> dict[str, Any] | None:
    if isinstance(x, dict) and x.get("lat") is not None and x.get("lon") is not None:
        try:
            return {"lat": float(x["lat"]), "lon": float(x["lon"]), "label": str(x.get("label") or "")[:80], "via": str(x.get("via") or ""),
                    "query": str(x.get("query") or x.get("label") or "")[:120]}
        except (TypeError, ValueError):
            return None
    return None


def _route_direct(points: list[Any]) -> dict[str, Any]:
    places = []
    for i, x in enumerate(points):
        given = _place(x)
        if given:
            places.append(given)
            continue
        hit = _osm_place(str(x))
        if not hit:
            return {"ok": False, "error": f"{'출발지' if i == 0 else '출장지'} \"{x}\"를 찾지 못했습니다"}
        places.append(hit | {"query": str(x)})
        time.sleep(1.0)
    coords = ";".join(f"{p['lon']},{p['lat']}" for p in places)
    data = _get_json(f"https://router.project-osrm.org/route/v1/driving/{coords}?overview=full&geometries=geojson&steps=true")
    routes = data.get("routes") or []
    if not routes:
        return {"ok": False, "error": "차 경로를 찾지 못했습니다"}
    r = routes[0]
    pts = [[round(lat, 5), round(lon, 5)] for lon, lat in (r.get("geometry") or {}).get("coordinates") or []]
    if len(pts) > 600:
        step = (len(pts) - 1) / 599
        pts = [pts[round(i * step)] for i in range(600)]
    legs = [{"from": places[i]["query"], "to": places[i + 1]["query"], "km": round(leg["distance"] / 1000, 1), "minutes": round(leg["duration"] / 60),
             "roads": major_roads([(st.get("name") or st.get("ref") or "", st.get("distance", 0) / 1000) for st in leg.get("steps") or []]), "ics": []}
            for i, leg in enumerate(r.get("legs") or [])]
    return {"ok": True, "from": places[0], "to": places[-1], "places": places, "legs": legs,
            "km": round(r["distance"] / 1000, 1), "minutes": round(r["duration"] / 60), "path": pts, "via": "osrm"}


def find_route(points: list[Any]) -> dict[str, Any]:
    """points: 이름(문자열) 또는 사람이 고른 좌표(dict). 포털(카카오 키가 있는 곳)에 먼저 묻고, 옛 버전이거나 안 되면 PC 에서 OSM·OSRM."""
    names = [p["query"] if isinstance(p, dict) else str(p) for p in points]
    try:
        res = _sib("hub_chat").visit_api("route", points=points, **{"from": names[0], "to": names[-1]})
    except Exception as exc:
        res = {"ok": False, "error": type(exc).__name__}
    if res.get("ok") and res.get("path") and res.get("legs"):
        return res
    if res.get("from") and res.get("to") and "경로" in str(res.get("error", "")):
        return res
    try:
        direct = _route_direct(points)
    except Exception as exc:
        direct = {"ok": False, "error": f"경로를 찾지 못했습니다 ({type(exc).__name__})"}
    if not direct.get("ok") and res.get("error") and "찾지 못했습니다" in str(res.get("error")):
        return res
    return direct


def _px(lat: float, lon: float, z: int) -> tuple[float, float]:
    n = 256 * 2 ** z
    lat = max(min(lat, 85.0), -85.0)
    x = (lon + 180.0) / 360.0 * n
    y = (1 - math.log(math.tan(math.radians(lat)) + 1 / math.cos(math.radians(lat))) / math.pi) / 2 * n
    return x, y


def fit_zoom(points: list[list[float]], width: int = MAP_W, height: int = MAP_H, pad: int = PAD) -> int:
    for z in range(16, 3, -1):
        xs, ys = zip(*(_px(p[0], p[1], z) for p in points))
        if max(xs) - min(xs) <= width - 2 * pad and max(ys) - min(ys) <= height - 2 * pad:
            return z
    return 4


def _tile(z: int, x: int, y: int):
    from PIL import Image

    n = 2 ** z
    x %= n
    if not 0 <= y < n:
        return None
    path = TILE_DIR / str(z) / str(x) / f"{y}.png"
    if not path.exists() or time.time() - path.stat().st_mtime > 30 * 86400:
        try:
            req = urllib.request.Request(TILE_URL.format(z=z, x=x, y=y), headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=15) as res:
                data = res.read()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        except Exception:
            if not path.exists():
                return None
    try:
        return Image.open(path).convert("RGB")
    except Exception:
        return None


def _font(size: int, bold: bool = False):
    from PIL import ImageFont

    names = (["malgunbd.ttf", "NanumGothicBold.ttf", "NotoSansCJK-Bold.ttc", "DejaVuSans-Bold.ttf"] if bold
             else ["malgun.ttf", "NanumGothic.ttf", "NotoSansCJK-Regular.ttc", "DejaVuSans.ttf"])
    dirs = [Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts", Path("/usr/share/fonts/truetype/nanum"),
            Path("/usr/share/fonts/opentype/noto"), Path("/usr/share/fonts/truetype/dejavu")]
    for d in dirs:
        for n in names:
            if (d / n).exists():
                return ImageFont.truetype(str(d / n), size)
    return ImageFont.load_default()


def _same(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return abs(float(a["lat"]) - float(b["lat"])) < 2e-4 and abs(float(a["lon"]) - float(b["lon"])) < 2e-4


def _marker_specs(rec: dict[str, Any]) -> list[tuple[dict[str, Any], tuple[int, int, int], str, str]]:
    """(장소, 색, 동그라미 글자, 이름표) — 출발은 초록, 들른 곳은 번호(주황), 도착은 빨강. 도착이 출발과 같은 곳이면 한 표시로 합친다."""
    places = rec.get("places") or [rec["from"], rec["to"]]
    names = [p.get("name") or p.get("query") or "" for p in rec.get("points") or []] or [p.get("query", "") for p in places]
    names += [""] * (len(places) - len(names))
    out = []
    last = len(places) - 1
    for i, p in enumerate(places):
        name = str(names[i])[:14]
        if i == 0:
            same_end = last > 0 and _same(p, places[last])
            out.append((p, (46, 125, 79), "출", f"출발{'·도착' if same_end else ''} · {name}"))
        elif i == last:
            if not _same(p, places[0]):
                out.append((p, (160, 69, 63), "도", f"도착 · {name}"))
        else:
            out.append((p, (184, 110, 0), str(i), f"{i} · {name}"))
    return out


def stop_line(rec: dict[str, Any]) -> str:
    names = [p.get("name") or p.get("query") or "" for p in rec.get("points") or []]
    if not names:
        names = [str(p.get("query") or "") for p in rec.get("places") or []] or [rec.get("from_query", ""), rec.get("to_query", "")]
        if rec.get("round_trip"):
            names.append(names[0])
    return " → ".join(names)


def render_png(rec: dict[str, Any], out: Path) -> dict[str, Any]:
    from PIL import Image, ImageDraw

    markers = _marker_specs(rec)
    path = rec.get("path") or [[m[0]["lat"], m[0]["lon"]] for m in markers]
    pts = path + [[m[0]["lat"], m[0]["lon"]] for m in markers]
    z = fit_zoom(pts)
    xs, ys = zip(*(_px(p[0], p[1], z) for p in pts))
    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    x0, y0 = cx - MAP_W / 2, cy - MAP_H / 2
    canvas = Image.new("RGB", (MAP_W, MAP_H), (233, 236, 239))
    tiles_ok = 0
    for tx in range(int(x0 // 256), int((x0 + MAP_W) // 256) + 1):
        for ty in range(int(y0 // 256), int((y0 + MAP_H) // 256) + 1):
            img = _tile(z, tx, ty)
            if img is not None:
                canvas.paste(img, (int(tx * 256 - x0), int(ty * 256 - y0)))
                tiles_ok += 1
    draw = ImageDraw.Draw(canvas)
    line = [(_px(p[0], p[1], z)[0] - x0, _px(p[0], p[1], z)[1] - y0) for p in path]
    if len(line) >= 2:
        draw.line(line, fill=(255, 255, 255), width=11, joint="curve")
        draw.line(line, fill=(31, 111, 139), width=6, joint="curve")
    f_dot, f_tag = _font(14, True), _font(14, True)
    for place, color, dot, tag in markers:
        px, py = _px(place["lat"], place["lon"], z)
        px, py = px - x0, py - y0
        draw.ellipse([px - 14, py - 14, px + 14, py + 14], fill=color, outline=(255, 255, 255), width=3)
        w = draw.textlength(dot, font=f_dot)
        draw.text((px - w / 2, py - 9), dot, font=f_dot, fill=(255, 255, 255))
        tw = draw.textlength(tag, font=f_tag)
        lx = min(max(px + 18, 4), MAP_W - tw - 20)
        draw.rounded_rectangle([lx, py - 13, lx + tw + 14, py + 13], radius=6, fill=(255, 255, 255), outline=color, width=2)
        draw.text((lx + 7, py - 9), tag, font=f_tag, fill=color)
    if not tiles_ok:
        draw.text((20, 20), "지도 그림을 불러오지 못했습니다 (경로 선만 표시)", font=_font(15), fill=(93, 106, 122))
    draw.text((MAP_W - 230, MAP_H - 24), "© OpenStreetMap contributors", font=_font(13), fill=(60, 60, 60))

    ink, muted, line_c, soft = (24, 33, 44), (93, 106, 122), (223, 228, 234), (244, 246, 249)
    f_title, f_label, f_val, f_small, f_big = _font(26, True), _font(16), _font(17, True), _font(15), _font(22, True)
    legs = rec.get("legs") or []
    W = MAP_W + 80
    rows_h = 40 + 30 * len(markers) + 24 + 58 * len(legs) + 40 * 4
    H = 92 + MAP_H + 24 + rows_h + 110
    img = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(img)
    d.text((40, 28), "출장 경로 · 유류비 산출", font=f_title, fill=ink)
    d.text((40 + d.textlength("출장 경로 · 유류비 산출", font=f_title) + 18, 37), f"{rec.get('date_label', '')}  {stop_line(rec)}"[:70], font=_font(17), fill=muted)
    img.paste(canvas, (40, 92))
    d.rectangle([40, 92, 40 + MAP_W - 1, 92 + MAP_H - 1], outline=line_c, width=1)
    y = 92 + MAP_H + 24

    def row(label: str, value: str, h: int = 40, sub: str = "") -> None:
        nonlocal y
        d.line([(40, y), (40 + MAP_W, y)], fill=line_c, width=1)
        d.text((52, y + 10), label, font=f_label, fill=muted)
        d.text((190, y + 9), value[:80], font=f_val, fill=ink)
        if sub:
            d.text((190, y + 33), sub[:95], font=f_small, fill=muted)
        y += h

    row("출장일", rec.get("date_label") or rec.get("date", ""))
    d.line([(40, y), (40 + MAP_W, y)], fill=line_c, width=1)
    d.text((52, y + 8), "들른 곳", font=f_label, fill=muted)
    for place, color, dot, tag in markers:
        d.ellipse([190, y + 9, 208, y + 27], fill=color)
        w = d.textlength(dot, font=_font(11, True))
        d.text((199 - w / 2, y + 11), dot, font=_font(11, True), fill=(255, 255, 255))
        d.text((218, y + 7), f"{tag.split(' · ', 1)[-1]}  —  {place.get('label', '')}"[:80], font=f_small, fill=ink)
        y += 30
    y += 24
    for i, leg in enumerate(legs, 1):
        roads = " › ".join(leg.get("roads") or []) or "주요 도로 정보 없음"
        ics = leg.get("ics") or []
        row(f"구간 {i}", f"{leg['from']} → {leg['to']}   {leg['km']:.1f} km" + (f" · 약 {leg['minutes']}분" if leg.get("minutes") else ""), 58,
            roads + (f"   ({', '.join(ics)})" if ics else ""))
    flags = " · ".join(x for x in ("직출" if rec.get("direct_out") else "", "직퇴" if rec.get("direct_in") else "") if x)
    row("총 거리", f"{rec['km_total']:.1f} km" + (f" ({flags})" if flags else " (회사 출발·복귀)" if rec.get("points") else "")
        + (f"   차로 약 {rec['minutes']}분" if rec.get("minutes") else ""))
    row("연비 · 유가", f"{rec['km_per_l']:g} km/L · " + (f"{rec['price_per_l']:,.0f} 원/L" + (f"  ({rec['price_source']})" if rec.get("price_source") else "")
                                                         if rec.get("price_per_l") else "유가를 찾지 못함"))
    row("연료", f"{rec['km_total']:.1f} km ÷ {rec['km_per_l']:g} km/L = {rec['liters']:.2f} L")
    d.line([(40, y), (40 + MAP_W, y)], fill=line_c, width=1)
    cost = f"유류비  {rec['cost']:,} 원" if rec.get("cost") is not None else "유류비  (유가를 찾지 못해 계산하지 못함)"
    calc = f"= {rec['liters']:.2f} L × {rec['price_per_l']:,.0f} 원/L" if rec.get("cost") is not None else ""
    d.rounded_rectangle([40, y + 16, 40 + MAP_W, y + 70], radius=10, fill=(232, 238, 255))
    d.text((60, y + 27), cost, font=f_big, fill=(18, 52, 120))
    d.text((60 + d.textlength(cost, font=f_big) + 16, y + 33), calc, font=f_label, fill=muted)
    via = {"kakao": "카카오내비 추천 경로", "osrm": "OSRM 자동차 경로"}.get(rec.get("via", ""), rec.get("via", ""))
    d.text((40, y + 86), f"경로: {via} · 만든 시각 {rec.get('made_at', '')[:16].replace('T', ' ')} · 킴스 허브", font=_font(13), fill=muted)
    img = img.crop((0, 0, W, min(H, y + 112)))
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "PNG")
    return {"ok": True, "png": str(out), "zoom": z, "tiles": tiles_ok}


def _render(rec_path: Path) -> dict[str, Any]:
    rec = _read(rec_path, {})
    try:
        import PIL  # noqa: F401
        return render_png(rec, Path(rec["png"]))
    except ImportError:
        pass
    win_py = os.environ.get("WIN_PYTHON") or "C:/Users/kss11/AppData/Local/Programs/Python/Python312/python.exe"
    if not Path(win_py).exists():
        return {"ok": False, "error": "지도를 그릴 Pillow 가 없습니다 (pip install pillow)"}
    proc = subprocess.run([win_py, str(Path(__file__).resolve()), "render", str(rec_path)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        return json.loads(proc.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"ok": False, "error": (proc.stderr or proc.stdout or "그리기 실패")[-200:]}


# --- 기록 ------------------------------------------------------------------------

def record_path(trip_id: str) -> Path:
    return TRIP_DIR / f"{re.sub(r'[^0-9A-Za-z_-]', '', trip_id)[:40] or 'trip'}.json"


def get(trip_id: str) -> dict[str, Any] | None:
    rec = _read(record_path(trip_id), None)
    return rec if isinstance(rec, dict) and rec.get("id") else None


def png_for(trip_id: str) -> Path | None:
    rec = get(trip_id)
    path = Path(rec.get("png", "")) if rec else None
    if not path or not path.is_file() or TRIP_DIR.resolve() not in path.resolve().parents:
        return None
    return path


def summary(rec: dict[str, Any] | None) -> dict[str, Any] | None:
    if not rec:
        return None
    return {k: rec.get(k) for k in ("to_query", "office", "home", "direct_out", "direct_in", "km", "km_total", "minutes", "km_per_l", "price_per_l",
                                    "price_source", "fuel", "liters", "cost", "via", "made_at")} \
        | {"png_name": Path(rec.get("png", "")).name, "stops": stop_line(rec),
           "places": [{"name": pt.get("name", ""), "label": pl.get("label", "")} for pt, pl in zip(rec.get("points") or [], rec.get("places") or [])],
           "legs": [{k: leg.get(k) for k in ("from", "to", "km", "minutes", "roads", "ics")} for leg in rec.get("legs") or []]}


def _point_key(points: list[Any]) -> list[Any]:
    return [[round(float(p["lat"]), 5), round(float(p["lon"]), 5)] if isinstance(p, dict) else str(p) for p in points]


def make(trip_id: str, to: str, office: str = "", home: str = "", trip_date: str = "", direct_out: bool = False, direct_in: bool = False,
         km_per_l: Any = None, price_per_l: Any = None, keep_default: bool = False, confirmed: list[dict[str, Any]] | None = None,
         route: dict[str, Any] | None = None, fuel_type: str = "") -> dict[str, Any]:
    s = settings()
    fuel_type = fuel_type if fuel_type in ("gasoline", "diesel", "lpg") else s.get("fuel") or "gasoline"
    office, home = (office or s["origin"] or "").strip(), (home or s["home"] or "").strip()
    stops = split_stops(to)
    if not stops:
        return {"ok": False, "error": "출장지를 적어 주세요"}
    if not office and not (direct_out and direct_in):
        return {"ok": False, "error": "회사 주소를 적어 주세요 (한 번 적으면 다음부터 기본값이 됩니다)"}
    if not home and (direct_out or direct_in):
        return {"ok": False, "error": "직출·직퇴는 집 주소가 있어야 합니다"}
    points = plan_points(to, office, home, direct_out, direct_in)
    given = [_place(c) for c in confirmed or []]
    if any(given):
        remember_places([(p["query"], g | {"label": g["label"].replace(" (전에 고른 주소)", "")}) for p, g in zip(points, given) if g])
    use: list[Any] = [g | {"query": p["query"]} if g else p["query"] for g, p in zip(given + [None] * len(points), points)]
    to = " → ".join(stops)
    kpl = _num(km_per_l, float(s["km_per_l"]), 1, 50)
    old = get(trip_id)
    if route is None and old and old.get("point_key") and old.get("legs"):
        same = old["point_key"] == _point_key(use) or (not confirmed and [x["query"] for x in old.get("points") or []] == [p["query"] for p in points])
        if same:
            route = {"ok": True, **{k: old[k] for k in ("from", "to", "places", "legs", "path", "km", "minutes", "via") if k in old}}
            use = [p for p in old["places"]]
    route = route or find_route(use)
    if not route.get("ok"):
        return {"ok": False, "error": route.get("error") or "경로를 찾지 못했습니다"}
    day = (trip_date or date.today().isoformat())[:10]
    price, price_source = price_for(day, fuel_type, price_per_l)
    try:
        label = day + " (" + "월화수목금토일"[datetime.strptime(day, "%Y-%m-%d").weekday()] + ")"
    except ValueError:
        label = day
    places = route.get("places") or [route["from"], route["to"]]
    rec = {"id": trip_id, "date": day, "date_label": label, "to_query": to, "office": office, "home": home,
           "direct_out": bool(direct_out), "direct_in": bool(direct_in), "points": points, "point_key": _point_key(places),
           "from": route["from"], "to": route["to"], "places": places,
           "legs": route.get("legs") or [{"from": points[0]["name"], "to": points[-1]["name"], "km": float(route["km"]), "minutes": route.get("minutes"), "roads": [], "ics": []}],
           "path": route.get("path") or [], "km": float(route["km"]), "minutes": route.get("minutes"), "via": route.get("via", ""),
           "km_per_l": kpl, "price_per_l": price, "price_source": price_source, "fuel": fuel_type, "made_at": datetime.now().isoformat(timespec="seconds")}
    for i, leg in enumerate(rec["legs"]):
        if i + 1 < len(points):
            leg["from"], leg["to"] = points[i]["name"], points[i + 1]["name"]
    rec |= fuel(rec["km"], kpl, price)
    rec["png"] = str(TRIP_DIR / f"{day}_{_safe_name(stops[0] if len(stops) == 1 else stops[0] + ' 외 ' + str(len(stops) - 1) + '곳')}.png")
    if old and old.get("png") and old["png"] != rec["png"] and Path(old["png"]).exists():
        try:
            Path(old["png"]).unlink()
        except OSError:
            pass
    _write(record_path(trip_id), rec)
    drawn = _render(record_path(trip_id))
    rec["drawn"] = bool(drawn.get("ok"))
    _write(record_path(trip_id), rec)
    save_settings(origin=office or None, home=home or None, fuel=fuel_type, **({"km_per_l": kpl} if keep_default else {}))
    out = {"ok": True, "trip": summary(rec)}
    if not drawn.get("ok"):
        out["warning"] = "계산은 저장했지만 캡처 그림을 만들지 못했습니다: " + str(drawn.get("error", ""))[:120]
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="출장 경로 캡처와 유류비")
    sub = parser.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("render")
    r.add_argument("record")
    m = sub.add_parser("make")
    m.add_argument("id")
    m.add_argument("to")
    m.add_argument("--office", default="")
    m.add_argument("--home", default="")
    m.add_argument("--date", default="")
    m.add_argument("--direct-out", action="store_true")
    m.add_argument("--direct-in", action="store_true")
    m.add_argument("--km-per-l", default=None)
    m.add_argument("--price", default=None)
    m.add_argument("--fuel", default="", choices=["", "gasoline", "diesel", "lpg"])
    args = parser.parse_args(argv)
    if args.cmd == "render":
        print(json.dumps(_render(Path(args.record)), ensure_ascii=False))
        return 0
    print(json.dumps(make(args.id, args.to, args.office, args.home, args.date, args.direct_out, args.direct_in, args.km_per_l, args.price, fuel_type=args.fuel), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
