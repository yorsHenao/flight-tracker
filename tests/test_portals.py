"""Pruebas de los sitios y filtros que se conservan. Ejecutar: python -m pytest tests"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("VUELOS_SECRET_KEY", "x" * 64)
os.environ.setdefault("VUELOS_INVITE_CODE", "codigo-de-prueba-123")
os.environ.setdefault("VUELOS_ADMIN_PASS", "clave-de-prueba-123")

from providers.flight_engine import PORTALS, agency_compare_links, build_deep_link  # noqa: E402

D = "2026-11-24"


def test_removed_portals_are_gone():
    ids = {p["id"] for p in PORTALS}
    assert "rappitravel" not in ids and "kiwi" not in ids
    assert {"google_flights", "kayak", "skyscanner", "booking"} <= ids


def test_working_search_links_prefill_route():
    assert build_deep_link("kayak", "BOG", "CLO", D) == "https://www.kayak.com.co/flights/BOG-CLO/2026-11-24?sort=price_a"
    assert "/bog/clo/261124/" in build_deep_link("skyscanner", "BOG", "CLO", D)
    b = build_deep_link("booking", "BOG", "CLO", D)
    assert "booking.com/flights" in b and "from=BOG" in b and "to=CLO" in b and "depart=2026-11-24" in b


def test_airlines_and_removed_ids_fall_back_to_google():
    for pid in ["avianca", "latam", "jetsmart", "wingo", "rappitravel", "kiwi"]:
        assert build_deep_link(pid, "BOG", "CLO", D).startswith("https://www.google.com/travel/flights?tfs=")


def test_agency_compare_links_prefill_one_adult_economy():
    links = agency_compare_links("bog", "clo", D)
    assert [item["name"] for item in links] == [
        "Skyscanner", "Kayak", "Aviasales", "Despegar", "eDreams", "Booking",
    ]
    by_id = {item["id"]: item["url"] for item in links}
    assert by_id["kayak"] == "https://www.kayak.com.co/flights/BOG-CLO/2026-11-24?sort=price_a"
    assert "/bog/clo/261124/" in by_id["skyscanner"]
    assert "adultsv2=1" in by_id["skyscanner"] and "cabinclass=economy" in by_id["skyscanner"]
    assert by_id["aviasales"] == "https://www.aviasales.com/search/BOG2411CLO1?currency=cop"
    assert by_id["despegar"] == (
        "https://www.despegar.com.co/shop/flights/results/oneway/BOG/CLO/2026-11-24/1/0/0/NA/NA/NA/NA"
    )
    assert by_id["edreams"] == (
        "https://www.edreams.com.co/travel/#results/type=O;from=BOG;to=CLO;dep=2026-11-24;adults=1"
    )
    assert "adults=1" in by_id["booking"] and "cabinClass=ECONOMY" in by_id["booking"]
    assert "depart=2026-11-24" in by_id["booking"]
