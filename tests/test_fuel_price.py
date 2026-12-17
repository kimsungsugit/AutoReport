import json
from datetime import datetime

import pytest

from scripts import fuel_price, trip_route

PRICES = {"B027": [("20261215", 1833.0), ("20261216", 1827.0)], "D047": [("20261215", 1824.0), ("20261216", 1819.0)], "K015": [("20261216", 1178.0)]}


def chart(code):
    return json.dumps({"result": {"chartData": [{"PRICE_SIDO": p - 5, "STD_DT_FULL": d, "PRICE": p, "STD_DT": d[4:6] + "." + d[6:]} for d, p in PRICES[code]]}})


@pytest.fixture()
def cache(tmp_path, monkeypatch):
    monkeypatch.setattr(fuel_price, "CACHE_JSON", tmp_path / "fuel_price.json")
    monkeypatch.setattr(trip_route, "SETTINGS_JSON", tmp_path / "settings.json")
    return tmp_path


def test_parse_reads_daily_national_average():
    assert fuel_price.parse(chart("B027")) == {"2026-12-15": 1833.0, "2026-12-16": 1827.0}
    assert fuel_price.parse('{"result":{"chartData":[{"STD_DT_FULL":"20261216","PRICE":"점검"}]}}') == {}
    assert fuel_price.parse('{"result":{}}') == {}


def test_fetches_once_a_day_and_retries_hourly(cache):
    calls = []
    fetch = lambda code: calls.append(code) or chart(code)
    now = datetime(2026, 12, 16, 9)
    got = fuel_price.for_day("2026-12-16", "gasoline", now=now, fetch=fetch)
    assert got["price"] == 1827.0 and got["source"] == "오피넷 12/16 전국 평균 휘발유"
    assert fuel_price.for_day("2026-12-15", "diesel", now=now.replace(hour=15), fetch=fetch)["price"] == 1824.0
    assert calls == ["B027", "D047", "K015"]
    bad = lambda code: calls.append(code) or (_ for _ in ()).throw(OSError("down"))
    assert fuel_price.for_day("2026-12-17", now=datetime(2026, 12, 17, 9), fetch=bad)["date"] == "2026-12-16"
    fuel_price.for_day("2026-12-17", now=datetime(2026, 12, 17, 9, 30), fetch=bad)
    assert len(calls) == 6
    fuel_price.for_day("2026-12-17", now=datetime(2026, 12, 17, 10, 5), fetch=fetch)
    assert len(calls) == 9


def test_older_trip_uses_earliest_known_day(cache):
    got = fuel_price.for_day("2026-11-30", "lpg", now=datetime(2026, 12, 16, 10), fetch=chart)
    assert got["price"] == 1178.0 and got["date"] == "2026-12-16"


def test_price_for_prefers_manual_then_opinet_then_saved(cache, monkeypatch):
    assert trip_route.price_for("2026-12-16", "gasoline", "1700") == (1700.0, "직접 입력")
    monkeypatch.setattr(fuel_price, "for_day", lambda day, fuel: {"price": 1819.0, "source": "오피넷 12/16 전국 평균 경유"})
    assert trip_route.price_for("2026-12-16", "diesel", "") == (1819.0, "오피넷 12/16 전국 평균 경유")
    monkeypatch.setattr(fuel_price, "for_day", lambda day, fuel: None)
    assert trip_route.price_for("2026-12-16", "gasoline", None) == (0.0, "")
    trip_route.save_settings(price_per_l=1650)
    assert trip_route.price_for("2026-12-16", "gasoline", None) == (1650.0, "저장한 기본 유가")
