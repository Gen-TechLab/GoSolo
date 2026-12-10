"""Database layer: everything that talks to SQLite lives here (US01, US03)."""
import os
import sqlite3
from contextlib import closing
from decimal import Decimal


DB_PATH = os.environ.get("DATABASE", "gosolo.db")
_FLIGHT_FIELDS = tuple(
    f"{prefix}_{field}"
    for prefix in ("flight", "return_flight")
    for field in ("number", "origin", "destination", "departure", "arrival")
)

SAMPLE_OFFERS = [
    ("Warszawa", "Split", "Chorwacja", "2027-06-10", "2027-06-17", 2900, 20, "plażowy"),
    ("Kraków", "Rzym", "Włochy", "2027-04-02", "2027-04-06", 2100, 15, "miejski"),
    ("Katowice", "Poprad", "Słowacja", "2027-07-05", "2027-07-12", 1800, 12, "aktywny"),
]


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _has_column(conn, table_name, column_name):
    cols = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return any(col["name"] == column_name for col in cols)


def init_db():
    """Create tables if they do not exist, migrate existing schema, and add sample offers once."""
    conn = get_conn()
    conn.execute("BEGIN IMMEDIATE")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            email         TEXT    NOT NULL UNIQUE,
            password_hash TEXT    NOT NULL,
            created_at    TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS offers (
            id                        INTEGER PRIMARY KEY AUTOINCREMENT,
            origin                    TEXT    NOT NULL DEFAULT 'Warszawa',
            origin_airport_codes      TEXT    NOT NULL DEFAULT '',
            destination               TEXT    NOT NULL,
            destination_airport_codes TEXT    NOT NULL DEFAULT '',
            country                   TEXT    NOT NULL DEFAULT '',
            start_date                TEXT    NOT NULL,
            end_date                  TEXT    NOT NULL,
            price                     REAL    NOT NULL,
            seats                     INTEGER NOT NULL,
            trip_type                 TEXT    NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS reservations (
            id INTEGER PRIMARY KEY,
            offer_id INTEGER NOT NULL REFERENCES offers(id),
            user_id INTEGER REFERENCES users(id),
            participants INTEGER NOT NULL CHECK (participants > 0),
            total_grosz INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'confirmed', 'cancelled')),
            payment_status TEXT NOT NULL DEFAULT 'unpaid'
                CHECK (payment_status IN ('unpaid', 'deposit', 'paid'))
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS reservations_offer ON reservations(offer_id)")

    if not _has_column(conn, "offers", "origin"):
        conn.execute("ALTER TABLE offers ADD COLUMN origin TEXT NOT NULL DEFAULT 'Warszawa'")

    if not _has_column(conn, "offers", "country"):
        conn.execute("ALTER TABLE offers ADD COLUMN country TEXT NOT NULL DEFAULT ''")
        for offer in conn.execute("SELECT id, destination FROM offers").fetchall():
            country, separator, city = offer["destination"].partition(" - ")
            if separator and country.strip() and city.strip():
                conn.execute(
                    "UPDATE offers SET country = ?, destination = ? WHERE id = ?",
                    (country.strip(), "Poprad" if offer["destination"] == "Słowacja - Tatry" else city.strip(), offer["id"]),
                )

    if not _has_column(conn, "offers", "origin_airport_codes"):
        conn.execute("ALTER TABLE offers ADD COLUMN origin_airport_codes TEXT NOT NULL DEFAULT ''")

    if not _has_column(conn, "offers", "destination_airport_codes"):
        conn.execute("ALTER TABLE offers ADD COLUMN destination_airport_codes TEXT NOT NULL DEFAULT ''")
        
    for column in _FLIGHT_FIELDS:
        if not _has_column(conn, "offers", column):
            conn.execute(f"ALTER TABLE offers ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")

    if not _has_column(conn, "reservations", "payment_status"):
        conn.execute(
            "ALTER TABLE reservations ADD COLUMN payment_status TEXT NOT NULL DEFAULT 'unpaid' "
            "CHECK (payment_status IN ('unpaid', 'deposit', 'paid'))"
        )

    if not _has_column(conn, "reservations", "user_id"):
        conn.execute("ALTER TABLE reservations ADD COLUMN user_id INTEGER REFERENCES users(id)")

    if not _has_column(conn, "reservations", "deposit_grosz"):
        conn.execute(
            "ALTER TABLE reservations ADD COLUMN deposit_grosz INTEGER "
            "CHECK (deposit_grosz > 0 AND deposit_grosz < total_grosz)"
        )

    conn.execute("CREATE INDEX IF NOT EXISTS reservations_user ON reservations(user_id)")

    count = conn.execute("SELECT COUNT(*) FROM offers").fetchone()[0]
    if count == 0:
        conn.executemany(
            "INSERT INTO offers (origin, destination, country, start_date, end_date, price, seats, trip_type) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            SAMPLE_OFFERS,
        )
    conn.commit()
    conn.close()


