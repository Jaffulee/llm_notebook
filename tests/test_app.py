import time

import pytest
from fastapi.testclient import TestClient

from app.database_explorer import app as database_app
from app.factory import markdown_to_html
from app.mcp_docs_explorer import app as docs_app
from app.wiki import app as wiki_app
from audited_agent.blocks import EvidenceBlock, ResponseBlock

pytestmark = pytest.mark.app


def _reset_app_state(app) -> None:
    app.state.session.reset()
    if hasattr(app.state, "manual_store"):
        app.state.manual_store.reset()
    if hasattr(app.state, "run_state"):
        app.state.run_state["running"] = False
        app.state.run_state["error"] = None
    if hasattr(app.state, "runtime_config"):
        app.state.runtime_config["provider"] = "demo"
        app.state.runtime_config["model"] = "demo"


def test_index_loads() -> None:
    _reset_app_state(wiki_app)
    client = TestClient(wiki_app)

    response = client.get("/")

    assert response.status_code == 200
    assert "Wiki Search Evidence Explorer" in response.text


def test_docs_index_loads_separate_suite() -> None:
    _reset_app_state(docs_app)
    client = TestClient(docs_app)

    response = client.get("/")

    assert response.status_code == 200
    assert "MCP Documentation Explorer" in response.text
    assert "docs_list" in response.text


def test_database_index_loads_separate_suite() -> None:
    _reset_app_state(database_app)
    client = TestClient(database_app)

    response = client.get("/")

    assert response.status_code == 200
    assert "SQL Database Explorer" in response.text
    assert "db_schema" in response.text
    assert "provider-select" in response.text
    assert "gemini-2.5-flash" in response.text
    assert "claude-sonnet-4-6" in response.text
    assert "PAID: uses Anthropic credits" in response.text
    assert "groq/compound" not in response.text
    assert "Evidence" in response.text
    assert "toggle-evidence-pane" in response.text
    assert "chat-pane" in response.text


def test_runtime_can_switch_to_demo_and_report_connection() -> None:
    _reset_app_state(wiki_app)
    client = TestClient(wiki_app)

    response = client.post("/runtime", json={"provider": "demo", "model": "demo"})

    assert response.status_code == 200
    assert response.json()["provider"] == "demo"

    test_response = client.post("/runtime/test", json={"provider": "demo", "model": "demo"})

    assert test_response.status_code == 200
    assert test_response.json()["ok"] is True


def test_runtime_can_switch_to_manual_and_manual_cockpit_loads() -> None:
    _reset_app_state(wiki_app)
    client = TestClient(wiki_app)

    response = client.post("/runtime", json={"provider": "manual", "model": "human-manual"})

    assert response.status_code == 200
    assert response.json() == {"ok": True, "provider": "manual", "model": "human-manual"}

    test_response = client.post("/runtime/test", json={"provider": "manual", "model": "human-manual"})
    assert test_response.status_code == 200
    assert test_response.json()["ok"] is True

    page = client.get("/dev/manual")
    assert page.status_code == 200
    assert "Manual LLM Cockpit" in page.text
    assert "theme-toggle" in page.text
    assert "manual-context-summary" in page.text

    state = client.get("/dev/manual/state")
    assert state.status_code == 200
    assert state.json()["pending"] is None


def test_runtime_rejects_known_non_tool_calling_models() -> None:
    _reset_app_state(wiki_app)
    client = TestClient(wiki_app)

    response = client.post(
        "/runtime",
        json={"provider": "groq", "model": "groq/compound-mini"},
    )

    assert response.status_code == 400
    assert "does not support tool calling" in response.json()["error"]


