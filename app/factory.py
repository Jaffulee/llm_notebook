import json
import os
import re
from html import escape
from threading import Lock, Thread

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from markupsafe import Markup

from audited_agent.config import get_settings
from audited_agent.controller import AgentController
from audited_agent.inline_evidence import INLINE_EVIDENCE_RE
from audited_agent.llm_adapters.catalog import (
    catalog_for_ui,
    default_model_for_provider,
    is_known_unsupported_model,
    provider_label,
)
from audited_agent.llm_adapters.claude_adapter import ClaudeAdapter
from audited_agent.llm_adapters.gemini_adapter import GeminiAdapter
from audited_agent.llm_adapters.groq_adapter import GroqAdapter
from audited_agent.llm_adapters.manual_adapter import ManualAdapter, ManualDecisionStore, ManualRequest
from audited_agent.llm_adapters.scripted_adapter import ScriptedWikiAdapter
from audited_agent.session import SessionStore
from audited_agent.tool_suite import ToolSuite
from audited_agent.tools.registry import ToolRegistry


def to_json(value: object) -> str:
    return json.dumps(value, indent=2, default=str)


def markdown_to_html(value: object, evidence_numbers: dict[str, int] | None = None) -> Markup:
    text = str(value or "")
    blocks: list[str] = []
    list_items: list[str] = []

    def flush_list() -> None:
        if list_items:
            blocks.append("<ul>" + "".join(list_items) + "</ul>")
            list_items.clear()

    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        stripped = line.strip()
        if not stripped:
            flush_list()
            continue

        unordered = re.match(r"^[-*]\s+(.+)$", stripped)
        if unordered:
            list_items.append(f"<li>{_inline_markdown(unordered.group(1), evidence_numbers)}</li>")
            continue

        flush_list()
        heading = re.match(r"^(#{1,4})\s+(.+)$", stripped)
        if heading:
            level = min(len(heading.group(1)) + 2, 6)
            blocks.append(f"<h{level}>{_inline_markdown(heading.group(2), evidence_numbers)}</h{level}>")
            continue

        blocks.append(f"<p>{_inline_markdown(stripped, evidence_numbers)}</p>")

    flush_list()
    return Markup("\n".join(blocks))


def _inline_markdown(text: str, evidence_numbers: dict[str, int] | None = None) -> str:
    escaped = escape(text)
    escaped = INLINE_EVIDENCE_RE.sub(
        lambda match: f" {_inline_evidence_link(match, evidence_numbers)} ",
        escaped,
    )
    escaped = re.sub(r"[ \t]{2,}", " ", escaped)
    escaped = re.sub(r"\s+([.,;:!?])", r"\1", escaped)
    escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", escaped)
    return escaped.strip()


def _inline_evidence_link(match: re.Match[str], evidence_numbers: dict[str, int] | None = None) -> str:
    evidence_id = escape(match.group(1))
    number = evidence_numbers.get(match.group(1)) if evidence_numbers else None
    label = f"[{number}]" if number else "[?]"
    return f'<a class="inline-evidence-link" href="#{evidence_id}" title="Open evidence {evidence_id}">{label}</a>'


def _chat_blocks(blocks: list[object]) -> list[object]:
    return [
        block
        for block in blocks
        if getattr(block, "block_type", None) in {"user_input", "response", "clarification"}
    ]


def _evidence_groups(blocks: list[object]) -> list[dict[str, object]]:
    groups: list[dict[str, object]] = []
    pending: list[object] = []
    for block in blocks:
        block_type = getattr(block, "block_type", None)
        if block_type in {"progress", "evidence", "status"}:
            if block_type == "evidence" and getattr(block, "final_evidence_support", False):
                groups.append({"evidence": block, "intermediate": pending.copy()})
                pending.clear()
            else:
                pending.append(block)
    return groups


def _evidence_numbers(blocks: list[object]) -> dict[str, int]:
    evidence_numbers: dict[str, int] = {}
    for block in blocks:
        if (
            getattr(block, "block_type", None) == "evidence"
            and getattr(block, "final_evidence_support", False)
        ):
            evidence_numbers[getattr(block, "block_id")] = len(evidence_numbers) + 1
    return evidence_numbers


def _event_payload(event: object) -> dict[str, object]:
    return {
        "event_type": event.event_type,
        "created_at": event.created_at.isoformat(),
        "time": event.created_at.strftime("%H:%M:%S"),
        "message": event.payload.get("message") or event.event_type,
        "kind": event.payload.get("kind") or event.event_type,
        "payload": event.payload,
    }


