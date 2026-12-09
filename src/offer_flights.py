"""Search and select a scheduled flight for an agent's offer draft."""
from datetime import date

from itsdangerous import URLSafeTimedSerializer

from .flights import search_flights
from .locations import ORIGIN_CITIES, get_iata_location, normalize_city, normalize_text


_DETAIL_FIELDS = ("number", "origin", "destination", "departure", "arrival")


def _offer_route(offer):
    return ("Polska", offer.get("origin")), (offer.get("country"), offer.get("destination"))


def default_query(direction, offer):
    outbound_origin, outbound_destination = _offer_route(offer)
    if direction == "return":
        source, target = outbound_destination, outbound_origin
        preferred_source = offer.get("flight_destination", "")
        preferred_target = offer.get("return_flight_destination") or offer.get("flight_origin", "")
        return {
            "direction": direction,
            "origin": preferred_source if get_iata_location(preferred_source) == source else source[1] or "",
            "destination": preferred_target or target[1] or "",
            "date": offer.get("end_date", ""),
        }
    return {
        "direction": "outbound",
        "origin": offer.get("flight_origin") or outbound_origin[1] or "",
        "destination": offer.get("flight_destination") or outbound_destination[1] or "",
        "date": offer.get("start_date", ""),
    }


def find_offer_flights(query, tomorrow, offer, api_key):
    returning = query["direction"] == "return"
    outbound_origin, outbound_destination = _offer_route(offer)
    if returning:
        if not all(outbound_origin) or not all(outbound_destination):
            return "return_route", []
        defaults = default_query("return", offer)
        query["origin"] = defaults["origin"]
        query["destination"] = query["destination"] or defaults["destination"]
        airport = get_iata_location(query["destination"].upper())
        if airport:
            if airport[0] != "Polska":
                return "return_destination", []
        elif not any(normalize_city(city) == normalize_city(query["destination"]) for city in ORIGIN_CITIES):
            return "return_destination", []
    else:
        airport = get_iata_location(query["origin"].upper())
        if airport and airport[0] != "Polska":
            return "outbound_origin", []
    try:
        departure = date.fromisoformat(query["date"])
        if returning and departure <= date.fromisoformat(offer.get("start_date", "")):
            return "return_date", []
    except ValueError:
        return ("return_date" if returning else "invalid"), []
    if (departure < tomorrow or not 1 <= len(query["origin"]) <= 80
            or not 1 <= len(query["destination"]) <= 80):
        return "invalid", []

    status, results = search_flights(
        normalize_text(query["origin"]), normalize_text(query["destination"]), departure.isoformat(), api_key
    )
    options = []
    for flight in results:
        source = get_iata_location(flight["origin_code"])
        target = get_iata_location(flight["destination_code"])
        if not source or not target or not flight["number"]:
            continue
        if returning and (source != outbound_destination or target[0] != "Polska"):
            continue
        if not returning and source[0] != "Polska":
            continue
        options.append({
            "direction": query["direction"],
            "number": flight["number"], "origin": flight["origin_code"],
            "destination": flight["destination_code"], "departure": flight["departure"][:16],
            "arrival": f'{flight["arrival_date"]}T{flight["arrival_time"]}' if flight["arrival_time"] else "",
        })
    return status, options


def selection_serializer(secret_key, session_token):
    return URLSafeTimedSerializer(secret_key, salt=f"gosolo-offer-flight:{session_token}")


def apply_flight(offer, flight, tomorrow):
    """Apply a signed result without changing manually entered commercial fields."""
    returning = flight["direction"] == "return"
    source = get_iata_location(flight["origin"])
    target = get_iata_location(flight["destination"])
    departure = date.fromisoformat(flight["departure"][:10])
    if not source or not target or departure < tomorrow:
        return None

    if returning:
        if (source != _offer_route(offer)[1] or target[0] != "Polska"
                or not offer.get("start_date") or departure.isoformat() <= offer["start_date"]):
            return None
        offer["end_date"] = departure.isoformat()
    else:
        if source[0] != "Polska":
            return None
        return_source = get_iata_location(offer.get("return_flight_origin"))
        route_changed = return_source is not None and return_source != target
        date_conflict = bool(offer.get("end_date")) and offer["end_date"] <= departure.isoformat()
        if route_changed or date_conflict:
            for field in _DETAIL_FIELDS:
                offer[f"return_flight_{field}"] = ""
            offer["end_date"] = ""
        offer.update(origin=source[1], country=target[0], destination=target[1], start_date=departure.isoformat())

    prefix = "return_flight" if returning else "flight"
    offer.update({f"{prefix}_{field}": flight[field] for field in _DETAIL_FIELDS})
    return flight["number"]
