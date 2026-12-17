import json

import pytest

from scripts import fuel_price, trip_route

A = {"lat": 37.36, "lon": 126.93, "label": "경기 군포시 공단로 (현보)", "query": "군포 공단로 1"}
B = {"lat": 37.20, "lon": 127.09, "label": "경기 화성시 동탄대로 (그린코어)", "query": "그린코어"}
H = {"lat": 37.30, "lon": 126.85, "label": "경기 안산시 상록구 (집)", "query": "안산 집 주소"}
LEG1 = {"from": "x", "to": "y", "km": 31.4, "minutes": 38, "roads": ["영동고속도로", "서해안고속도로", "동탄대로"], "ics": ["군포IC", "안산JC"]}
LEG2 = {"from": "y", "to": "x", "km": 31.4, "minutes": 38, "roads": ["동탄대로", "영동고속도로"], "ics": []}
ROUTE = {"ok": True, "from": A, "to": A, "places": [A, B, A], "km": 62.8, "minutes": 76, "via": "kakao", "legs": [LEG1, LEG2],
         "path": [[37.36, 126.93], [37.30, 127.0], [37.20, 127.09], [37.30, 127.0], [37.36, 126.93]]}


@pytest.fixture
def trips(tmp_path, monkeypatch):
    monkeypatch.setattr(trip_route, "TRIP_DIR", tmp_path / "trips")
    monkeypatch.setattr(trip_route, "TILE_DIR", tmp_path / "trips" / "tiles")
    monkeypatch.setattr(trip_route, "SETTINGS_JSON", tmp_path / "trips" / "settings.json")
    monkeypatch.setattr(trip_route, "_tile", lambda z, x, y: None)
    monkeypatch.setattr(fuel_price, "CACHE_JSON", tmp_path / "trips" / "fuel_price.json")
    monkeypatch.setattr(fuel_price, "_fetch", lambda code: (_ for _ in ()).throw(OSError("offline in tests")))
    return tmp_path / "trips"


def test_fuel_and_parsing():
    assert trip_route.fuel(62.8, 7, 1650) == {"km_total": 62.8, "liters": 8.97, "cost": 14803}
    assert trip_route.fuel(35, 7, 0) == {"km_total": 35, "liters": 5.0, "cost": None}
    assert trip_route.settings()["km_per_l"] == 7.0
    assert trip_route.split_stops("그린코어 화성 → 모비스, 현대차 남양\n") == ["그린코어 화성", "모비스", "현대차 남양"]
    assert trip_route.major_roads([("공단로", 0.8), ("영동고속도로", 12), ("영동고속도로", 3), ("", 1), ("서해안고속도로", 10), ("영동고속도로", 4)]) == ["영동고속도로", "서해안고속도로"]
    assert trip_route.osm_label("군포시청, 6, 청백리길, 재궁동, 군포시, 경기도, 15829, 대한민국") == "경기도 군포시 재궁동 청백리길 6 군포시청"


def test_plan_points_direct_out_in():
    base = trip_route.plan_points("그린코어 → 모비스", "회사주소", "집주소", False, False)
    assert [(p["role"], p["name"], p["query"]) for p in base] == [("start", "회사", "회사주소"), ("stop", "그린코어", "그린코어"), ("stop", "모비스", "모비스"), ("end", "회사", "회사주소")]
    both = trip_route.plan_points("그린코어", "회사주소", "집주소", True, True)
    assert [p["query"] for p in both] == ["집주소", "그린코어", "집주소"]
    assert [p["name"] for p in trip_route.plan_points("그린코어", "회사주소", "집주소", False, True)] == ["회사", "그린코어", "집"]


def test_lookup_uses_portal_then_osm(monkeypatch):
    class Chat:
        @staticmethod
        def visit_api(action, **kw):
            assert action == "places" and kw["queries"] == ["회사주소", "그린코어"]
            return {"ok": True, "results": [{"query": "회사주소", "candidates": [A]}, {"query": "그린코어", "candidates": []}]}
    real = trip_route._sib
    monkeypatch.setattr(trip_route, "_sib", lambda name: Chat if name == "hub_chat" else real(name))
    monkeypatch.setattr(trip_route, "_osm_candidates", lambda q, limit=3: [B] if q == "그린코어" else [])
    monkeypatch.setattr(trip_route.time, "sleep", lambda s: None)
    res = trip_route.lookup(trip_route.plan_points("그린코어", "회사주소", "", False, False))
    assert [len(p["candidates"]) for p in res["points"]] == [1, 1, 1] and res["points"][1]["candidates"][0]["label"].startswith("경기 화성시")


def test_make_with_confirmed_places_and_defaults(trips, monkeypatch):
    seen = []
    monkeypatch.setattr(trip_route, "find_route", lambda pts: seen.append(pts) or dict(ROUTE))
    res = trip_route.make("2401", "그린코어", "군포 공단로 1", "", "2026-12-17", False, False, "", "1,650", confirmed=[A, B, A])
    assert res["ok"] and res["trip"]["cost"] == 14803 and "warning" not in res
    assert seen[0][1]["lat"] == 37.20 and seen[0][1]["query"] == "그린코어"
    t = res["trip"]
    assert t["stops"] == "회사 → 그린코어 → 회사" and t["legs"][0]["from"] == "회사" and t["legs"][0]["to"] == "그린코어" and t["places"][1]["label"].startswith("경기 화성시")
    assert (trips / "2026-12-17_그린코어.png").stat().st_size > 10000 and trip_route.png_for("2401") and trip_route.png_for("없음") is None
    s = trip_route.settings()
    assert s["origin"] == "군포 공단로 1" and s["price_per_l"] == 0 and s["fuel"] == "gasoline" and s["km_per_l"] == 7.0
    assert t["price_source"] == "직접 입력" and t["price_per_l"] == 1650

    monkeypatch.setattr(trip_route, "find_route", lambda pts: (_ for _ in ()).throw(AssertionError("같은 곳이면 다시 찾지 않는다")))
    res = trip_route.make("2401", "그린코어", "", "", "2026-12-17", False, False, "10", "1700")
    assert res["trip"]["cost"] == round(62.8 / 10 * 1700) and trip_route.settings()["km_per_l"] == 7.0
    trip_route.make("2401", "그린코어", "", "", "2026-12-17", False, False, "8.5", "", keep_default=True)
    assert trip_route.settings()["km_per_l"] == 8.5


