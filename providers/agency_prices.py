"""Precios de referencia de agencias vía la Data API de Travelpayouts (Aviasales).

Una sola petición por ruta y mes (`grouped_prices`), con caché. Si no hay token,
la respuesta viene vacía o la red falla, no se añade nada y la búsqueda de
Google sigue igual. Estos precios no alimentan alertas ni el seguimiento:
pueden tener horas o días de atraso.
"""
from __future__ import annotations

import logging
import re
import threading
import time

import requests

import config

_log = logging.getLogger("vuelos")

GROUPED_PRICES_URL = "https://api.travelpayouts.com/aviasales/v3/grouped_prices"
AGENCY_TIMEOUT_SECONDS = 3.0
# El origen ya guarda la tarifa entre 48 h y varios días. Seis horas evita
# repetir la misma petición en cada visita sin dejar el dato congelado una semana.
CACHE_TTL_SECONDS = 6 * 3600.0
EMPTY_TTL_SECONDS = 10 * 60.0
# Por debajo de esto no es una tarifa de vuelo en COP (basura o otra moneda).
MIN_PRICE_COP = 10_000.0

_CACHE: dict[tuple[str, str, str], tuple[float, float, dict[str, dict]]] = {}
_CACHE_LOCK = threading.Lock()
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_MONTH_RE = re.compile(r"\d{4}-\d{2}")
_IATA_RE = re.compile(r"[A-Z]{3}")


def clear_cache() -> None:
    with _CACHE_LOCK:
        _CACHE.clear()


def _cache_get(key: tuple[str, str, str]) -> dict[str, dict] | None:
    with _CACHE_LOCK:
        hit = _CACHE.get(key)
        if not hit:
            return None
        stored, ttl, data = hit
        if time.time() - stored >= ttl:
            _CACHE.pop(key, None)
            return None
        return {day: dict(info) for day, info in data.items()}


def _cache_put(key: tuple[str, str, str], data: dict[str, dict]) -> None:
    ttl = CACHE_TTL_SECONDS if data else EMPTY_TTL_SECONDS
    with _CACHE_LOCK:
        _CACHE[key] = (time.time(), ttl, data)