def test_runtime_can_switch_to_claude_without_resetting_session() -> None:
    _reset_app_state(wiki_app)
    client = TestClient(wiki_app)
    client.post("/ask", json={"message": "What does differential geometry study?"})

    deadline = time.time() + 5
    while time.time() < deadline:
        state = client.get("/state").json()
        if not state["running"]:
            break
        time.sleep(0.05)
    block_count = len(wiki_app.state.session.blocks)

    response = client.post(
        "/runtime",
        json={"provider": "claude", "model": "claude-sonnet-4-6"},
    )

    assert response.status_code == 200
    assert response.json()["provider"] == "claude"
    assert len(wiki_app.state.session.blocks) == block_count


def test_markdown_renderer_handles_common_response_formatting() -> None:
    rendered = str(markdown_to_html("**Tables**\n- `orders`\n- products"))

    assert "<strong>Tables</strong>" in rendered
    assert "<ul>" in rendered
    assert "<code>orders</code>" in rendered


def test_markdown_renderer_turns_inline_evidence_marker_into_link() -> None:
    rendered = str(markdown_to_html("This claim is supported {{ev:ev_abc123}}.", {"ev_abc123": 2}))

    assert '<a class="inline-evidence-link" href="#ev_abc123"' in rendered
    assert ">[2]</a>" in rendered
    assert "{{ev:ev_abc123}}" not in rendered


def test_markdown_renderer_normalizes_inline_evidence_spacing() -> None:
    rendered = str(markdown_to_html("A geodesic is{{ev:ev_abc123}}a curve. {{ev:ev_def456}}Examples.", {
        "ev_abc123": 1,
        "ev_def456": 2,
    }))

    assert 'is <a class="inline-evidence-link" href="#ev_abc123"' in rendered
    assert ">[1]</a> a curve." in rendered
    assert "<p><a" not in rendered
    assert ">[2]</a> Examples." in rendered
    assert "  " not in rendered


def test_markdown_renderer_does_not_evaluate_malformed_jinja_marker() -> None:
    rendered = str(markdown_to_html("Bad marker {{ evidence:ev_abc123 }}."))

    assert "inline-evidence-link" not in rendered
    assert "{{ evidence:ev_abc123 }}" in rendered


def test_index_renders_numbered_evidence_links_and_headers() -> None:
    _reset_app_state(wiki_app)
    wiki_app.state.session.add_block(
        EvidenceBlock(
            block_id="ev_first",
            tool_name="wiki_quote_span",
            tool_group="wiki",
            displayed_text="First quote.",
            context={"user_visible": {}, "model_visible": {}},
            final_evidence_support=True,
        )
    )
    wiki_app.state.session.add_block(
        EvidenceBlock(
            block_id="ev_second",
            tool_name="wiki_quote_span",
            tool_group="wiki",
            displayed_text="Second quote.",
            context={"user_visible": {}, "model_visible": {}},
            final_evidence_support=True,
        )
    )
    wiki_app.state.session.add_block(
        ResponseBlock(
            content="First claim {{ev:ev_first}}. Second claim {{ev:ev_second}}.",
            support_ids=["ev_first", "ev_second"],
        )
    )
    client = TestClient(wiki_app)

    response = client.get("/")

    assert response.status_code == 200
    assert "ev_first [1]" in response.text
    assert "ev_second [2]" in response.text
    assert 'href="#ev_first">[1]</a>' in response.text
    assert 'href="#ev_second">[2]</a>' in response.text
    assert "Supported by evidence:" in response.text


def test_ask_endpoint_uses_demo_adapter_without_groq_key() -> None:
    _reset_app_state(wiki_app)
    client = TestClient(wiki_app)

    response = client.post(
        "/ask",
        json={"message": "What does differential geometry study?"},
    )

    assert response.status_code == 200
    assert response.json() == {"ok": True, "running": True}

    deadline = time.time() + 5
    while time.time() < deadline:
        state = client.get("/state").json()
        if not state["running"]:
            break
        time.sleep(0.05)

    assert len(wiki_app.state.session.blocks) >= 3
    state = client.get("/state").json()
    assert state["events"]
    assert state["audit_events"]
    assert any(event["event_type"] == "llm_request" for event in state["audit_events"])