def test_make_direct_needs_home_and_marks(trips, monkeypatch):
    assert "집 주소" in trip_route.make("5", "그린코어", "회사", "", "", True, False)["error"]
    assert "출장지" in trip_route.make("5", "", "회사")["error"]
    assert "회사 주소" in trip_route.make("5", "그린코어")["error"]
    route = dict(ROUTE, places=[H, B, A], to=A)
    monkeypatch.setattr(trip_route, "find_route", lambda pts: route)
    res = trip_route.make("5", "그린코어", "회사", "안산 집 주소", "2026-12-17", True, False, "7", "1650")
    t = res["trip"]
    assert t["direct_out"] and not t["direct_in"] and t["stops"] == "집 → 그린코어 → 회사" and trip_route.settings()["home"] == "안산 집 주소"
    rec = trip_route.get("5")
    assert [m[3] for m in trip_route._marker_specs(rec)] == ["출발 · 집", "1 · 그린코어", "도착 · 회사"]
    rec2 = trip_route.get("2401") or dict(rec, places=[A, B, A], points=trip_route.plan_points("그린코어", "x", "", False, False))
    assert [m[3] for m in trip_route._marker_specs(rec2)][0] == "출발·도착 · 회사"


def test_find_route_falls_back_to_pc(monkeypatch):
    class Chat:
        @staticmethod
        def visit_api(action, **kw):
            assert action == "route" and kw["points"][1] == "그린코어"
            return {"ok": False, "error": "폰 포털 오류 (400)"}
    real = trip_route._sib
    monkeypatch.setattr(trip_route, "_sib", lambda name: Chat if name == "hub_chat" else real(name))
    monkeypatch.setattr(trip_route, "_route_direct", lambda pts: dict(ROUTE, via="osrm"))
    assert trip_route.find_route(["회사", "그린코어", "회사"])["via"] == "osrm"
    Chat.visit_api = staticmethod(lambda action, **kw: dict(ROUTE))
    assert trip_route.find_route(["회사", "그린코어", "회사"])["via"] == "kakao"


def test_fit_zoom_shrinks_for_long_routes():
    near = trip_route.fit_zoom([[37.36, 126.93], [37.35, 126.95]])
    far = trip_route.fit_zoom([[37.36, 126.93], [35.10, 129.04]])
    assert 13 <= near <= 16 and far < near


def test_leave_view_carries_route(trips, monkeypatch):
    from scripts import app_data
    monkeypatch.setattr(trip_route, "find_route", lambda pts: dict(ROUTE))
    trip_route.make("777", "그린코어", "회사", "", "2026-12-17", False, False, "", "1650")

    class Ledger:
        @staticmethod
        def summary(year=None):
            return {"year": 2026, "items": [{"doc_id": "777", "kind": "trip", "label": "출장", "date": "2026-12-17"}]}
    real = app_data._sib
    monkeypatch.setattr(app_data, "_sib", lambda name: Ledger if name == "leave_ledger" else real(name))
    view = app_data.leave_view(2026)
    assert view["items"][0]["route"]["cost"] == 14803 and '"lat"' not in json.dumps(view["items"][0]["route"])
    assert view["trip_defaults"]["origin"] == "회사"


def test_lookup_shortens_reason_text(monkeypatch):
    asked = []

    class Chat:
        @staticmethod
        def visit_api(action, **kw):
            asked.append(kw["queries"])
            return {"ok": True, "results": [{"query": q, "candidates": [B] if q == "현보 본사" else []} for q in kw["queries"]]}
    real = trip_route._sib
    monkeypatch.setattr(trip_route, "_sib", lambda name: Chat if name == "hub_chat" else real(name))
    monkeypatch.setattr(trip_route, "_osm_candidates", lambda q, limit=3: [])
    monkeypatch.setattr(trip_route.time, "sleep", lambda s: None)
    assert trip_route.shorter("현보 본사 마스터EOL 셋업") == ["현보 본사 마스터EOL", "현보 본사", "현보"]
    res = trip_route.lookup([{"role": "stop", "kind": "stop", "name": "현보 본사 마스터EOL 셋업", "query": "현보 본사 마스터EOL 셋업"}])
    pt = res["points"][0]
    assert pt["matched"] == "현보 본사" and pt["candidates"] == [B] and asked[1] == ["현보 본사 마스터EOL", "현보 본사", "현보"]


def test_confirmed_places_are_remembered(trips, monkeypatch):
    monkeypatch.setattr(trip_route, "find_route", lambda pts: dict(ROUTE))
    trip_route.make("8", "현보", "회사", "", "2026-12-16", False, False, "", "", confirmed=[A, dict(B, label="충남 천안시 동남구 수신로 149 (현보)"), A])
    searched = []
    monkeypatch.setattr(trip_route, "_search", lambda qs: searched.append(qs) or {q: [] for q in qs})
    res = trip_route.lookup(trip_route.plan_points("현보", "회사", "", False, False))
    stop = res["points"][1]
    assert stop["candidates"][0]["via"] == "saved" and stop["candidates"][0]["label"].startswith("충남 천안시") and all(not q for q in searched)
