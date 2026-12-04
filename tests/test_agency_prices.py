"""Precios de referencia de agencias. Sin red y sin token real.

Cubre: sin token, respuesta vacía o fallida, más barato / no más barato,
y que el seguimiento sigue guardando solo el precio de Google.
"""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("VUELOS_SECRET_KEY", "x" * 64)
os.environ.setdefault("VUELOS_INVITE_CODE", "codigo-de-prueba-123")
os.environ.setdefault("VUELOS_ADMIN_PASS", "clave-de-prueba-123")
os.environ.setdefault("VUELOS_DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["VUELOS_BG_THREAD"] = "false"
os.environ.setdefault("TRAVELPAYOUTS_TOKEN", "")

import config  # noqa: E402
import requests  # noqa: E402

config.DB_PATH = os.environ["VUELOS_DB_PATH"]
config.ENABLE_BACKGROUND_THREAD = False
config.TRAVELPAYOUTS_TOKEN = ""

import app as app_module  # noqa: E402
import notifier  # noqa: E402
import scheduler_task  # noqa: E402
from database import create_search, create_user, get_search_by_id, init_db, save_search_results  # noqa: E402
from providers import agency_prices  # noqa: E402

TOKEN = "tok" * 10
NOW = datetime(2026, 12, 4, 22, 0, tzinfo=timezone.utc)


def _payload(days: dict) -> dict:
    return {"success": True, "currency": "cop", "data": days}


def _ticket(price, found_at="", link="", return_at=None):
    ticket = {"price": price, "departure_at": "2026-12-23T22:38:00-05:00", "link": link}
    if found_at:
        ticket["found_at"] = found_at
    if return_at:
        ticket["return_at"] = return_at
    return ticket


class _Response:
    def __init__(self, status, payload):
        self.status_code = status
        self._payload = payload

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


class AgencyPriceTest(unittest.TestCase):
    def setUp(self):
        agency_prices.clear_cache()
        self._token = config.TRAVELPAYOUTS_TOKEN
        config.TRAVELPAYOUTS_TOKEN = ""

    def tearDown(self):
        config.TRAVELPAYOUTS_TOKEN = self._token
        agency_prices.clear_cache()

    def test_no_token_does_not_call_http(self):
        with mock.patch.object(agency_prices, "_http_get") as http:
            got = agency_prices.fetch_agency_month("CLO", "BOG", "2026-12")
        http.assert_not_called()
        self.assertEqual(got, {})

    def test_request_uses_header_and_one_call_per_month(self):
        config.TRAVELPAYOUTS_TOKEN = "secreto-de-prueba"
        body = _payload({
            "2026-12-23": _ticket(76029, found_at="2026-12-04T17:00:00+00:00"),
            "2026-12-24": _ticket(50000, return_at="2026-12-30T10:00:00+00:00"),
        })
        with mock.patch.object(agency_prices, "_http_get", return_value=_Response(200, body)) as http:
            first = agency_prices.fetch_agency_month("clo", "bog", "2026-12")
            second = agency_prices.fetch_agency_month("CLO", "BOG", "2026-12")
            days = [
                {"flight_date": f"2026-12-{day:02d}", "price": 200000}
                for day in range(1, 29)
            ]
            agency_prices.annotate_results("CLO", "BOG", days)
        self.assertEqual(http.call_count, 1)
        url, kwargs = http.call_args.args[0], http.call_args.kwargs
        self.assertEqual(url, agency_prices.GROUPED_PRICES_URL)
        self.assertEqual(kwargs["timeout"], agency_prices.AGENCY_TIMEOUT_SECONDS)
        self.assertEqual(kwargs["headers"]["X-Access-Token"], "secreto-de-prueba")
        self.assertNotIn("token", kwargs["params"])
        self.assertNotIn("secreto-de-prueba", str(kwargs["params"]))
        self.assertEqual(kwargs["params"]["origin"], "CLO")
        self.assertEqual(kwargs["params"]["destination"], "BOG")
        self.assertEqual(kwargs["params"]["departure_at"], "2026-12")
        self.assertEqual(kwargs["params"]["group_by"], "departure_at")
        self.assertEqual(kwargs["params"]["currency"], "cop")
        self.assertEqual(kwargs["params"]["market"], "co")
        self.assertEqual(set(first), {"2026-12-23"})
        self.assertEqual(first["2026-12-23"]["price"], 76029)
        self.assertEqual(second, first)
        hinted = [day for day in days if day.get("agency_hint")]
        self.assertEqual(len(hinted), 1)
        self.assertEqual(hinted[0]["flight_date"], "2026-12-23")
        self.assertEqual(hinted[0]["price"], 200000)

    def test_empty_error_and_other_currency_stay_empty(self):
        config.TRAVELPAYOUTS_TOKEN = "secreto-de-prueba"
        cases = [
            _Response(200, {"success": True, "currency": "cop", "data": {}}),
            _Response(200, {"success": False, "currency": "cop", "data": {}}),
            _Response(200, {"success": True, "currency": "usd", "data": {"2026-12-23": _ticket(10)}}),
            _Response(200, {"success": True, "currency": "cop", "data": []}),
            _Response(401, {"error": "unauthorized"}),
            _Response(200, ValueError("json")),
        ]
        for response in cases:
            agency_prices.clear_cache()
            with mock.patch.object(agency_prices, "_http_get", return_value=response):
                self.assertEqual(agency_prices.fetch_agency_month("CLO", "BOG", "2026-12"), {})

        agency_prices.clear_cache()
        with mock.patch.object(agency_prices, "_http_get", side_effect=requests.Timeout("lento")) as http:
            self.assertEqual(agency_prices.fetch_agency_month("CLO", "BOG", "2026-12"), {})
            self.assertEqual(agency_prices.fetch_agency_month("CLO", "BOG", "2026-12"), {})
        self.assertEqual(http.call_count, 1)

    def test_parser_keeps_one_way_and_search_date(self):
        parsed = agency_prices.parse_grouped_prices(_payload({
            "2026-12-23": _ticket(
                76029,
                found_at="2026-12-04T17:00:00+00:00",
                link="/search/CLO2312BOG1?search_date=01122026",
            ),
            "2026-12-06": _ticket(90000, link="/search/CLO0612BOG1?search_date=02122026"),
            "2026-12-07": _ticket(12000, return_at="2026-12-14T08:00:00+00:00"),
            "no-es-fecha": {"price": 80000, "departure_at": "ayer"},
        }))
        self.assertEqual(set(parsed), {"2026-12-23", "2026-12-06"})
        self.assertEqual(parsed["2026-12-23"]["precision"], "time")
        self.assertEqual(parsed["2026-12-06"]["precision"], "day")
        self.assertEqual(
            parsed["2026-12-06"]["found_at"],
            datetime(2026, 12, 2, tzinfo=timezone.utc),
        )

    def test_seen_label_hours_and_days(self):
        self.assertEqual(
            agency_prices.format_seen(NOW - timedelta(minutes=20), "time", now=NOW),
            "hace <1 h",
        )
        self.assertEqual(
            agency_prices.format_seen(NOW - timedelta(hours=5, minutes=10), "time", now=NOW),
            "hace 5 h",
        )
        self.assertEqual(
            agency_prices.format_seen(NOW - timedelta(hours=72, minutes=30), "time", now=NOW),
            "hace 3 d",
        )
        self.assertEqual(
            agency_prices.format_seen(datetime(2026, 12, 4, tzinfo=timezone.utc), "day", now=NOW),
            "hoy",
        )
        self.assertEqual(
            agency_prices.format_seen(datetime(2026, 12, 2, tzinfo=timezone.utc), "day", now=NOW),
            "hace 2 d",
        )
        self.assertEqual(agency_prices.format_seen(None, "time", now=NOW), "")

    def test_hint_only_when_cheaper_and_price_stays(self):
        config.TRAVELPAYOUTS_TOKEN = "secreto-de-prueba"
        body = _payload({
            "2026-12-23": _ticket(76029, found_at="2026-12-04T17:00:00+00:00"),
        })

        def annotate(price):
            item = {
                "flight_date": "2026-12-23",
                "price": price,
                "deep_link": "https://www.google.com/travel/flights?tfs=abc",
            }
            with mock.patch.object(agency_prices, "_http_get", return_value=_Response(200, body)):
                agency_prices.annotate_results("CLO", "BOG", [item])
            return item

        cheaper = annotate(101360)
        agency_prices.clear_cache()
        same = annotate(76029)
        agency_prices.clear_cache()
        higher = annotate(70000)
        agency_prices.clear_cache()
        other_day = {
            "flight_date": "2026-12-08",
            "price": 200000,
        }
        with mock.patch.object(agency_prices, "_http_get", return_value=_Response(200, body)):
            agency_prices.annotate_results("CLO", "BOG", [other_day])

        self.assertEqual(cheaper["price"], 101360)
        self.assertEqual(cheaper["deep_link"], "https://www.google.com/travel/flights?tfs=abc")
        self.assertEqual(cheaper["agency_hint"]["price"], 76029)
        self.assertEqual(
            cheaper["agency_hint"]["url"],
            "https://www.aviasales.com/search/CLO2312BOG1?currency=cop",
        )
        self.assertTrue(cheaper["agency_hint"]["seen"].startswith("hace") or cheaper["agency_hint"]["seen"] == "hoy")
        self.assertNotIn("agency_hint", same)
        self.assertNotIn("agency_hint", higher)
        self.assertNotIn("agency_hint", other_day)

    def test_annotate_survives_a_broken_client(self):
        config.TRAVELPAYOUTS_TOKEN = "secreto-de-prueba"
        item = {"flight_date": "2026-12-23", "price": 101360}
        with mock.patch.object(agency_prices, "_http_get", side_effect=RuntimeError("caido")):
            agency_prices.annotate_results("CLO", "BOG", [item])
        self.assertEqual(item["price"], 101360)
        self.assertNotIn("agency_hint", item)


class AgencyUiTest(unittest.TestCase):
    def setUp(self):
        init_db(config.DB_PATH)
        app_module.rate_limiter.reset()
        app_module.search_jobs.reset()
        agency_prices.clear_cache()
        self.client = app_module.app.test_client()
        with self.client.session_transaction() as sess:
            sess["_csrf_token"] = TOKEN
        when = datetime.now() + timedelta(days=21)
        self.form_date = when.strftime("%d-%m-%Y")
        self.iso = when.strftime("%Y-%m-%d")
        self.ddmm = when.strftime("%d%m")

    def _offer(self, price, flight_date=None):
        return {
            "price": float(price),
            "airline": "JetSMART",
            "is_direct": True,
            "stops_count": 0,
            "layover_info": "Directo (sin escalas)",
            "departure_time": "22:38",
            "arrival_time": "23:33",
            "duration": "55m",
            "provider_name": "Google Flights",
            "provider_id": "google_flights",
            "deep_link": "https://www.google.com/travel/flights?tfs=google",
            "flight_date": flight_date or self.iso,
        }

    def _month_day(self, day, price):
        when = datetime.now() + timedelta(days=40)
        flight_date = f"{when.year:04d}-{when.month:02d}-{day:02d}"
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
            "airline": "JetSMART",
            "deep_link": f"https://www.google.com/travel/flights?tfs=dia{day}",
        }

    def _search(self, **extra):
        data = {
            "csrf_token": TOKEN,
            "origin": "Bogotá, Colombia (BOG)",
            "destination": "Cali, Colombia (CLO)",
            "travel_date": self.form_date,
            "travel_month": "",
            "stop_filter": "all",
        }
        data.update(extra)
        response = self.client.post("/searches/preview", data=data)
        self.assertEqual(response.status_code, 302)
        return self.client.get("/").get_data(as_text=True)

    def test_guest_exact_date_shows_cheaper_agency_line_and_links(self):
        month = {self.iso: {"price": 76029.0, "found_at": NOW, "precision": "time"}}
        with mock.patch.object(app_module, "search_flights_for_date", return_value=[self._offer(101360)]), \
             mock.patch.object(app_module, "generate_monthly_calendar_offers", return_value=[]), \
             mock.patch.object(agency_prices, "fetch_agency_month", return_value=month), \
             mock.patch.object(agency_prices, "format_seen", return_value="hace 5 h"):
            html = self._search()
        self.assertIn("$101.360", html)
        self.assertIn("Desde $76.029 en agencias · hace 5 h", html)
        self.assertNotIn("COP en agencias", html)
        self.assertIn("Puede haber cambiado", html)
        self.assertIn('class="agency-menu-btn"', html)
        self.assertIn('aria-expanded="false"', html)
        self.assertIn('aria-haspopup="menu"', html)
        self.assertIn('class="agency-menu-pop" role="menu" hidden', html)
        self.assertIn("1 adulto", html)
        self.assertIn("Abre la misma búsqueda en esa página", html)
        self.assertNotIn("Comparar en agencias", html)
        self.assertIn(f"https://www.aviasales.com/search/BOG{self.ddmm}CLO1?currency=cop", html)
        self.assertIn(f"despegar.com.co/shop/flights/results/oneway/BOG/CLO/{self.iso}/1/0/0", html)
        self.assertIn(f"type=O;from=BOG;to=CLO;dep={self.iso};adults=1", html)
        self.assertIn("skyscanner.com.co", html)
        self.assertIn("adultsv2=1", html)
        self.assertIn("kayak.com.co/flights/BOG-CLO/", html)
        self.assertIn("booking.com/flights", html)
        self.assertIn("https://www.google.com/travel/flights?tfs=google", html)
        self.assertEqual(html.count('class="gx-card"'), 1)

    def test_guest_exact_date_hides_agency_line_when_not_cheaper(self):
        month = {self.iso: {"price": 80000.0, "found_at": NOW, "precision": "time"}}
        with mock.patch.object(app_module, "search_flights_for_date", return_value=[self._offer(70000)]), \
             mock.patch.object(app_module, "generate_monthly_calendar_offers", return_value=[]), \
             mock.patch.object(agency_prices, "fetch_agency_month", return_value=month):
            html = self._search()
        self.assertIn("$70.000", html)
        self.assertNotIn('class="agency-hint"', html)
        self.assertNotIn("76.029", html)
        self.assertIn('class="agency-menu-btn"', html)
        self.assertIn('hidden', html)
        self.assertIn("eDreams", html)
        self.assertIn("Despegar", html)

    def test_guest_month_card_shows_hint_only_on_the_cheaper_day(self):
        cheap = self._month_day(8, 101360)
        pricey = self._month_day(20, 180000)
        month = {cheap["flight_date"]: {"price": 76029.0, "found_at": NOW, "precision": "time"}}
        label = (datetime.now() + timedelta(days=40)).strftime("%m-%Y")
        with mock.patch.object(app_module, "search_flights_for_date") as date_search, \
             mock.patch.object(app_module, "generate_monthly_calendar_offers", return_value=[cheap, pricey]), \
             mock.patch.object(agency_prices, "fetch_agency_month", return_value=month), \
             mock.patch.object(agency_prices, "format_seen", return_value="hace 2 d"):
            html = self._search(view_mode="month", travel_date="", travel_month=label)
        date_search.assert_not_called()
        self.assertEqual(html.count('class="calendar-cell'), 2)
        self.assertEqual(html.count('class="agency-hint"'), 2)
        self.assertIn("Desde $76.029 en agencias · hace 2 d", html)
        self.assertIn("$101.360", html)
        self.assertIn("$180.000", html)
        self.assertEqual(html.count('class="agency-menu-btn"'), 2)
        self.assertIn("1 adulto", html)
        self.assertIn("https://www.google.com/travel/flights?tfs=dia8", html)
        self.assertIn(
            f"aviasales.com/search/BOG{cheap['flight_date'][8:10]}{cheap['flight_date'][5:7]}CLO1",
            html,
        )

    def test_guest_search_still_renders_when_agency_fetch_fails(self):
        with mock.patch.object(app_module, "search_flights_for_date", return_value=[self._offer(101360)]), \
             mock.patch.object(app_module, "generate_monthly_calendar_offers", return_value=[]), \
             mock.patch.object(agency_prices, "fetch_agency_month", side_effect=RuntimeError("caido")):
            html = self._search()
        self.assertIn("$101.360", html)
        self.assertNotIn('class="agency-hint"', html)
        self.assertIn('class="agency-menu-btn"', html)
        self.assertIn("Comprar", html)

    def test_logged_in_exact_and_month_show_the_same_reference(self):
        user = create_user("agenciaui", "agenciaui@gmail.com", "clave-de-prueba-123")
        with self.client.session_transaction() as sess:
            sess["user_id"] = user["id"]
            sess["username"] = user["username"]
            sess["_csrf_token"] = TOKEN
        month = {self.iso: {"price": 76029.0, "found_at": NOW, "precision": "time"}}
        with mock.patch.object(app_module, "search_flights_for_date", return_value=[self._offer(101360)]), \
             mock.patch.object(app_module, "generate_monthly_calendar_offers", return_value=[]), \
             mock.patch.object(agency_prices, "fetch_agency_month", return_value=month), \
             mock.patch.object(agency_prices, "format_seen", return_value="hace 5 h"):
            html = self._search()
        self.assertIn("Seguir precio", html)
        self.assertIn("Desde $76.029 en agencias · hace 5 h", html)
        self.assertIn('class="agency-menu-btn"', html)
        self.assertIn("$101.360", html)

        app_module.search_jobs.reset()
        cheap = self._month_day(8, 101360)
        label = (datetime.now() + timedelta(days=40)).strftime("%m-%Y")
        month_days = {cheap["flight_date"]: {"price": 76029.0, "found_at": NOW, "precision": "time"}}
        with mock.patch.object(app_module, "search_flights_for_date", return_value=[]), \
             mock.patch.object(app_module, "generate_monthly_calendar_offers", return_value=[cheap]), \
             mock.patch.object(agency_prices, "fetch_agency_month", return_value=month_days), \
             mock.patch.object(agency_prices, "format_seen", return_value="hace 5 h"):
            html = self._search(view_mode="month", travel_date="", travel_month=label)
        self.assertIn("Seguir precio", html)
        self.assertIn("Desde $76.029 en agencias · hace 5 h", html)
        self.assertIn('aria-expanded="false"', html)
        self.assertIn("$101.360", html)


class AlertStaysOnGoogleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "alertas.db")
        init_db(self.db)
        self.user = create_user("seguidor", "seguidor@gmail.com", "clave-de-prueba-123", db_path=self.db)
        self.search = create_search(
            self.user["id"],
            "Cali", "CLO", "Cali (CLO)",
            "Bogotá", "BOG", "Bogotá (BOG)",
            "2026-12-23", "2026-12", "all", None, "seguidor@gmail.com", 15,
            db_path=self.db,
        )
        self._token = config.TRAVELPAYOUTS_TOKEN

    def tearDown(self):
        config.TRAVELPAYOUTS_TOKEN = self._token
        self.tmp.cleanup()

    def _offer(self):
        return {
            "provider_id": "google_flights",
            "provider_name": "Google Flights",
            "flight_date": "2026-12-23",
            "price": 101360.0,
            "currency": "COP",
            "is_direct": True,
            "stops_count": 0,
            "layover_info": "Directo (sin escalas)",
            "airline": "JetSMART",
            "departure_time": "22:38",
            "arrival_time": "23:33",
            "duration": "55m",
            "deep_link": "https://example.test/google",
            "agency_hint": {"price": 76029.0, "seen": "hace 5 h", "url": "https://www.aviasales.com/x"},
        }

    def test_saved_price_ignores_agency_hint(self):
        summary = save_search_results(self.search["id"], [self._offer()], [], db_path=self.db)
        self.assertEqual(summary["best_overall"]["price"], 101360.0)

    def test_price_check_does_not_call_travelpayouts(self):
        config.TRAVELPAYOUTS_TOKEN = "no-debe-usarse"
        with mock.patch.object(scheduler_task, "search_flights_for_date", return_value=[self._offer()]), \
             mock.patch.object(scheduler_task, "generate_monthly_calendar_offers", return_value=[]), \
             mock.patch.object(agency_prices, "fetch_agency_month") as fetch, \
             mock.patch.object(scheduler_task, "notify_lowest_price", return_value=None):
            scheduler_task.run_check_for_search(self.search["id"], db_path=self.db)
        fetch.assert_not_called()
        saved = get_search_by_id(self.search["id"], db_path=self.db)
        self.assertEqual(saved["best_price"], 101360.0)
        self.assertIn("example.test/google", saved["best_url"])
