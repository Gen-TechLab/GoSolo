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
#Для пошуку оферт в catalog, де можна вводити назву міста різними мовами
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
#Для показання можливих міст в offer form(створення оферти), щоб показувало міста гарною польською мовою, а не як в _CITY_ALIASES
_UI_CITY_LABELS = {
    # Polska
    "Warsaw": "Warszawa",
    "Krakow": "Kraków",
    "Katowice": "Katowice",
    "Gdańsk": "Gdańsk",
    "Wrocław": "Wrocław",
    "Poznań": "Poznań",
    # Włochy
    "Rome": "Rzym",
    "Milan": "Mediolan",
    "Napoli": "Neapol",
    "Bari": "Bari",
    "Pisa": "Piza",
    "Rimini": "Rimini",
    "Perugia": "Perugia",
    "Lamezia Terme": "Lamezia Terme",
    "Venice": "Wenecja",
    "Torino": "Turyn",
    # Grecja
    "Athens": "Ateny",
    "Heraklion": "Heraklion",
    "Souda": "Chania",
    "Kerkyra Island": "Korfu",
    "Rodes Island": "Rodos",
    "Santorini Island": "Santorini",
    "Thessaloniki": "Saloniki",
    "Kavala": "Kawala",
    # Hiszpania
    "Madrid": "Madryt",
    "Barcelona": "Barcelona",
    "Sevilla": "Sewilla",
    "Tenerife Island": "Teneryfa",
    "Corvera": "Murcja",
    # Portugalia
    "Lisbon": "Lizbona",
    "Faro": "Faro",
    "Funchal": "Funchal",
    # Francja
    "Paris": "Paryż",
    # Belgia
    "Brussels": "Bruksela",
    "Ostend": "Ostenda",
    # Holandia
    "Amsterdam": "Amsterdam",
    # Luksemburg
    "Luxembourg": "Luksemburg",
    # Niemcy
    "Berlin": "Berlin",
    "Frankfurt am Main": "Frankfurt",
    "Munich": "Monachium",
    "Westerland": "Sylt",
    # Szwajcaria
    "Geneva": "Genewa",
    "Zurich": "Zurych",
    # Austria
    "Vienna": "Wiedeń",
    # Wielka Brytania
    "London": "Londyn",
    "Aberdeen": "Aberdeen",
    "Belfast": "Belfast",
    "Cardiff": "Cardiff",
    "Newcastle": "Newcastle",
    # Irlandia
    "Dublin": "Dublin",
    "Cork": "Cork",
    # Czechy
    "Prague": "Praga",
    # Węgry
    "Budapest": "Budapeszt",
    "Debrecen": "Debreczyn",
    # Chorwacja
    "Zagreb": "Zagrzeb",
    # Bośnia i Hercegowina
    "Sarajevo": "Sarajewo",
    "Tuzla": "Tuzla",
    "Banja Luka": "Banja Luka",
    "Mostar": "Mostar",
    # Albania
    "Tirana": "Tirana",
    # Macedonia Północna
    "Skopje": "Skopje",
    # Bułgaria
    "Sofia": "Sofia",
    "Plovdiv": "Płowdiw",
    # Rumunia
    "Bucharest": "Bukareszt",
    "Cluj-Napoca": "Kluż-Napoka",
    "Constanta": "Konstanca",
    "Iasi": "Jassy",
    "Oradea": "Oradea",
    "Sibiu": "Sybin",
    "Suceava": "Suczawa",
    "Timisoara": "Timisoara",
    # Mołdawia
    "Chișinău": "Kiszyniów",
    # Białoruś
    "Minsk": "Mińsk",
    # Litwa
    "Vilnius": "Wilno",
    "Kaunas": "Kowno",
    "Palanga": "Połanga",
    # Łotwa
    "Riga": "Ryga",
    # Estonia
    "Tallinn": "Tallinn",
    "Kuressaare": "Kuressaare",
    # Dania
    "Copenhagen": "Kopenhaga",
    "Billund": "Billund",
    "Aalborg": "Aalborg",
    "Aarhus": "Aarhus",
    # Szwecja
    "Stockholm": "Sztokholm",
    "Gothenburg": "Göteborg",
    "Malmö": "Malmö",
    "Rörbäcksnäs": "Sälen",
    # Norwegia
    "Oslo": "Oslo",
    "Bergen": "Bergen",
    "Trondheim": "Trondheim",
    "Tromsø": "Tromsø",
    # Finlandia
    "Helsinki": "Helsinki",
    "Rovaniemi": "Rovaniemi",
    "Kuusamo": "Kuusamo",
    "Kittilä": "Kittilä",
    "Ivalo": "Ivalo",
    # Islandia
    "Reykjavik": "Reykjavik",
}
_PL_TO_UI_CITY = {normalize_text(v): v for v in _UI_CITY_LABELS.values()}
_ALLOWED_UI_CITIES = {normalize_text(v) for v in _UI_CITY_LABELS.values()}

def _display_city(raw_city: str) -> str:
    cleaned = " ".join((raw_city or "").strip().split())
    if not cleaned:
        return ""
    if cleaned in _UI_CITY_LABELS:
        return _UI_CITY_LABELS[cleaned]
    norm = normalize_text(cleaned)
    return _PL_TO_UI_CITY.get(norm, cleaned)


_COUNTRY_NAME_TO_CODE = {
    name: code.upper()
    for code, name in _TERRITORIES[0].items()
    if code.isalpha() and len(code) == 2 and name in COUNTRIES
}

# сейвем для кожного (country_name, display_city) список IATA кодів аеропортів
_CITY_IATA_MAP: dict[tuple[str, str], list[str]] = {}
COUNTRY_CITIES: dict[str, list[str]] = {}

for _country_name in COUNTRIES:
    _code = _COUNTRY_NAME_TO_CODE.get(_country_name)
    if not _code:
        COUNTRY_CITIES[_country_name] = []
        continue

    _by_city: dict[str, set[str]] = {}
    for _airport in _AIRPORTS.values():
        if _airport.get("country", "").upper() != _code:
            continue
        _iata = (_airport.get("iata") or "").strip().upper()
        if not _iata:
            continue
        _city_label = _display_city(_airport.get("city", ""))
        if not _city_label or normalize_text(_city_label) not in _ALLOWED_UI_CITIES:
            continue
        _by_city.setdefault(_city_label, set()).add(_iata)

    for _city_label, _codes in _by_city.items():
        _CITY_IATA_MAP[(_country_name, _city_label)] = sorted(_codes)

    COUNTRY_CITIES[_country_name] = sorted(_by_city.keys(), key=normalize_text)

ORIGIN_CITIES: list[str] = COUNTRY_CITIES.get("Polska", [])
_IATA_LOCATIONS = {
    code: location
    for location, codes in _CITY_IATA_MAP.items()
    for code in codes
}


def get_iata_location(code):
    """Return the offer form's country and city for a supported airport."""
    return _IATA_LOCATIONS.get(code)


def get_city_iata_codes(country_name: str, city_name: str) -> list[str]:
    # вертає відсортований список IATA-кодів аеропортів для пари (країна, місто)
    if not country_name or not city_name:
        return []
    direct = _CITY_IATA_MAP.get((country_name, city_name))
    if direct:
        return list(direct)

    target_norm = normalize_text(city_name)
    for (c_name, disp_city), codes in _CITY_IATA_MAP.items():
        if c_name == country_name and normalize_text(disp_city) == target_norm:
            return list(codes)
    return []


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
