import io
import json
import re
from collections import OrderedDict
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit

from src import db, flights


def _leg(number, destination, hour="08:35", day="2027-04-02"):
    return {
        "number": number,
        "airline": {"name": "Example Air"},
        "status": "Expected",
        "departure": {
            "scheduledTime": {"local": f"{day} {hour}+02:00"},
            "terminal": "1", "gate": "A12",
        },
        "arrival": {
            "airport": {"iata": destination},
            "scheduledTime": {"local": f"{day} 10:35+02:00"},
        },
    }


def _search(agent, **criteria):
    agent.get("/admin/new")
    with agent.session_transaction() as session:
        token = session["flight_search_token"]
    return agent.post("/admin/new", data={
        "action": "search_flights", "flight_search_token": token,
        "search_origin": "KRK", "search_destination": "Италия", "search_date": "2027-04-02",
        "price": "1200", "seats": "8", **criteria,
    })


def _select(agent, page, number, **draft):
    selection = re.search(
        rf'name="selected_flight" value="([^"]+)" formnovalidate>Wybierz lot {re.escape(number)}<',
        page,
    )
    assert selection
    with agent.session_transaction() as session:
        token = session["flight_search_token"]
    return agent.post("/admin/new", data={
        "selected_flight": selection[1], "flight_search_token": token, **draft,
    }).get_data(as_text=True)


def test_agent_can_search_select_and_save_a_flight(client, agent, monkeypatch):
    monkeypatch.setenv("AERODATABOX_API_KEY", "fake-local-test-key")
    monkeypatch.setattr(flights, "_cache", OrderedDict())
    calls = []

    def fake_urlopen(request, timeout):
        calls.append(request.full_url)
        assert timeout == 4
        assert request.get_header("X-rapidapi-key") == "fake-local-test-key"
        response = io.BytesIO(json.dumps({
            "departures": [_leg("FR 123", "FCO"),
                           _leg("FR 456", "MXP"), _leg("FR 789", "CDG")],
        }).encode())
        response.status = 200
        return response

    monkeypatch.setattr(flights, "urlopen", fake_urlopen)
    guest = client.application.test_client()
    assert guest.post("/admin/new", data={"action": "search_flights"}).status_code == 302
    guest.get("/", query_string={"origin": "KRK", "destination": "Италия", "start": "2027-04-02"})
    assert not calls
    assert agent.post("/admin/new", data={"action": "search_flights"}).status_code == 400
    page = _search(agent).get_data(as_text=True)
    assert "Wybierz lot FR 123" in page and "FR 456" in page and "FR 789" not in page
    assert "08:35" in page and "10:35" in page
    assert 'value="1200"' in page and 'value="8"' in page
    assert 'name="selected_flight"' in page and "fake-local-test-key" not in page
    selected = _select(agent, page, "FR 123", price="1200", seats="8")
    assert "Wybrano lot FR 123" in selected
    assert 'value="FR 123"' in selected and 'value="1200"' in selected and 'value="8"' in selected
    page = _search(agent, search_destination="Rzym").get_data(as_text=True)
    assert "FR 123" in page and "FR 456" not in page
    page = _search(agent, search_destination="MXP").get_data(as_text=True)
    assert "FR 456" in page and "FR 123" not in page
    assert len(calls) == 2
    assert urlsplit(calls[0]).path.endswith("/KRK/2027-04-02T00:00/2027-04-02T12:00")
    assert urlsplit(calls[1]).path.endswith("/KRK/2027-04-02T12:00/2027-04-03T00:00")
    assert parse_qs(urlsplit(calls[0]).query)["withLeg"] == ["true"]

    response = agent.post("/admin/new", data={
        "action": "save", "origin": "Kraków", "country": "Włochy", "destination": "Rzym",
        "start_date": "2027-04-02", "end_date": "2027-04-05", "price": "1450", "seats": "7",
        "trip_type": "miejski", "flight_number": "FR 123", "flight_origin": "KRK",
        "flight_destination": "FCO", "flight_departure": "2027-04-02T08:35",
        "flight_arrival": "2027-04-02T10:35",
    })
    assert response.status_code == 302
    offer = next(offer for offer in db.list_offers() if offer["flight_number"] == "FR 123")
    assert offer["price"] == 1450 and offer["seats"] == 7
    assert offer["flight_destination"] == "FCO" and offer["flight_arrival"] == "2027-04-02T10:35"
    assert "FR 123" in guest.get("/").get_data(as_text=True)
    assert len(calls) == 2