def create_app(suite: ToolSuite) -> FastAPI:
    settings = get_settings()
    session = SessionStore()
    registry = ToolRegistry(suite.tools)
    manual_store = ManualDecisionStore()
    run_lock = Lock()
    run_state = {"running": False, "error": None}
    runtime_config = {
        "provider": _initial_provider(settings),
        "model": _initial_model(settings),
    }

    app = FastAPI(title=f"LLM Notebook - {suite.name}")
    app.mount("/static", StaticFiles(directory="app/static"), name="static")
    templates = Jinja2Templates(directory="app/templates")
    templates.env.filters["to_json"] = to_json
    templates.env.filters["markdown"] = markdown_to_html

    def build_controller() -> AgentController:
        provider = str(runtime_config["provider"])
        model = str(runtime_config["model"])
        if provider == "claude" and settings.anthropic_api_key:
            adapter = ClaudeAdapter(settings, model=model)
        elif provider == "gemini" and settings.gemini_api_key:
            adapter = GeminiAdapter(settings, model=model)
        elif provider == "groq" and settings.groq_api_key:
            adapter = GroqAdapter(settings, model=model)
        elif provider == "manual":
            adapter = ManualAdapter(manual_store)
        else:
            adapter = ScriptedWikiAdapter()
        return AgentController(
            adapter=adapter,
            registry=registry,
            session=session,
            settings=settings,
            suite_instructions=suite.instructions,
        )

    def ui_tool_summaries() -> list[dict[str, object]]:
        summaries: list[dict[str, object]] = []
        for summary in registry.summaries():
            tool = registry.get(str(summary["name"]))
            if tool and tool.metadata.exposed_to_ui:
                summaries.append(summary)
        return summaries

    @app.get("/")
    def index(request: Request):
        return templates.TemplateResponse(
            request,
            "index.html",
            context={
                "request": request,
                "blocks": session.blocks,
                "chat_blocks": _chat_blocks(session.blocks),
                "evidence_groups": _evidence_groups(session.blocks),
                "evidence_numbers": _evidence_numbers(session.blocks),
                "events": session.events,
                "tool_summaries": ui_tool_summaries(),
                "using_provider": runtime_config["provider"] not in {"demo", "manual"},
                "provider": runtime_config["provider"],
                "provider_label": provider_label(str(runtime_config["provider"])),
                "model": runtime_config["model"],
                "recommended_model": "llama-3.3-70b-versatile",
                "model_catalog": catalog_for_ui(),
                "suite": suite,
            },
        )

    @app.post("/ask")
    async def ask(request: Request):
        payload = await request.json()
        message = str(payload.get("message", "")).strip()
        if not message:
            return JSONResponse({"ok": False, "error": "Message is required."}, status_code=400)

        with run_lock:
            if run_state["running"]:
                return JSONResponse(
                    {"ok": False, "error": "An agent loop is already running."},
                    status_code=409,
                )
            run_state["running"] = True
            run_state["error"] = None

        def run_agent() -> None:
            try:
                controller = build_controller()
                controller.submit(message)
            except Exception as exc:  # pragma: no cover - defensive background runner.
                session.add_event("background_run_error", {"error": str(exc)})
                run_state["error"] = str(exc)
            finally:
                with run_lock:
                    run_state["running"] = False

        Thread(target=run_agent, daemon=True).start()
        return {"ok": True, "running": True}

    @app.get("/state")
    def state():
        live_events = [
            event
            for event in session.events
            if event.event_type
            in {
                "live_status",
                "model_action_format_error",
                "llm_provider_error",
                "llm_provider_retry",
                "background_run_error",
            }
        ]
        latest = live_events[-1].payload.get("message") if live_events else None
        return {
            "running": run_state["running"],
            "error": run_state["error"],
            "latest_status": latest,
            "events": [
                _event_payload(event)
                for event in live_events[-50:]
            ],
            "audit_events": [_event_payload(event) for event in session.events[-200:]],
            "block_count": len(session.blocks),
            "event_count": len(session.events),
        }

    @app.post("/runtime")
    async def update_runtime(request: Request):
        payload = await request.json()
        provider = str(payload.get("provider", runtime_config["provider"])).strip()
        model = str(payload.get("model", runtime_config["model"])).strip()
        if provider not in {"groq", "gemini", "claude", "manual", "demo"}:
            return JSONResponse({"ok": False, "error": "Unknown provider."}, status_code=400)
        if provider != "demo" and not model:
            return JSONResponse({"ok": False, "error": "Model is required."}, status_code=400)
        if is_known_unsupported_model(model):
            return JSONResponse(
                {"ok": False, "error": f"{model} does not support tool calling."},
                status_code=400,
            )
        runtime_config["provider"] = provider
        runtime_config["model"] = model or "demo"
        return {"ok": True, "provider": provider, "model": runtime_config["model"]}

    @app.post("/runtime/test")
    async def test_runtime(request: Request):
        payload = await request.json()
        provider = str(payload.get("provider", runtime_config["provider"])).strip()
        model = str(payload.get("model", runtime_config["model"])).strip()
        if is_known_unsupported_model(model):
            return {
                "ok": False,
                "provider": provider,
                "model": model,
                "error": f"{model} does not support tool calling.",
            }
        if provider == "demo":
            return {"ok": True, "provider": "demo", "model": "demo", "message": "Demo adapter is available."}
        if provider == "manual":
            return {
                "ok": True,
                "provider": "manual",
                "model": "human-manual",
                "message": "Manual adapter is available. Open /dev/manual to act as the LLM.",
            }
        if provider == "groq":
            if not settings.groq_api_key:
                return {"ok": False, "provider": "groq", "model": model, "error": "GROQ_API_KEY is not set."}
            return _test_groq_connection(settings, model)
        if provider == "gemini":
            if not settings.gemini_api_key:
                return {
                    "ok": False,
                    "provider": "gemini",
                    "model": model,
                    "error": "GEMINI_API_KEY is not set.",
                }
            return GeminiAdapter(settings, model=model).test_connection()
        if provider == "claude":
            if not settings.anthropic_api_key:
                return {
                    "ok": False,
                    "provider": "claude",
                    "model": model,
                    "paid": True,
                    "error": "ANTHROPIC_API_KEY is not set.",
                }
            return ClaudeAdapter(settings, model=model).test_connection()
        return JSONResponse({"ok": False, "error": "Unknown provider."}, status_code=400)

    @app.post("/reset")
    def reset():
        with run_lock:
            if run_state["running"]:
                return JSONResponse(
                    {"ok": False, "error": "Cannot reset while an agent loop is running."},
                    status_code=409,
                )
        session.reset()
        manual_store.reset()
        return {"ok": True}

    @app.post("/stop")
    def stop():
        manual_store.cancel()
        session.stop()
        return {"ok": True}

    @app.get("/dev/manual")
    def manual_cockpit(request: Request):
        return templates.TemplateResponse(
            request,
            "manual.html",
            context={"request": request, "suite": suite},
        )

    @app.get("/dev/manual/state")
    def manual_state():
        pending = manual_store.pending_request
        return {
            "pending": pending.model_dump() if pending else None,
            "helpers": _manual_request_helpers(pending) if pending else {},
            "running": run_state["running"],
        }

    @app.post("/dev/manual/submit")
    async def manual_submit(request: Request):
        payload = await request.json()
        request_id = str(payload.get("request_id", "")).strip()
        action = payload.get("action")
        if not request_id:
            return JSONResponse({"ok": False, "error": "request_id is required."}, status_code=400)
        if not isinstance(action, dict):
            return JSONResponse({"ok": False, "error": "action must be a JSON object."}, status_code=400)
        try:
            parsed = manual_store.submit_action(request_id, action)
        except Exception as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
        return {"ok": True, "action": parsed.model_dump(mode="json")}

    app.state.session = session
    app.state.registry = registry
    app.state.manual_store = manual_store
    app.state.suite = suite
    app.state.run_state = run_state
    app.state.runtime_config = runtime_config
    return app


