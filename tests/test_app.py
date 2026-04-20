from fastapi.testclient import TestClient

from app.mcp_docs_explorer import app as docs_app
from app.wiki import app as wiki_app


def test_index_loads() -> None:
    wiki_app.state.session.reset()
    client = TestClient(wiki_app)

    response = client.get("/")

    assert response.status_code == 200
    assert "Wiki Citation Explorer" in response.text


def test_docs_index_loads_separate_suite() -> None:
    docs_app.state.session.reset()
    client = TestClient(docs_app)

    response = client.get("/")

    assert response.status_code == 200
    assert "MCP Documentation Explorer" in response.text
    assert "docs_list" in response.text


def test_ask_endpoint_uses_demo_adapter_without_groq_key() -> None:
    wiki_app.state.session.reset()
    client = TestClient(wiki_app)

    response = client.post(
        "/ask",
        json={"message": "When did Japan surrender in World War II?"},
    )

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert len(wiki_app.state.session.blocks) >= 3
