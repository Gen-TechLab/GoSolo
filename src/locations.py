import unicodedata

from babel import Locale
import airportsdata

def normalize_text(value):
    value = (value or "").replace("ł", "l").replace("Ł", "L")
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(char for char in decomposed if not unicodedata.combining(char)).casefold().strip()


_AIRPORTS = airportsdata.load("IATA")
_AIRPORT_COUNTRIES = {
    airport["country"].upper()
    for airport in _AIRPORTS.values()
    if airport.get("country")
}

_EXCLUDED_TERRITORY_CODES = {
    "AC", "AI", "AQ", "AW", "AX", "BL", "BM", "BQ", "BV", "CC", "CK", "CW",
    "CX", "EH", "FK", "FO", "GF", "GG", "GI", "GL", "GP", "GS", "GU", "HK",
    "HM", "IM", "IO", "JE", "KY", "MF", "MO", "MP", "MQ", "MS", "NC", "NF",
    "NU", "PF", "PM", "PN", "PR", "RE", "SH", "SJ", "SX", "TC", "TF", "TK",
    "TW", "UM", "VG", "VI", "WF", "YT",
}


_TERRITORIES = [Locale.parse(language).territories for language in ("pl", "en", "ru", "uk", "it")]
COUNTRIES = sorted(
    (
        name for code, name in _TERRITORIES[0].items()
        if code.isalpha()
        and len(code) == 2
        and code.upper() in _AIRPORT_COUNTRIES
        and code.upper() not in _EXCLUDED_TERRITORY_CODES
    ),
    key=lambda name: normalize_text(name),
)
COUNTRY_CODES = {
    normalize_text(name): code
    for territories in _TERRITORIES for code, name in territories.items()
    if code.isalpha() and len(code) == 2
}

_CITY_ALIASES = {
    # PL -> canonical
    "warszawa": "warsaw",
    "rzym": "rome",
    "mediolan": "milan",
    "paryz": "paris",
    "londyn": "london",
    "wieden": "vienna",
    "praga": "prague",
    "ateny": "athens",
    "lizbona": "lisbon",
    "bruksela": "brussels",
    "wenecja": "venice",
    "krakow": "krakow",
    "gdansk": "gdansk",
    "wroclaw": "wroclaw",
    "katowice": "katowice",
    # RU / UK -> canonical
    "варшава": "warsaw",
    "краков": "krakow",
    "гданьск": "gdansk",
    "ґданськ": "gdansk",
    "вроцлав": "wroclaw",
    "катовице": "katowice",
    "катовіце": "katowice",
    "рим": "rome",
    "милан": "milan",
    "мілан": "milan",
    "париж": "paris",
    "лондон": "london",
    "вена": "vienna",
    "відень": "vienna",
    "прага": "prague",
    "афины": "athens",
    "афіни": "athens",
    "лиссабон": "lisbon",
    "лісабон": "lisbon",
    "брюссель": "brussels",
    "венеция": "venice",
    "венеція": "venice",
    "киев": "kyiv",
    "київ": "kyiv",
    "львов": "lviv",
    "львів": "lviv",
    "берлин": "berlin",
    "берлін": "berlin",
    "мадрид": "madrid",
    "барселона": "barcelona",
    "амстердам": "amsterdam",
}

def normalize_city(value):
    normalized = normalize_text(value)
    return _CITY_ALIASES.get(normalized, normalized)

def destination_matches(query, city, country):
    country = normalize_text(country)
    city_query = normalize_city(query)
    city_target = normalize_city(city)
    return (
        (bool(query) and (query in normalize_text(city) or city_query in city_target))
        or query in country
        or (query in COUNTRY_CODES and COUNTRY_CODES[query] == COUNTRY_CODES.get(country))
    )