def create_user(email, password_hash):
    with closing(get_conn()) as conn, conn:
        try:
            cur = conn.execute(
                "INSERT INTO users (email, password_hash) VALUES (?, ?)",
                (email, password_hash),
            )
            return cur.lastrowid
        except sqlite3.IntegrityError:
            return None


def get_user_by_email(email):
    with closing(get_conn()) as conn:
        return conn.execute(
            "SELECT * FROM users WHERE lower(email) = lower(?)",
            (email,),
        ).fetchone()


def list_offers():
    conn = get_conn()
    rows = conn.execute("SELECT * FROM offers ORDER BY start_date").fetchall()
    conn.close()
    return rows


def get_offer(offer_id):
    conn = get_conn()
    row = conn.execute("SELECT * FROM offers WHERE id = ?", (offer_id,)).fetchone()
    conn.close()
    return row


def add_offer(data):
    payload = {
        **dict.fromkeys(_FLIGHT_FIELDS),
        "origin_airport_codes": "",
        "destination_airport_codes": "",
        **data,
    }
    conn = get_conn()
    conn.execute(
        "INSERT INTO offers ("
        "origin, origin_airport_codes, destination, destination_airport_codes, "
        "country, start_date, end_date, price, seats, trip_type, "
        + ", ".join(_FLIGHT_FIELDS) +
        ") VALUES ("
        ":origin, :origin_airport_codes, :destination, :destination_airport_codes, "
        ":country, :start_date, :end_date, :price, :seats, :trip_type, "
        + ", ".join(f"COALESCE(:{field}, '')" for field in _FLIGHT_FIELDS) +
        ")",
        payload,
    )
    conn.commit()
    conn.close()


def update_offer(offer_id, data):
    payload = {
        **dict.fromkeys(_FLIGHT_FIELDS),
        "origin_airport_codes": "",
        "destination_airport_codes": "",
        **data,
        "id": offer_id,
    }
    conn = get_conn()
    result = conn.execute(
        "UPDATE offers SET "
        "origin = :origin, "
        "origin_airport_codes = :origin_airport_codes, "
        "destination = :destination, "
        "destination_airport_codes = :destination_airport_codes, "
        "country = :country, "
        "start_date = :start_date, "
        "end_date = :end_date, "
        "price = :price, "
        "seats = :seats, "
        "trip_type = :trip_type, "
        + ", ".join(f"{field} = COALESCE(:{field}, {field})" for field in _FLIGHT_FIELDS) +
        " WHERE id = :id AND :seats >= COALESCE(("
        "SELECT SUM(participants) FROM reservations WHERE offer_id = :id AND status != 'cancelled'"
        "), 0)",
        payload,
    )
    conn.commit()
    conn.close()
    return result.rowcount == 1


