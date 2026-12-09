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
    assert response.status_code == 503
    assert "Doradca AI jest chwilowo niedostępny" in response.get_data(as_text=True)
    assert client.get("/?destination=Włochy").status_code == 200
