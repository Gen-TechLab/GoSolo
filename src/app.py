"""GoSolo Flask app. Run with `python -m src.app`."""
import mimetypes
import os
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from functools import wraps
from pathlib import Path
from secrets import compare_digest, token_urlsafe
from urllib.parse import urlparse

from flask import Flask, abort, flash, redirect, render_template, request, session, url_for
from itsdangerous import BadData
from werkzeug.security import check_password_hash, generate_password_hash

from . import db
from .flights import origin_matches
from .locations import (
    COUNTRIES, COUNTRY_CODES, COUNTRY_CITIES, ORIGIN_CITIES,
    destination_matches, normalize_text,
)
from .offer_flights import apply_flight, default_query, find_offer_flights, selection_serializer
from .recommendations import MAX_PROMPT_LENGTH, RecommendationsUnavailable, recommend, recommend_by_tags
from .validation import TRIP_TYPES, validate_offer, validate_registration, validate_search_dates



mimetypes.add_type("image/webp", ".webp")
app = Flask(__name__, root_path=str(Path(__file__).resolve().parent))
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-change-me")


@app.template_filter("pln")
def format_pln(grosz):
    return f"{grosz // 100:,}".replace(",", "\u00a0") + f",{grosz % 100:02d} zł"

AGENT_LOGIN = os.environ.get("AGENT_LOGIN", "agent")
AGENT_PASSWORD = os.environ.get("AGENT_PASSWORD", "agent123")


def _is_safe_next_url(target):
    if not target:
        return False
    parsed = urlparse(target)
    return parsed.scheme == "" and parsed.netloc == "" and target.startswith("/") and not target.startswith("//")