def delete_offer(offer_id):
    with closing(get_conn()) as conn, conn:
        result = conn.execute(
            "DELETE FROM offers WHERE id = ? AND NOT EXISTS "
            "(SELECT 1 FROM reservations WHERE offer_id = offers.id)", (offer_id,)
        )
        return result.rowcount == 1


AVAILABLE_OFFERS = """
    SELECT offers.*, seats - COALESCE((
        SELECT SUM(participants) FROM reservations
        WHERE offer_id = offers.id AND status != 'cancelled'
    ), 0) AS available_seats
    FROM offers
"""


def catalog_offers():
    with closing(get_conn()) as conn:
        return conn.execute(AVAILABLE_OFFERS + " ORDER BY start_date").fetchall()


def popular_offers(limit=3):
    with closing(get_conn()) as conn:
        return conn.execute(
            f"SELECT * FROM ({AVAILABLE_OFFERS}) WHERE available_seats > 0 "
            "ORDER BY (seats - available_seats) DESC, start_date ASC LIMIT ?",
            (limit,),
        ).fetchall()


def bookable_offer(offer_id):
    with closing(get_conn()) as conn:
        return conn.execute(AVAILABLE_OFFERS + " WHERE offers.id = ?", (offer_id,)).fetchone()


def create_reservation(offer_id, participants, user_id=None):
    with closing(get_conn()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        offer = conn.execute(
            AVAILABLE_OFFERS + " WHERE offers.id = ?", (offer_id,)
        ).fetchone()
        if offer is None or not 1 <= participants <= offer["available_seats"]:
            return None
        unit_grosz = round(Decimal(str(offer["price"])) * 100)
        reservation = conn.execute(
            "INSERT INTO reservations (offer_id, user_id, participants, total_grosz) VALUES (?, ?, ?, ?)",
            (offer_id, user_id, participants, unit_grosz * participants),
        )
        return reservation.lastrowid, unit_grosz * participants


def list_reservations():
    with closing(get_conn()) as conn:
        return conn.execute(
            "SELECT reservations.*, offers.origin, offers.destination, users.email AS user_email "
            "FROM reservations "
            "JOIN offers ON offers.id = reservations.offer_id "
            "LEFT JOIN users ON users.id = reservations.user_id "
            "ORDER BY reservations.id DESC"
        ).fetchall()


def list_user_reservations(user_id):
    with closing(get_conn()) as conn:
        return conn.execute(
            "SELECT reservations.*, offers.origin, offers.destination, offers.start_date, offers.end_date "
            "FROM reservations "
            "JOIN offers ON offers.id = reservations.offer_id "
            "WHERE reservations.user_id = ? "
            "ORDER BY reservations.id DESC",
            (user_id,),
        ).fetchall()


def update_reservation_status(reservation_id, status):
    with closing(get_conn()) as conn, conn:
        result = conn.execute(
            "UPDATE reservations SET status = ? WHERE id = ? AND status != 'cancelled'",
            (status, reservation_id),
        )
        return result.rowcount == 1


def cancel_user_reservation(reservation_id, user_id):
    with closing(get_conn()) as conn, conn:
        reservation = conn.execute(
            "UPDATE reservations SET status = 'cancelled' "
            "WHERE id = ? AND user_id = ? "
            "RETURNING payment_status",
            (reservation_id, user_id),
        ).fetchone()
        return reservation


def update_payment_status(reservation_id, status, deposit_grosz=None):
    with closing(get_conn()) as conn, conn:
        result = conn.execute(
            "UPDATE reservations SET payment_status = :status, deposit_grosz = "
            "CASE WHEN :status = 'deposit' THEN COALESCE(:deposit, deposit_grosz) END "
            "WHERE id = :id AND (:deposit IS NULL OR :deposit < total_grosz) "
            "RETURNING id",
            {"status": status, "deposit": deposit_grosz, "id": reservation_id},
        ).fetchone()
        if result:
            return True
        exists = conn.execute(
            "SELECT 1 FROM reservations WHERE id = ?", (reservation_id,)
        ).fetchone()
        return False if exists else None
