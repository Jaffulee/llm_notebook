from fastapi.testclient import TestClient

from app.main import app, session


def test_index_loads() -> None:
    session.reset()
    client = TestClient(app)

    response = client.get("/")

    assert response.status_code == 200
    assert "LLM Notebook" in response.text


def test_ask_endpoint_uses_demo_adapter_without_groq_key() -> None:
    session.reset()
    client = TestClient(app)

    response = client.post(
        "/ask",
        json={"message": "When did Japan surrender in World War II?"},
    )

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert len(session.blocks) >= 3
