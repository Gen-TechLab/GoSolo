import io
import json
from urllib.error import URLError

from src import db, recommendations


def test_ai_displays_only_existing_available_offers(client, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "local-test-key")
    db.create_reservation(1, 20)

    def fake_openai(request, timeout):
        payload = json.loads(request.data)
        assert payload["model"] == "gpt-5-mini" and payload["store"] is False
        assert timeout == 15
        offers = json.loads(payload["input"])["offers"]
        assert {offer["id"] for offer in offers} == {2, 3}
        choices = [
            {"offer_id": 1, "reason": "Wyprzedana oferta"},
            {"offer_id": 999, "reason": "Nieistniejąca oferta"},
            {"offer_id": 2, "reason": "Rzym pasuje do budżetu."},
            {"offer_id": 2, "reason": "Powtórzenie"},
        ]
        return io.BytesIO(json.dumps({
            "status": "completed",
            "output": [{"type": "message", "content": [
                {"type": "output_text", "text": json.dumps({"recommendations": choices})},
            ]}],
        }).encode())

    monkeypatch.setattr(recommendations, "urlopen", fake_openai)
    response = client.post("/", data={"preferences": "Włochy do 2500 zł"})
    assert response.status_code == 200
    page = response.get_data(as_text=True)
    assert page.count("Rzym pasuje do budżetu.") == 1
    assert "Wyprzedana oferta" not in page and "Nieistniejąca oferta" not in page
    assert "Powtórzenie" not in page and "local-test-key" not in page


def test_ai_outage_preserves_catalog(client, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "local-test-key")

    def unavailable(*_args, **_kwargs):
        raise URLError("unavailable")

    monkeypatch.setattr(recommendations, "urlopen", unavailable)
    response = client.post("/", data={"preferences": "Włochy"})
    assert response.status_code == 200
    assert "Kraków → Rzym" in response.get_data(as_text=True)
    assert client.get("/?destination=Włochy").status_code == 200


def test_ai_outage_without_matching_tags_returns_503(client, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "local-test-key")

    def unavailable(*_args, **_kwargs):
        raise URLError("unavailable")

    monkeypatch.setattr(recommendations, "urlopen", unavailable)
    response = client.post("/", data={"preferences": "nieistniejacy_kierunek_xyz"})
    assert response.status_code == 503
    assert "Doradca AI jest chwilowo niedostępny" in response.get_data(as_text=True)


def test_ai_outage_falls_back_to_tags_only_existing_available_offers(client, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "local-test-key")
    db.create_reservation(1, 20)

    def unavailable(*_args, **_kwargs):
        raise URLError("unavailable")

    monkeypatch.setattr(recommendations, "urlopen", unavailable)
    response = client.post("/", data={"preferences": "zwiedzanie i miasto"})
    assert response.status_code == 200
    page = response.get_data(as_text=True)
    results_part = page.split('class="assistant-results"', 1)[1].split("</ul>", 1)[0]
    assert "Dopasowano na podstawie tagów:" in results_part
    assert "Kraków → Rzym" in results_part
    assert "Warszawa → Split" not in results_part
    assert client.get("/?destination=Włochy").status_code == 200


def test_missing_ai_key_uses_tag_fallback(client):
    response = client.post("/", data={"preferences": "zwiedzanie i miasto"})
    assert response.status_code == 200
    page = response.get_data(as_text=True)
    assert "Kraków → Rzym" in page
    assert "Dopasowano na podstawie tagów:" in page