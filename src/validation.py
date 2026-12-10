"""Checks form data for offers (US03) and user registration."""
import re
from datetime import date, datetime
from math import isfinite
from .locations import (
    COUNTRIES,
    COUNTRY_CITIES,
    ORIGIN_CITIES,
    get_city_iata_codes,
    get_iata_location,
    normalize_text,
)
from .db import infer_offer_tags, normalize_tags_csv

TRIP_TYPES = ["plażowy", "aktywny", "miejski"]
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_ALLOWED_COUNTRIES = {normalize_text(name): name for name in COUNTRIES}
_ALLOWED_ORIGINS = {normalize_text(city): city for city in ORIGIN_CITIES}
_ALLOWED_DESTINATIONS_BY_COUNTRY = {
    country: {normalize_text(city): city for city in cities}
    for country, cities in COUNTRY_CITIES.items()
}
_FLIGHT_FIELDS = ("number", "origin", "destination", "departure", "arrival")



def validate_search_dates(start_str, end_str):
    """Validate optional catalog search dates (no past dates, end strictly after start)."""
    today = date.today()
    parsed_start = None
    parsed_end = None

    if start_str:
        parsed_start = date.fromisoformat(start_str)
        if parsed_start < today:
            return "Data wyjazdu nie może być w przeszłości."

    if end_str:
        parsed_end = date.fromisoformat(end_str)
        if parsed_end < today:
            return "Data powrotu nie może być w przeszłości."

    if parsed_start and parsed_end and parsed_end <= parsed_start:
        return "Data powrotu musi być późniejsza niż data wyjazdu."

    return None


def validate_offer(form, require_future=False):
    """Return (data, errors). If errors is empty, data is safe to save."""
    errors = []

    raw_origin = form.get("origin", "").strip()
    raw_country = form.get("country", "").strip()
    raw_destination = form.get("destination", "").strip()
    start_date = form.get("start_date", "").strip()
    end_date = form.get("end_date", "").strip()
    price = form.get("price", "").strip()
    seats = form.get("seats", "").strip()
    trip_type = form.get("trip_type", "").strip()

    canonical_origin = _ALLOWED_ORIGINS.get(normalize_text(raw_origin))
    if not raw_origin:
        errors.append("Miejsce wyjazdu (Skąd) jest wymagane.")
    elif not canonical_origin:
        errors.append("Wybierz poprawne miasto wyjazdu z lotniskiem.")

    canonical_country = _ALLOWED_COUNTRIES.get(normalize_text(raw_country))
    if not raw_country:
        errors.append("Kraj docelowy jest wymagany.")
        errors.append("Wybierz kraj z listy.")
    elif not canonical_country:
        errors.append("Wybierz kraj z listy.")

    canonical_destination = None
    if not raw_destination:
        errors.append("Kierunek (Dokąd) jest wymagany.")
    elif canonical_country:
        allowed_dests = _ALLOWED_DESTINATIONS_BY_COUNTRY.get(canonical_country, {})
        canonical_destination = allowed_dests.get(normalize_text(raw_destination))
        if not canonical_destination:
            errors.append(f"Wybierz miasto z lotniskiem w kraju: {canonical_country}.")

    try:
        parsed_start = date.fromisoformat(start_date)
        parsed_end = date.fromisoformat(end_date)

        if require_future and parsed_start <= date.today():
            errors.append("Data wyjazdu nowej oferty musi przypadać najwcześniej od jutra.")

        if parsed_end <= parsed_start:
            errors.append("Data powrotu musi być późniejsza niż data wyjazdu.")
    except ValueError:
        errors.append("Podaj poprawne daty wyjazdu i powrotu.")

    try:
        price = float(price)
        if not isfinite(price) or price <= 0:
            errors.append("Cena musi być większa od zera.")
    except ValueError:
        errors.append("Cena musi być liczbą.")

    try:
        seats = int(seats)
        if seats < 1:
            errors.append("Liczba miejsc musi wynosić co najmniej 1.")
    except ValueError:
        errors.append("Liczba miejsc musi być liczbą całkowitą.")

    if trip_type not in TRIP_TYPES:
        errors.append("Wybierz typ wyjazdu: plażowy, aktywny lub miejski.")

    resolved_origin = canonical_origin or raw_origin
    resolved_destination = canonical_destination or raw_destination
    resolved_country = canonical_country or raw_country

    raw_tags = form.get("tags", "").strip()
    resolved_tags = normalize_tags_csv(raw_tags) or infer_offer_tags(
        resolved_destination,
        resolved_country,
        trip_type,
        start_date,
        end_date,
    )

    origin_codes = (
        get_city_iata_codes("Polska", resolved_origin)
        if canonical_origin
        else []
    )
    dest_codes = (
        get_city_iata_codes(resolved_country, resolved_destination)
        if canonical_country and canonical_destination
        else []
    )

    data = {
        "origin": resolved_origin,
        "origin_airport_codes": ",".join(origin_codes),
        "destination": resolved_destination,
        "destination_airport_codes": ",".join(dest_codes),
        "country": resolved_country,
        "start_date": start_date,
        "end_date": end_date,
        "price": price,
        "seats": seats,
        "trip_type": trip_type,
        "tags": resolved_tags,
    }
    
    _validate_flight(form, data, errors, "flight", "Lot wylotowy", origin_codes, dest_codes, start_date)
    return_code = form.get("return_flight_destination", "").strip().upper()
    return_location = get_iata_location(return_code)
    return_destinations = [return_code] if return_location and return_location[0] == "Polska" else []
    _validate_flight(form, data, errors, "return_flight", "Lot powrotny", dest_codes, return_destinations, end_date)
    return data, errors


