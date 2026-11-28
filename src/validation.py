"""Checks form data for offers (US03) and user registration."""
import re
from datetime import date
from math import isfinite

TRIP_TYPES = ["plażowy", "aktywny", "miejski"]
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def validate_offer(form, require_future=True):
    """Return (data, errors). If errors is empty, data is safe to save."""
    errors = []

    origin = form.get("origin", "").strip()
    destination = form.get("destination", "").strip()
    start_date = form.get("start_date", "").strip()
    end_date = form.get("end_date", "").strip()
    price = form.get("price", "").strip()
    seats = form.get("seats", "").strip()
    trip_type = form.get("trip_type", "").strip()

    if not origin:
        errors.append("Miejsce wyjazdu (Skąd) jest wymagane.")

    if not destination:
        errors.append("Kierunek (Dokąd) jest wymagany.")

    parsed_start = None
    parsed_end = None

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

    data = {
        "origin": origin,
        "destination": destination,
        "start_date": start_date,
        "end_date": end_date,
        "price": price,
        "seats": seats,
        "trip_type": trip_type,
    }
    return data, errors

def validate_search_dates(date_from: str, date_to: str) -> list[str]:
    """Validate optional catalog search dates (no past dates allowed)."""
    errors = []
    today = date.today()
    d_from = None
    d_to = None

    date_from = (date_from or "").strip()
    date_to = (date_to or "").strip()

    if date_from:
        try:
            d_from = date.fromisoformat(date_from)
            if d_from < today:
                errors.append("Data wyjazdu w wyszukiwarce nie może być z przeszłości.")
        except ValueError:
            errors.append("Nieprawidłowy format daty wyjazdu.")

    if date_to:
        try:
            d_to = date.fromisoformat(date_to)
            if d_to < today:
                errors.append("Data powrotu w wyszukiwarce nie może być z przeszłości.")
        except ValueError:
            errors.append("Nieprawidłowy format daty powrotu.")

    if d_from and d_to and d_to <= d_from:
        errors.append("Data powrotu musi być późniejsza niż data wyjazdu.")

    return errors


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