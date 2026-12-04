"""La interfaz muestra solo la aerolínea. El número de vuelo sigue en los datos y en el correo."""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("VUELOS_SECRET_KEY", "x" * 64)
os.environ.setdefault("VUELOS_INVITE_CODE", "codigo-de-prueba-123")
os.environ.setdefault("VUELOS_ADMIN_PASS", "clave-de-prueba-123")
os.environ.setdefault("VUELOS_DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["VUELOS_BG_THREAD"] = "false"

import config  # noqa: E402
config.DB_PATH = os.environ["VUELOS_DB_PATH"]
config.ENABLE_BACKGROUND_THREAD = False
import app as app_module  # noqa: E402
import notifier  # noqa: E402
from database import create_alert, create_search, create_user, init_db, save_search_results  # noqa: E402
from providers.flight_engine import _build_offers_from_live_flights  # noqa: E402
from unittest import mock

TOKEN = "tok" * 10


def _offer(airline, price, link, flight_date):
    return {
        "provider_id": "google_flights",
        "provider_name": "Google Flights",
        "flight_date": flight_date,
        "price": float(price),
        "currency": "COP",
        "is_direct": True,
        "stops_count": 0,
        "layover_info": "Directo (sin escalas)",
        "airline": airline,
        "departure_time": "06:10",
        "arrival_time": "07:15",
        "duration": "1h 05m",
        "deep_link": link,
    }


def _day(day, airline, price, link, year_month):
    flight_date = f"{year_month}-{day:02d}"
    return {
        "flight_date": flight_date,
        "day_number": day,
        "weekday_name": "Mar",
        "price": float(price),
        "currency": "COP",
        "is_direct": True,
        "stops_count": 0,
        "layover_info": "Directo (sin escalas)",
        "provider_id": "google_flights",
        "provider_name": "Google Flights",
        "airline": airline,
        "deep_link": link,
    }


class AirlineLabelTest(unittest.TestCase):
    def test_filter_drops_only_the_flight_number(self):
        self.assertEqual(app_module.aerolinea_filter("Wingo (P5 7511)"), "Wingo")
        self.assertEqual(app_module.aerolinea_filter("JetSMART (JA 5305)"), "JetSMART")
        self.assertEqual(app_module.aerolinea_filter("LATAM / Avianca (LA 4012)"), "LATAM / Avianca")
        self.assertEqual(app_module.aerolinea_filter("Wingo"), "Wingo")
        self.assertEqual(app_module.aerolinea_filter(""), "")

    def test_stored_offer_keeps_the_flight_number(self):
        offers = _build_offers_from_live_flights(
            [{
                "airline": "Wingo",
                "flight_number": "P5 7511",
                "price": 100230,
                "is_direct": True,
                "stops_count": 0,
                "layover_info": "Directo (sin escalas)",
                "departure_time": "06:10",
                "arrival_time": "07:15",
                "duration": "1h 05m",
                "legs_data": [],
                "raw_tfu": "",
            }],
            {"primary": "CLO"},
            {"primary": "BOG"},
            "2026-12-15",
        )
        self.assertEqual(offers[0]["airline"], "Wingo (P5 7511)")
        self.assertIn("google.com/travel/flights", offers[0]["deep_link"])

    def test_email_keeps_the_flight_number(self):
        mail = notifier.build_friendly_email(
            {"origin_label": "Cali (CLO)", "origin_iata": "CLO",
             "destination_label": "Bogotá (BOG)", "destination_iata": "BOG"},
            _offer("Wingo (P5 7511)", 100230, "https://www.google.com/travel/flights?tfs=abc", "2026-12-15"),
        )
        self.assertIn("Wingo (P5 7511)", mail["friendly_message"])
        self.assertIn("Wingo (P5 7511)", mail["html_body"])
        self.assertIn("tfs=abc", mail["friendly_message"])


class AirlineUiTest(unittest.TestCase):
    def setUp(self):
        init_db(config.DB_PATH)
        app_module.rate_limiter.reset()
        app_module.search_jobs.reset()
        self.client = app_module.app.test_client()
        when = datetime.now() + timedelta(days=40)
        self.year_month = when.strftime("%Y-%m")
        self.month_label = when.strftime("%m-%Y")
        self.form_date = when.strftime("%d-%m-%Y")
        self.iso = when.strftime("%Y-%m-%d")
        with self.client.session_transaction() as sess:
            sess["_csrf_token"] = TOKEN

    def _assert_names_without_numbers(self, html):
        self.assertIn("Wingo", html)
        self.assertIn("JetSMART", html)
        self.assertNotIn("P5 7511", html)
        self.assertNotIn("JA 5305", html)
        self.assertNotIn("(P5", html)
        self.assertNotIn("(JA", html)

    def test_guest_month_and_exact_date_hide_flight_numbers(self):
        days = [
            _day(15, "Wingo (P5 7511)", 100230, "https://example.com/wingo", self.year_month),
            _day(23, "JetSMART (JA 5305)", 150000, "https://example.com/jetsmart", self.year_month),
        ]
        with mock.patch.object(app_module, "search_flights_for_date") as date_search, \
             mock.patch.object(app_module, "generate_monthly_calendar_offers", return_value=days):
            response = self.client.post("/searches/preview", data={
                "csrf_token": TOKEN,
                "origin": "Cali, Colombia (CLO)",
                "destination": "Bogotá, Colombia (BOG)",
                "view_mode": "month",
                "travel_date": "",
                "travel_month": self.month_label,
                "stop_filter": "all",
            })
            self.assertEqual(response.status_code, 302)
            html = self.client.get("/").get_data(as_text=True)
        date_search.assert_not_called()
        self._assert_names_without_numbers(html)
        shown = days[0]["flight_date"]
        self.assertIn(f"{shown[8:10]}-{shown[5:7]}-{shown[:4]} · Wingo", html)
        self.assertIn("https://example.com/wingo", html)
        self.assertIn("https://example.com/jetsmart", html)

        offers = [
            _offer("Wingo (P5 7511)", 101360, "https://example.com/exacto", self.iso),
            _offer("JetSMART (JA 5305)", 128400, "https://example.com/caro", self.iso),
        ]
        with mock.patch.object(app_module, "search_flights_for_date", return_value=offers), \
             mock.patch.object(app_module, "generate_monthly_calendar_offers", return_value=days):
            self.client.post("/searches/preview", data={
                "csrf_token": TOKEN,
                "origin": "Cali, Colombia (CLO)",
                "destination": "Bogotá, Colombia (BOG)",
                "view_mode": "date",
                "travel_date": self.form_date,
                "travel_month": "",
                "stop_filter": "all",
            })
            html = self.client.get("/").get_data(as_text=True)
        self._assert_names_without_numbers(html)
        self.assertIn("https://example.com/exacto", html)
        self.assertIn('data-gf-booking="https://example.com/exacto"', html)

    def test_signed_in_views_hide_flight_numbers(self):
        user = create_user("sin-numero", "sin-numero@example.com", "clave-larga-1", db_path=config.DB_PATH)
        with self.client.session_transaction() as sess:
            sess["user_id"] = user["id"]
            sess["username"] = user["username"]
        offers = [_offer("Wingo (P5 7511)", 101360, "https://example.com/cuenta", self.iso)]
        days = [_day(15, "JetSMART (JA 5305)", 100230, "https://example.com/mes", self.year_month)]
        with mock.patch.object(app_module, "search_flights_for_date", return_value=offers), \
             mock.patch.object(app_module, "generate_monthly_calendar_offers", return_value=days):
            self.client.post("/searches/preview", data={
                "csrf_token": TOKEN,
                "origin": "Cali, Colombia (CLO)",
                "destination": "Bogotá, Colombia (BOG)",
                "view_mode": "date",
                "travel_date": self.form_date,
                "travel_month": "",
                "stop_filter": "all",
            })
            preview = self.client.get("/").get_data(as_text=True)
        self.assertIn("Wingo", preview)
        self.assertNotIn("P5 7511", preview)
        self.assertIn("https://example.com/cuenta", preview)

        search = create_search(
            user["id"], "Cali, Colombia (CLO)", "CLO", "Cali, Colombia (CLO)",
            "Bogotá, Colombia (BOG)", "BOG", "Bogotá, Colombia (BOG)",
            self.iso, self.year_month, "all", None, user["email"], 15,
            db_path=config.DB_PATH,
        )
        save_search_results(search["id"], offers, days, db_path=config.DB_PATH)
        create_alert(
            search["id"], user["id"], user["email"], "Nuevo precio",
            "Vuelo: Wingo (P5 7511) · Directo · 06:10 – 07:15",
            "<p>Wingo (P5 7511)</p>", 101360, None, True, "Directo",
            "Google Flights", self.iso, "https://example.com/aviso", True,
            db_path=config.DB_PATH,
        )
        with self.client.session_transaction() as sess:
            sess.pop("search_preview", None)
        html = self.client.get("/").get_data(as_text=True)
        self._assert_names_without_numbers(html)
        self.assertIn("https://example.com/cuenta", html)
        self.assertIn("https://example.com/mes", html)
        self.assertIn("https://example.com/aviso", html)