def test_provider_failure_still_allows_manually_creating_an_offer(agent, monkeypatch):
    monkeypatch.setenv("AERODATABOX_API_KEY", "fake-local-test-key")
    monkeypatch.setattr(flights, "_cache", OrderedDict())

    def unavailable(*_args, **_kwargs):
        raise URLError("unavailable")

    monkeypatch.setattr(flights, "urlopen", unavailable)
    response = _search(agent)
    assert response.status_code == 200
    page = response.get_data(as_text=True)
    assert "Rozkład jest chwilowo niedostępny" in page
    assert "Zapisz" in page


def test_agent_can_find_and_save_a_return_flight(agent, monkeypatch):
    monkeypatch.setenv("AERODATABOX_API_KEY", "fake-local-test-key")
    monkeypatch.setattr(flights, "_cache", OrderedDict())
    calls = []

    def fake_departures(code, start, end, key):
        calls.append(code)
        return [_leg("FR 321", "WAW", day="2027-04-05"), _leg("FR 322", "KRK", day="2027-04-05")]

    monkeypatch.setattr(flights, "_fetch_departures", fake_departures)
    outbound = {
        "origin": "Kraków", "country": "Włochy", "destination": "Rzym",
        "start_date": "2027-04-02", "flight_number": "FR 123",
        "flight_origin": "KRK", "flight_destination": "FCO",
        "flight_departure": "2027-04-02T08:35", "trip_type": "miejski",
    }
    wrong_direction = _search(agent, search_origin="MXP", search_destination="KRK").get_data(as_text=True)
    assert "Lot wylotowy musi zaczynać się w Polsce" in wrong_direction and not calls
    search = {"search_direction": "return", "search_origin": "KRK", "search_return_destination": "Warszawa"}
    wrong_date = _search(agent, **outbound, **search).get_data(as_text=True)
    assert "w późniejszym dniu" in wrong_date and not calls
    page = _search(agent, **outbound, **search, search_date="2027-04-05").get_data(as_text=True)
    assert 'name="search_direction" value="return"' in page and "Wybierz lot FR 321" in page
    selected = _select(agent, page, "FR 321", **outbound, price="1450", seats="7", search_direction="return")
    assert "Wybrano lot FR 321" in selected and 'value="FR 123"' in selected
    assert 'name="return_flight_number" maxlength="15" value="FR 321"' in selected
    assert 'value="1450"' in selected and 'value="7"' in selected
    assert 'name="search_return_destination" maxlength="80" placeholder="np. Warszawa lub WAW" value="Warszawa"' in page
    assert "FR 322" not in page
    default_return = _search(
        agent, **outbound, **{**search, "search_return_destination": ""}, search_date="2027-04-05",
    ).get_data(as_text=True)
    assert "Wybierz lot FR 322" in default_return and "FR 321" not in default_return
    assert 'value="FR 123"' in page and calls == ["FCO", "FCO"]
    response = agent.post("/admin/new", data={
        **outbound, "action": "save", "end_date": "2027-04-05", "price": "1450", "seats": "7",
        "return_flight_number": "FR 321", "return_flight_origin": "FCO",
        "return_flight_destination": "WAW", "return_flight_departure": "2027-04-05T08:35",
        "return_flight_arrival": "2027-04-05T10:35",
    })
    assert response.status_code == 302
    offer = next(offer for offer in db.list_offers() if offer["flight_number"] == "FR 123")
    assert offer["return_flight_number"] == "FR 321" and offer["end_date"] == "2027-04-05"
    assert offer["origin"] == "Kraków" and offer["return_flight_destination"] == "WAW"
    assert "Powrót FR 321" in agent.get("/").get_data(as_text=True)
    edit_page = agent.get(f"/admin/{offer['id']}/edit").get_data(as_text=True)
    assert 'name="return_flight_number" maxlength="15" value="FR 321"' in edit_page