def _initial_provider(settings) -> str:
    if settings.llm_provider in {"groq", "gemini", "claude", "manual", "demo"}:
        return settings.llm_provider
    if settings.anthropic_api_key and os.getenv("CLAUDE_MODEL"):
        return "claude"
    if settings.gemini_api_key and (os.getenv("GEMINI_MODEL") or not settings.groq_api_key):
        return "gemini"
    if settings.groq_api_key:
        return "groq"
    return "demo"


def _initial_model(settings) -> str:
    provider = _initial_provider(settings)
    if provider == "claude":
        return settings.claude_model
    if provider == "gemini":
        return settings.gemini_model
    if provider == "groq":
        if is_known_unsupported_model(settings.groq_model):
            return default_model_for_provider("groq")
        return settings.groq_model
    if provider == "manual":
        return "human-manual"
    return "demo"


def _manual_request_helpers(request: ManualRequest | None) -> dict[str, object]:
    if request is None:
        return {}
    context = _extract_manual_context(request)
    session_blocks = context.get("session_blocks", []) if isinstance(context, dict) else []
    evidence_ids = [
        block.get("block_id")
        for block in session_blocks
        if isinstance(block, dict) and block.get("block_type") == "evidence" and block.get("block_id")
    ]
    return {
        "context": context,
        "available_tool_summaries": context.get("available_tool_summaries", []) if isinstance(context, dict) else [],
        "evidence_ids": evidence_ids,
        "remaining_budget": context.get("remaining_budget", {}) if isinstance(context, dict) else {},
        "recent_observations": context.get("recent_observations", []) if isinstance(context, dict) else [],
    }


def _extract_manual_context(request: ManualRequest) -> dict[str, object]:
    if not request.messages:
        return {}
    content = request.messages[-1].get("content", "")
    marker = "Current audited session context:\n"
    if marker not in content:
        return {}
    raw_context = content.split(marker, 1)[1].strip()
    try:
        parsed = json.loads(raw_context)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _test_groq_connection(settings, model: str) -> dict[str, object]:
    try:
        adapter = GroqAdapter(settings, model=model)
        action = adapter.next_action(
            [
                {
                    "role": "system",
                    "content": "Use one framework action. Return respond for this health check.",
                },
                {"role": "user", "content": "Reply with a short connection-test response."},
            ]
        )
    except Exception as exc:
        return {"ok": False, "provider": "groq", "model": model, "error": str(exc)}
    return {"ok": True, "provider": "groq", "model": model, "action": action.action}