def _as_price(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        price = float(value)
    except (TypeError, ValueError):
        return None
    if price < MIN_PRICE_COP:
        return None
    return price


def parse_grouped_prices(payload) -> dict[str, dict]:
    """Día YYYY-MM-DD → {price}. Solo ida y en COP.

    Los ida y vuelta se descartan: no se pueden comparar con el precio de solo ida de Google.
    """
    if not isinstance(payload, dict) or payload.get("success") is False:
        return {}
    currency = str(payload.get("currency") or "cop").strip().lower()
    if currency != "cop":
        return {}
    data = payload.get("data")
    if not isinstance(data, dict):
        return {}

    parsed: dict[str, dict] = {}
    for raw_day, ticket in data.items():
        tickets = ticket if isinstance(ticket, list) else [ticket]
        for item in tickets:
            if not isinstance(item, dict) or item.get("return_at"):
                continue
            price = _as_price(item.get("price"))
            if price is None:
                continue
            day = str(raw_day)[:10]
            if not _DATE_RE.fullmatch(day):
                departure = str(item.get("departure_at") or "")[:10]
                day = departure if _DATE_RE.fullmatch(departure) else ""
            if not day:
                continue
            current = parsed.get(day)
            if current and current["price"] <= price:
                continue
            parsed[day] = {"price": price}
    return parsed


def _http_get(url: str, params: dict, headers: dict, timeout: float):
    # trust_env respeta el proxy de salida de PythonAnywhere gratis.
    session = requests.Session()
    session.trust_env = True
    return session.get(url, params=params, headers=headers, timeout=timeout)


def fetch_agency_month(
    origin: str,
    destination: str,
    year_month: str,
    deadline: float | None = None,
) -> dict[str, dict]:
    """Precio más bajo de cada día del mes. Nunca lanza: si falla, devuelve {}."""
    origin = (origin or "").strip().upper()
    destination = (destination or "").strip().upper()
    year_month = (year_month or "").strip()
    if (
        not _IATA_RE.fullmatch(origin)
        or not _IATA_RE.fullmatch(destination)
        or origin == destination
        or not _MONTH_RE.fullmatch(year_month)
    ):
        return {}

    key = (origin, destination, year_month)
    cached = _cache_get(key)
    if cached is not None:
        return cached
    token = config.TRAVELPAYOUTS_TOKEN
    if not token:
        return {}
    if deadline is not None and time.time() >= deadline:
        return {}

    try:
        response = _http_get(
            GROUPED_PRICES_URL,
            params={
                "origin": origin,
                "destination": destination,
                "departure_at": year_month,
                "group_by": "departure_at",
                "currency": "cop",
                "market": "co",
            },
            headers={
                "X-Access-Token": token,
                "Accept": "application/json",
            },
            timeout=AGENCY_TIMEOUT_SECONDS,
        )
        if getattr(response, "status_code", 0) != 200:
            raise RuntimeError(f"HTTP {getattr(response, 'status_code', '-')}")
        parsed = parse_grouped_prices(response.json())
    except Exception as exc:
        _log.warning(
            "Travelpayouts no respondió (%s-%s %s): %s",
            origin, destination, year_month, type(exc).__name__,
        )
        _cache_put(key, {})
        return {}

    _cache_put(key, parsed)
    return {day: dict(info) for day, info in parsed.items()}


def aviasales_search_url(origin: str, destination: str, flight_date: str) -> str:
    """Búsqueda de solo ida en Aviasales para la línea de referencia."""
    parts = (flight_date or "")[:10].split("-")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        return "https://www.aviasales.com/"
    return (
        f"https://www.aviasales.com/search/{origin.upper()}{parts[2]}{parts[1]}{destination.upper()}1"
        f"?currency=cop"
    )


def _google_floor(group: list | None) -> float | None:
    """Precio de Google más bajo del conjunto que se muestra (mes o fecha exacta)."""
    prices = []
    for item in group or []:
        if not isinstance(item, dict):
            continue
        price = _as_price(item.get("price"))
        if price is not None:
            prices.append(price)
    return min(prices) if prices else None


def _apply_hint(
    item: dict,
    origin: str,
    destination: str,
    by_day: dict[str, dict],
    floor: float | None,
) -> None:
    """Añade `agency_hint` solo si la agencia es más barata que el mínimo de Google del conjunto."""
    item.pop("agency_hint", None)
    if floor is None:
        return
    flight_date = str(item.get("flight_date") or "")[:10]
    day = by_day.get(flight_date) if flight_date else None
    if not day or day["price"] >= floor:
        return
    item["agency_hint"] = {
        "price": day["price"],
        "url": aviasales_search_url(origin, destination, flight_date),
    }


def annotate_results(
    origin: str,
    destination: str,
    *groups: list | None,
    deadline: float | None = None,
) -> None:
    """Marca ofertas y días del mes. No cambia `price` y no propaga errores."""
    months: list[str] = []
    for group in groups:
        for item in group or []:
            if not isinstance(item, dict):
                continue
            month = str(item.get("flight_date") or "")[:7]
            if _MONTH_RE.fullmatch(month) and month not in months:
                months.append(month)

    by_day: dict[str, dict] = {}
    for month in months:
        try:
            by_day.update(fetch_agency_month(origin, destination, month, deadline=deadline))
        except Exception as exc:
            _log.warning(
                "Precios de agencias omitidos (%s-%s %s): %s",
                origin, destination, month, type(exc).__name__,
            )

    orig = (origin or "").upper()
    dest = (destination or "").upper()
    for group in groups:
        floor = _google_floor(group)
        for item in group or []:
            if not isinstance(item, dict):
                continue
            try:
                _apply_hint(item, orig, dest, by_day, floor)
            except Exception:
                item.pop("agency_hint", None)


def annotate_searches(searches: list[dict] | None, budget_seconds: float = 4.0) -> None:
    """Anota las rutas ya guardadas. El presupuesto evita frenar el tablero si hay varias."""
    if not searches:
        return
    deadline = time.time() + budget_seconds
    for search in searches:
        if not isinstance(search, dict):
            continue
        try:
            annotate_results(
                search.get("origin_iata") or "",
                search.get("destination_iata") or "",
                search.get("offers") or [],
                search.get("monthly_calendar") or [],
                deadline=deadline,
            )
        except Exception as exc:
            _log.warning("Precios de agencias omitidos en el tablero: %s", type(exc).__name__)