def login_required(view):
    """US02: block the admin panel for users who are not logged in as agent."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not session.get("agent"):
            flash("Zaloguj się jako agent, aby wejść do panelu agenta.")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapper




@app.context_processor
def inject_location_data():
    return {
        "countries": COUNTRIES,
        "country_cities": COUNTRY_CITIES,
        "origin_cities": ORIGIN_CITIES,
    }

# ---------- US01: catalog for clients ----------
@app.route("/", methods=["GET", "POST"])
def catalog():
    filters = request.args
    today_iso = date.today().isoformat()
    origin = normalize_text(filters.get("origin", ""))
    raw_origin = filters.get("origin", "").strip()
    origin_warning = None
    if raw_origin and normalize_text(raw_origin) in COUNTRY_CODES:
        origin_warning = "Wpisz miasto lub kod IATA, nie kraj."
    destination = normalize_text(filters.get("destination", ""))
    start = filters.get("start", "").strip()
    end = filters.get("end", "").strip()
    max_price = filters.get("max_price", "").strip()
    try:
        start_norm = date.fromisoformat(start).isoformat() if start else ""
        end_norm = date.fromisoformat(end).isoformat() if end else ""
        price = Decimal(max_price) if max_price else None
        if price is not None and (not price.is_finite() or price < 0):
            raise ValueError
        date_error = validate_search_dates(start_norm, end_norm)
        if date_error:
            return render_template(
                "catalog.html",
                offers=[],
                popular=db.popular_offers(3),
                filters=filters,
                today_iso=today_iso,
                origin_warning=origin_warning,
                error=date_error,
            ), 400
    except (ValueError, InvalidOperation):
        return render_template(
            "catalog.html",
            offers=[],
            popular=db.popular_offers(3),
            filters=filters,
            today_iso=today_iso,
            origin_warning=origin_warning,
            error="Podaj prawidłowy zakres dat i cenę.",
        ), 400

    offers = [
        offer for offer in db.catalog_offers()
        if origin_matches(origin, offer["origin"])
        and destination_matches(destination, offer["destination"], offer["country"])
        and (not start_norm or offer["start_date"] >= start_norm)
        and (not end_norm or offer["end_date"] <= end_norm)
        and (price is None or Decimal(str(offer["price"])) <= price)
        and (filters.get("available") != "1" or offer["available_seats"] > 0)
    ]
    ai_key = os.environ.get("OPENAI_API_KEY", "").strip()
    preferences, recommendations, ai_error = "", None, ""
    diagnostic = ""
    status = 200
    if request.method == "POST":
        request.max_content_length = 8192
        preferences = request.form.get("preferences", "").strip()
        if not 1 <= len(preferences) <= MAX_PROMPT_LENGTH:
            ai_error, status = "Opisz swój wyjazd w maksymalnie 600 znakach.", 400
        elif not ai_key:
            diagnostic = "OPENAI_API_KEY not configured; tag fallback"
            recommendations = recommend_by_tags(preferences, offers)
            if not recommendations:
                ai_error, status = "Doradca AI jest chwilowo niedostępny.", 503
        else:
            try:
                recommendations = recommend(preferences, offers, ai_key)
            except RecommendationsUnavailable as exc:
                diagnostic = f"{exc.diagnostic}; tag fallback" if exc.diagnostic else "tag fallback"
                recommendations = recommend_by_tags(preferences, offers)
                if not recommendations:
                    ai_error = {
                        "credentials": "OpenAI odrzuciło klucz API. Sprawdź konfigurację doradcy.",
                        "permissions": "OpenAI odmówiło dostępu. Sprawdź uprawnienia do Responses API i GPT-5 mini.",
                        "billing": "Wyczerpano środki lub limit wydatków OpenAI API.",
                        "rate_limit": "Przekroczono limit zapytań do OpenAI. Spróbuj ponownie za chwilę.",
                    }.get(exc.reason, "Doradca AI jest chwilowo niedostępny. Spróbuj ponownie później.")
                    status = 503
    headers = {}
    if diagnostic and request.remote_addr in ("127.0.0.1", "::1"):
        headers["X-GoSolo-AI-Status"] = diagnostic
    return render_template(
        "catalog.html",
        offers=offers,
        popular=db.popular_offers(3),
        filters=filters,
        today_iso=today_iso,
        origin_warning=origin_warning,
        ai_enabled=True,
        ai_error=ai_error,
        preferences=preferences[:MAX_PROMPT_LENGTH],
        max_prompt_length=MAX_PROMPT_LENGTH,
        recommendations=recommendations,
    ), status, headers


@app.route("/offers/<int:offer_id>/reserve", methods=["GET", "POST"])
def reserve_offer(offer_id):
    offer = db.bookable_offer(offer_id)
    if offer is None:
        abort(404)

    user_id = session.get("user_id")
    is_agent = bool(session.get("agent"))
    if not user_id and not is_agent:
        flash("Zaloguj się lub zarejestruj, aby zarezerwować wycieczkę.")
        return redirect(url_for("login", next=request.path))

    error = None
    if request.method == "POST":
        try:
            participants = int(request.form.get("participants", ""))
        except ValueError:
            participants = 0
        if participants < 1:
            error = "Podaj dodatnią liczbę uczestników."
        else:
            reservation = db.create_reservation(offer_id, participants, user_id=user_id)
            if reservation is not None:
                reservation_id, total = reservation
                flash(f"Zgłoszono rezerwację nr {reservation_id}. "
                      f"Łączna cena: {total // 100},{total % 100:02d} zł.")
                if user_id and not is_agent:
                    return redirect(url_for("my_reservations"))
                return redirect(url_for("catalog"))
            offer = db.bookable_offer(offer_id)
            if offer is None:
                abort(404)
            error = "Brak wystarczającej liczby wolnych miejsc."
    return render_template("reservation_form.html", offer=offer, error=error), 400 if error else 200


@app.route("/my-reservations")
def my_reservations():
    user_id = session.get("user_id")
    if not user_id:
        flash("Zaloguj się, aby zobaczyć swoje rezerwacje.")
        return redirect(url_for("login", next=url_for("my_reservations")))
    if "cancel_token" not in session:
        session["cancel_token"] = token_urlsafe()
    return render_template("my_reservations.html", reservations=db.list_user_reservations(user_id),
                           reservation_statuses=RESERVATION_STATUSES,
                           payment_statuses=PAYMENT_STATUSES)


@app.post("/my-reservations/<int:reservation_id>/cancel")
def cancel_reservation(reservation_id):
    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login", next=url_for("my_reservations")))
    token = session.get("cancel_token")
    if not token or not compare_digest(token.encode(), request.form.get("token", "").encode()):
        abort(400)
    reservation = db.cancel_user_reservation(reservation_id, user_id)
    if reservation is None:
        abort(404)
    message = "Rezerwacja została anulowana."
    if reservation["payment_status"] != "unpaid":
        message += " Skontaktuj się z biurem w sprawie rozliczenia wpłaty."
    flash(message)
    return redirect(url_for("my_reservations"))


# ---------- Client registration & login / logout ----------
@app.route("/register", methods=["GET", "POST"])
def register():
    data, errors = {}, []
    if request.method == "POST":
        data, errors = validate_registration(request.form)
        if not errors:
            if db.get_user_by_email(data["email"]) is not None:
                errors.append("Konto z tym adresem e-mail już istnieje.")
            else:
                user_id = db.create_user(data["email"], generate_password_hash(data["password"]))
                if user_id is None:
                    errors.append("Konto z tym adresem e-mail już istnieje.")
                else:
                    session.clear()
                    session["user_id"] = user_id
                    session["user_email"] = data["email"]
                    flash("Konto zostało utworzone. Jesteś zalogowany.")
                    return redirect(url_for("catalog"))
    return render_template("register.html", form_data=data, errors=errors), 400 if errors else 200


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    next_url = request.args.get("next") or request.form.get("next")
    if request.method == "POST":
        identifier = request.form.get("login", "").strip()
        password = request.form.get("password", "")

        if identifier == AGENT_LOGIN and password == AGENT_PASSWORD:
            session.clear()
            session["agent"] = True
            if _is_safe_next_url(next_url):
                return redirect(next_url)
            return redirect(url_for("admin"))

        user = db.get_user_by_email(identifier.lower())
        if user is not None and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["user_email"] = user["email"]
            flash("Zalogowano pomyślnie.")
            if _is_safe_next_url(next_url):
                return redirect(next_url)
            return redirect(url_for("catalog"))

        error = "Niepoprawny login, e-mail lub hasło."
    return render_template("login.html", error=error, next_url=next_url), 400 if error else 200


@app.route("/logout")
def logout():
    session.clear()
    flash("Wylogowano.")
    return redirect(url_for("catalog"))


# ---------- US03: offer management (agent only) ----------
@app.route("/admin")
@login_required
def admin():
    return render_template("admin.html", offers=db.list_offers(),
                           reservations=db.list_reservations(),
                           reservation_statuses=RESERVATION_STATUSES,
                           payment_statuses=PAYMENT_STATUSES)


RESERVATION_STATUSES = {
    "pending": "Zgłoszona", "confirmed": "Potwierdzona", "cancelled": "Anulowana",
}
PAYMENT_STATUSES = {"unpaid": "Nieopłacona", "deposit": "Zaliczka", "paid": "Opłacona"}


@app.post("/admin/reservations/<int:reservation_id>/status")
@login_required
def reservation_status(reservation_id):
    status = request.form.get("status")
    if status not in ("confirmed", "cancelled"):
        abort(400)
    if not db.update_reservation_status(reservation_id, status):
        flash("Nie można zmienić statusu tej rezerwacji.")
    return redirect(url_for("admin"))


@app.post("/admin/reservations/<int:reservation_id>/payment")
@login_required
def payment_status(reservation_id):
    status = request.form.get("status")
    if status not in PAYMENT_STATUSES:
        abort(400)
    deposit = None
    amount = request.form.get("deposit", "").strip().replace(",", ".")
    if status == "deposit" and amount:
        if re.fullmatch(r"[0-9]{1,17}(?:\.[0-9]{1,2})?", amount):
            deposit = int(Decimal(amount) * 100)
        if deposit is None or not 0 < deposit <= 2**63 - 1:
            flash("Podaj poprawną kwotę zaliczki z dokładnością do grosza.")
            return redirect(url_for("admin", _anchor=f"rezerwacja-{reservation_id}"))
    updated = db.update_payment_status(reservation_id, status, deposit)
    if updated is None:
        abort(404)
    flash("Zapisano płatność." if updated else "Zaliczka musi być niższa od wartości rezerwacji.")
    return redirect(url_for("admin", _anchor=f"rezerwacja-{reservation_id}"))


@app.route("/admin/new", methods=["GET", "POST"])
@login_required
def new_offer():
    tomorrow = date.today() + timedelta(days=1)
    data, errors = {"origin": "Warszawa"}, []
    flight_query, flight_options, flight_status = default_query("outbound", data), [], None
    if "flight_search_token" not in session:
        session["flight_search_token"] = token_urlsafe()
    if request.method == "POST":
        action = request.form.get("action")
        selection = request.form.get("selected_flight")
        if action in ("search_flights", "outbound_mode", "return_mode") or selection:
            token = request.form.get("flight_search_token", "")
            if not compare_digest(session["flight_search_token"].encode(), token.encode()):
                abort(400)
            data = request.form.to_dict()
            direction = "return" if request.form.get("search_direction") == "return" else "outbound"
            flight_query = default_query(direction, data)
            if selection:
                serializer = selection_serializer(app.secret_key, token)
                try:
                    flight = serializer.loads(selection, max_age=900)
                except BadData:
                    flight_status = "selection_expired"
                else:
                    number = apply_flight(data, flight, tomorrow)
                    if number:
                        flight_status = "selected"
                        flight_query = default_query(flight["direction"], data)
                        flash(f"Wybrano lot {number}.")
                    else:
                        flight_status = "selection_invalid"
            elif action == "search_flights":
                flight_query.update(
                    origin=request.form.get("search_origin", "").strip(),
                    destination=request.form.get(
                        "search_return_destination" if direction == "return" else "search_destination", ""
                    ).strip(),
                    date=request.form.get("search_date", "").strip(),
                )
                flight_status, options = find_offer_flights(
                    flight_query, tomorrow, data, os.environ.get("AERODATABOX_API_KEY", "").strip()
                )
                serializer = selection_serializer(app.secret_key, token)
                flight_options = [{**flight, "selection": serializer.dumps(flight)} for flight in options]
            else:
                flight_query = default_query("return" if action == "return_mode" else "outbound", data)
        else:
            flight_query = default_query(request.form.get("search_direction"), request.form)
            data, errors = validate_offer(request.form, require_future=True)
            if not errors:
                db.add_offer(data)
                flash("Dodano ofertę.")
                return redirect(url_for("admin"))
    return render_template("offer_form.html", offer=data, errors=errors,
                           trip_types=TRIP_TYPES, tomorrow_iso=tomorrow.isoformat(),
                           flight_query=flight_query, flight_options=flight_options,
                           flight_status=flight_status, title="Nowa oferta")


@app.route("/admin/<int:offer_id>/edit", methods=["GET", "POST"])
@login_required
def edit_offer(offer_id):
    offer = db.get_offer(offer_id)
    if offer is None:
        abort(404)
    data, errors = dict(offer), []
    if request.method == "POST":
        data, errors = validate_offer(request.form, require_future=False)
        if not errors and db.update_offer(offer_id, data):
            flash("Zapisano zmiany.")
            return redirect(url_for("admin"))
        if not errors:
            errors.append("Limit miejsc nie może być mniejszy od liczby zarezerwowanych miejsc.")
    return render_template("offer_form.html", offer=data, errors=errors,
                           trip_types=TRIP_TYPES, title="Edytuj ofertę")


@app.route("/admin/<int:offer_id>/delete", methods=["POST"])
@login_required
def delete_offer(offer_id):
    if db.get_offer(offer_id) is None:
        abort(404)
    if db.delete_offer(offer_id):
        flash("Usunięto ofertę.")
    else:
        flash("Nie można usunąć oferty powiązanej z rezerwacjami.")
    return redirect(url_for("admin"))


if __name__ == "__main__":
    db.init_db()
    app.run(debug=True)
