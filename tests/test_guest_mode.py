"""Pruebas del modo invitado. Ejecutar: python -m pytest tests"""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest import mock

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
import scheduler_task  # noqa: E402
from database import create_user, get_connection, init_db  # noqa: E402

TOKEN = "tok" * 10
FAKE_OFFERS = [
    {"price": p, "airline": a, "is_direct": True, "departure_time": "06:00", "arrival_time": "07:05",
     "provider_name": "Google Flights", "deep_link": f"https://example.com/{a}", "flight_date": "2026-11-24"}
    for p, a in [(300000, "Avianca"), (150000, "Wingo"), (180000, "LATAM"), (210000, "JetSMART"), (400000, "Otra")]
]


def _counts():
    conn = get_connection(config.DB_PATH)
    try:
        return tuple(conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                     for t in ("searches", "offers", "alerts", "monthly_calendar"))
    finally:
        conn.close()


class GuestModeTest(unittest.TestCase):
    def setUp(self):
        init_db(config.DB_PATH)
        app_module.rate_limiter.reset()
        app_module.search_jobs.reset()
        self.client = app_module.app.test_client()
        with self.client.session_transaction() as s:
            s["_csrf_token"] = TOKEN
        self.date = (datetime.now() + timedelta(days=21)).strftime("%d-%m-%Y")

    def _search(self):
        return self.client.post("/searches/preview", data={
            "csrf_token": TOKEN, "origin": "Bogotá, Colombia (BOG)", "destination": "Cali, Colombia (CLO)",
            "travel_date": self.date, "travel_month": "", "stop_filter": "all"})

    def test_home_is_public_and_empty(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        html = r.get_data(as_text=True)
        self.assertIn('id="create-search-form"', html)
        self.assertIn("Busca una ruta para ver los precios más bajos", html)
        self.assertIn("Fecha exacta", html)
        self.assertIn("Todo el mes", html)
        self.assertIn("data-month-seg hidden", html.replace("\n", " "))
        self.assertNotIn("data-date-seg hidden", html.replace("\n", " "))
        self.assertIn("styles.css?v=", html)
        self.assertIn("[data-month-seg][hidden]", html)
        self.assertIn("Iniciar sesión", html)
        self.assertNotIn("Bogotá, Colombia (BOG)\" />", html)
        self.assertNotIn("Activar seguimiento", html)
        self.assertNotIn("Cerrar sesión", html)

    def test_guest_search_shows_4_cheapest_without_db_or_email(self):
        before = _counts()
        with mock.patch.object(app_module, "search_flights_for_date", return_value=list(FAKE_OFFERS)), \
             mock.patch.object(app_module, "generate_monthly_calendar_offers", return_value=[]), \
             mock.patch.object(notifier, "deliver_email") as de:
            r = self._search()
            self.assertEqual(r.status_code, 302)
            html = self.client.get("/").get_data(as_text=True)
        self.assertEqual(html.count('class="gx-card"'), 4)
        self.assertIn("$150.000", html)
        self.assertNotIn("$400.000", html)
        self.assertIn("Comprar", html)
        self.assertIn("Crear cuenta para seguir esta ruta", html)
        self.assertNotIn("Los precios se ven sin cuenta", html)
        self.assertNotIn("código de invitación", html)
        self.assertNotIn("Activar seguimiento", html)
        self.assertNotIn("Seguir precio", html)
        stored = self._session().get("guest_preview") or {}
        self.assertNotIn("monthly", stored)
        self.assertNotIn("offers", stored)
        de.assert_not_called()
        self.assertEqual(_counts(), before)
        for chip in ['data-portal-filter="kayak"', 'data-portal-filter="skyscanner"', 'data-portal-filter="booking"',
                     'data-portal-filter="avianca"', 'data-portal-filter="wingo"']:
            self.assertIn(chip, html)
        self.assertNotIn("rappitravel", html)
        self.assertNotIn('data-portal-filter="kiwi"', html)
        self.assertIn('data-airline-key="wingo"', html)
        self.assertIn('data-gf-booking="https://example.com/Wingo"', html)

    def test_guest_rate_limit_10_per_hour(self):
        with mock.patch.object(app_module, "search_flights_for_date", return_value=[]), \
             mock.patch.object(app_module, "generate_monthly_calendar_offers", return_value=[]):
            for _ in range(10):
                self._search()
            self.assertIn("guest_preview", self._session())
            with self.client.session_transaction() as s:
                s.pop("guest_preview", None)
            r = self._search()
        self.assertEqual(r.status_code, 302)
        self.assertNotIn("guest_preview", self._session())
        with self.client.session_transaction() as s:
            flashes = s.get("_flashes", [])
        self.assertTrue(any("10 veces por hora" in m for _, m in flashes))

    def _session(self):
        with self.client.session_transaction() as s:
            return dict(s)

    def test_guest_search_requires_csrf(self):
        r = self.client.post("/searches/preview", data={"origin": "BOG", "destination": "CLO", "travel_date": self.date})
        self.assertEqual(r.status_code, 302)
        self.assertNotIn("guest_preview", self._session())

    def test_protected_endpoints_redirect_guests(self):
        before = _counts()
        for path in ["/searches/create", "/api/searches", "/searches/check-all", "/searches/1/check",
                     "/searches/1/status", "/searches/1/delete", "/searches/1/simulate-drop",
                     "/admin/correo-prueba", "/logout"]:
            r = self.client.post(path, data={"csrf_token": TOKEN})
            self.assertIn(r.status_code, (302, 401, 404), path)
            if r.status_code == 302:
                self.assertIn("/login", r.headers["Location"], path)
        self.assertEqual(self.client.get("/tareas/revisar").status_code, 404)
        for path in ("/login", "/register"):
            page = self.client.get(path).get_data(as_text=True)
            self.assertIn("Buscar vuelos", page, path)
            self.assertNotIn("sin cuenta", page, path)
            self.assertIn('class="lg-brand" href="/"', page, path)
            self.assertIn('class="lg-brand lg-brand-mobile" href="/"', page, path)
        self.assertEqual(_counts(), before)


    def _month_offer(self, day, price, link):
        when = datetime.now() + timedelta(days=40)
        flight_date = when.strftime("%Y-%m-") + f"{day:02d}"
        return {
            "flight_date": flight_date, "day_number": day, "weekday_name": "Mar",
            "price": float(price), "currency": "COP", "is_direct": True, "stops_count": 0,
            "layover_info": "Directo (sin escalas)", "provider_id": "google_flights",
            "provider_name": "Google Flights", "airline": "Wingo", "deep_link": link,
        }

    def test_guest_month_reuses_one_calendar_and_does_not_track(self):
        cheap = self._month_offer(8, 90000, "https://example.com/otro-dia")
        exact = self._month_offer(20, 180000, "https://example.com/dia")
        month_label = (datetime.now() + timedelta(days=40)).strftime("%m-%Y")
        before = _counts()
        with mock.patch.object(app_module, "search_flights_for_date") as date_search, \
             mock.patch.object(app_module, "generate_monthly_calendar_offers", return_value=[cheap, exact]) as month_search, \
             mock.patch.object(notifier, "deliver_email") as mail:
            r = self.client.post("/searches/preview", data={
                "csrf_token": TOKEN, "origin": "Bogotá, Colombia (BOG)", "destination": "Cali, Colombia (CLO)",
                "view_mode": "month", "travel_date": "", "travel_month": month_label, "stop_filter": "all",
            })
            self.assertEqual(r.status_code, 302)
            html = self.client.get("/").get_data(as_text=True)
        date_search.assert_not_called()
        month_search.assert_called_once()
        self.assertEqual(html.count('class="calendar-cell'), 2)
        self.assertIn("Comprar →", html)
        self.assertIn("https://example.com/otro-dia", html)
        self.assertIn("Crear cuenta para seguir esta ruta", html)
        self.assertNotIn("código de invitación", html)
        self.assertNotIn("Los precios se ven sin cuenta", html)
        self.assertIn("Día más barato", html)
        self.assertNotIn("solo informativo", html)
        self.assertNotIn("Seguir precio", html)
        self.assertNotIn("Activar seguimiento", html)
        mail.assert_not_called()
        self.assertEqual(_counts(), before)
        stored = self._session()["guest_preview"]
        flat = html.replace("\n", " ")
        self.assertIn("data-date-seg hidden", flat)
        self.assertNotIn("data-month-seg hidden", flat)
        self.assertEqual(stored["view_mode"], "month")
        self.assertEqual(stored["travel_date"], "")
        self.assertNotIn("monthly", stored)

    def test_guest_date_keeps_cheapest_month_informational(self):
        cheap = self._month_offer(8, 90000, "https://example.com/barato")
        with mock.patch.object(app_module, "search_flights_for_date", return_value=list(FAKE_OFFERS)) as date_search, \
             mock.patch.object(app_module, "generate_monthly_calendar_offers", return_value=[cheap]) as month_search:
            self._search()
            html = self.client.get("/").get_data(as_text=True)
        date_search.assert_called_once()
        month_search.assert_called_once()
        self.assertIn("Mejor precio de la fecha elegida", html)
        self.assertIn("Día más barato del mes", html)
        self.assertNotIn("solo informativo", html)
        self.assertNotIn("no inicia un seguimiento", html)
        self.assertIn("$150.000", html)
        self.assertNotIn("https://example.com/barato", html)


class LoggedInPreviewTest(unittest.TestCase):
    def setUp(self):
        init_db(config.DB_PATH)
        app_module.rate_limiter.reset()
        app_module.search_jobs.reset()
        name = "u" + self._testMethodName[-20:]
        self.user = create_user(name, f"{name}@example.com", "clave-larga-1", db_path=config.DB_PATH)
        self.client = app_module.app.test_client()
        with self.client.session_transaction() as s:
            s["_csrf_token"] = TOKEN
            s["user_id"] = self.user["id"]
            s["username"] = self.user["username"]
        self.date = (datetime.now() + timedelta(days=21)).strftime("%d-%m-%Y")
        self.iso = (datetime.now() + timedelta(days=21)).strftime("%Y-%m-%d")

    def test_preview_shows_buy_and_follow_without_saving(self):
        before = _counts()
        offers = [dict(FAKE_OFFERS[1], flight_date=self.iso)]
        with mock.patch.object(app_module, "search_flights_for_date", return_value=offers), \
             mock.patch.object(app_module, "generate_monthly_calendar_offers", return_value=[]), \
             mock.patch.object(notifier, "deliver_email") as mail:
            r = self.client.post("/searches/preview", data={
                "csrf_token": TOKEN, "origin": "Bogotá, Colombia (BOG)", "destination": "Cali, Colombia (CLO)",
                "view_mode": "date", "travel_date": self.date, "travel_month": "", "stop_filter": "direct",
                "tracking_days": "15",
            })
            self.assertEqual(r.status_code, 302)
            html = self.client.get("/").get_data(as_text=True)
        self.assertIn("Comprar →", html)
        self.assertIn('href="https://example.com/Wingo"', html)
        self.assertIn("Seguir esta ruta", html)
        self.assertEqual(html.count('class="btn-follow"'), 1)
        self.assertIn("Compra ahora o sigue la ruta y te avisamos cuando baje el precio más bajo.", html)
        self.assertNotIn("no guarda la ruta", html)
        self.assertNotIn("no inicia un seguimiento", html)
        self.assertIn('action="/searches/create"', html)
        self.assertNotIn("Activar seguimiento", html)
        mail.assert_not_called()
        self.assertEqual(_counts(), before)
        stored = None
        with self.client.session_transaction() as s:
            stored = s.get("search_preview")
        self.assertNotIn("monthly", stored)
        self.assertNotIn("offers", stored)

    def test_month_preview_has_one_route_level_follow_action(self):
        travel_day = datetime.now() + timedelta(days=40)
        month_label = travel_day.strftime("%m-%Y")
        month_offer = {
            "flight_date": travel_day.strftime("%Y-%m-%d"),
            "day_number": travel_day.day,
            "weekday_name": "Lun",
            "price": 180000.0,
            "currency": "COP",
            "is_direct": True,
            "stops_count": 0,
            "layover_info": "Directo",
            "provider_id": "google_flights",
            "provider_name": "Google Flights",
            "airline": "Wingo",
            "deep_link": "https://example.com/month-low",
        }
        with mock.patch.object(app_module, "search_flights_for_date") as date_search, \
             mock.patch.object(app_module, "generate_monthly_calendar_offers", return_value=[month_offer]):
            response = self.client.post("/searches/preview", data={
                "csrf_token": TOKEN, "origin": "Bogotá, Colombia (BOG)",
                "destination": "Cali, Colombia (CLO)", "view_mode": "month",
                "travel_date": "", "travel_month": month_label, "stop_filter": "direct",
                "tracking_days": "15",
            })
            self.assertEqual(response.status_code, 302)
            html = self.client.get("/").get_data(as_text=True)
        date_search.assert_not_called()
        self.assertIn("Seguir esta ruta durante el mes", html)
        self.assertEqual(html.count('class="btn-follow"'), 1)
        self.assertNotIn("Seguir precio", html)

        with mock.patch.object(app_module, "run_check_for_search", return_value={}) as check:
            response = self.client.post("/searches/create", data={
                "csrf_token": TOKEN, "origin": "Bogotá, Colombia (BOG)",
                "destination": "Cali, Colombia (CLO)", "view_mode": "month",
                "travel_date": "", "travel_month": month_label, "stop_filter": "direct",
                "tracking_days": "15",
            })
        self.assertEqual(response.status_code, 302)
        check.assert_called_once()
        conn = get_connection(config.DB_PATH)
        try:
            rows = conn.execute(
                "SELECT * FROM searches WHERE user_id = ?", (self.user["id"],)
            ).fetchall()
        finally:
            conn.close()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["travel_date"], "")
        self.assertEqual(rows[0]["travel_month"], travel_day.strftime("%Y-%m"))
        with mock.patch.object(app_module, "run_check_for_search") as duplicate_check:
            response = self.client.post("/searches/create", data={
                "csrf_token": TOKEN, "origin": "Bogotá, Colombia (BOG)",
                "destination": "Cali, Colombia (CLO)", "view_mode": "month",
                "travel_date": "", "travel_month": month_label, "stop_filter": "direct",
                "tracking_days": "15",
            })
        self.assertEqual(response.status_code, 302)
        duplicate_check.assert_not_called()
        with self.client.session_transaction() as sess:
            flashes = sess.get("_flashes", [])
        self.assertTrue(any("para ese mes" in message for _, message in flashes))

    def test_follow_tracks_exact_date_not_cheaper_month_day(self):
        exact = {
            "provider_id": "google_flights", "provider_name": "Google Flights",
            "flight_date": self.iso, "price": 400000.0, "currency": "COP", "is_direct": True,
            "stops_count": 0, "layover_info": "Directo (sin escalas)", "airline": "Wingo",
            "departure_time": "08:00", "arrival_time": "09:10", "duration": "1h 10m",
            "deep_link": "https://example.com/exacta",
        }
        other = (datetime.now() + timedelta(days=28)).strftime("%Y-%m-%d")
        cheap = {
            "flight_date": other, "day_number": 8, "weekday_name": "Mar", "price": 90000.0,
            "currency": "COP", "is_direct": True, "stops_count": 0, "layover_info": "Directo",
            "provider_id": "google_flights", "provider_name": "Google Flights", "airline": "LATAM",
            "deep_link": "https://example.com/otro-dia",
        }
        with mock.patch.object(scheduler_task, "search_flights_for_date", return_value=[exact]), \
             mock.patch.object(scheduler_task, "generate_monthly_calendar_offers", return_value=[cheap, dict(cheap, flight_date=self.iso, price=400000.0, deep_link="https://example.com/exacta")]), \
             mock.patch.object(notifier, "deliver_email", return_value=False) as mail:
            r = self.client.post("/searches/create", data={
                "csrf_token": TOKEN, "view_mode": "date",
                "origin": "Bogotá, Colombia (BOG)", "destination": "Cali, Colombia (CLO)",
                "travel_date": self.iso, "travel_month": "", "stop_filter": "direct", "tracking_days": "15",
            })
        self.assertEqual(r.status_code, 302)
        conn = get_connection(config.DB_PATH)
        try:
            search = dict(conn.execute("SELECT * FROM searches WHERE user_id = ?", (self.user["id"],)).fetchone())
            alerts = [dict(a) for a in conn.execute("SELECT * FROM alerts WHERE user_id = ?", (self.user["id"],))]
        finally:
            conn.close()
        self.assertEqual(search["travel_date"], self.iso)
        self.assertEqual(search["best_flight_date"], self.iso)
        self.assertEqual(search["best_price"], 400000.0)
        self.assertEqual(search["best_url"], "https://example.com/exacta")
        self.assertTrue(alerts)
        self.assertTrue(all(a["flight_date"] == self.iso for a in alerts))
        self.assertTrue(all("otro-dia" not in (a["deep_link"] or "") for a in alerts))
        mail.assert_called()


if __name__ == "__main__":
    unittest.main()