def _validate_flight(form, data, errors, prefix, label, origins, destinations, departure_date):
    flight = {field: form.get(f"{prefix}_{field}", "").strip() for field in _FLIGHT_FIELDS}
    for field in ("number", "origin", "destination"):
        flight[field] = flight[field].upper()
    data.update({f"{prefix}_{field}": value for field, value in flight.items()})
    if not any(flight.values()):
        return
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9 -]{1,14}", flight["number"]):
        errors.append(f"{label} — podaj poprawny numer lotu.")
    if flight["origin"] not in origins or flight["destination"] not in destinations:
        errors.append(f"{label} — lotniska muszą odpowiadać trasie wybranej w ofercie.")
    try:
        departure = datetime.fromisoformat(flight["departure"])
        arrival = datetime.fromisoformat(flight["arrival"]) if flight["arrival"] else None
        if (departure.tzinfo or departure.isoformat(timespec="minutes") != flight["departure"]
                or departure.date().isoformat() != departure_date
                or (arrival and (arrival.tzinfo or arrival.isoformat(timespec="minutes") != flight["arrival"]))):
            raise ValueError
    except ValueError:
        errors.append(f"{label} — sprawdź godziny lokalne i datę wylotu.")


def validate_registration(form):
    """Validate email, password (min 6 chars, >=1 letter, >=1 digit), and password confirmation."""
    errors = []

    email = form.get("email", "").strip().lower()
    password = form.get("password", "")
    password_confirm = form.get("password_confirm", "")

    if not email or not EMAIL_RE.match(email):
        errors.append("Podaj poprawny adres e-mail.")

    has_letter = any(ch.isalpha() for ch in password)
    has_digit = any(ch.isdigit() for ch in password)
    if len(password) < 6 or not has_letter or not has_digit:
        errors.append("Hasło musi mieć co najmniej 6 znaków oraz zawierać przynajmniej jedną literę i jedną cyfrę.")

    if password != password_confirm:
        errors.append("Hasła nie są identyczne.")

    data = {"email": email, "password": password}
    return data, errors
