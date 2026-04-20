import json
from threading import Lock, Thread

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from audited_agent.config import get_settings
from audited_agent.controller import AgentController
from audited_agent.llm_adapters.groq_adapter import GroqAdapter
from audited_agent.llm_adapters.scripted_adapter import ScriptedWikiAdapter
from audited_agent.session import SessionStore
from audited_agent.tool_suite import ToolSuite
from audited_agent.tools.registry import ToolRegistry


def to_json(value: object) -> str:
    return json.dumps(value, indent=2, default=str)


def create_app(suite: ToolSuite) -> FastAPI:
    settings = get_settings()
    session = SessionStore()
    registry = ToolRegistry(suite.tools)
    run_lock = Lock()
    run_state = {"running": False, "error": None}

    app = FastAPI(title=f"LLM Notebook - {suite.name}")
    app.mount("/static", StaticFiles(directory="app/static"), name="static")
    templates = Jinja2Templates(directory="app/templates")
    templates.env.filters["to_json"] = to_json

    def build_controller() -> AgentController:
        if settings.groq_api_key:
            adapter = GroqAdapter(settings)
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
                "events": session.events,
                "tool_summaries": ui_tool_summaries(),
                "using_groq": bool(settings.groq_api_key),
                "model": settings.groq_model,
                "recommended_model": "llama-3.3-70b-versatile",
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
                "background_run_error",
            }
        ]
        latest = live_events[-1].payload.get("message") if live_events else None
        return {
            "running": run_state["running"],
            "error": run_state["error"],
            "latest_status": latest,
            "events": [
                {
                    "event_type": event.event_type,
                    "created_at": event.created_at.isoformat(),
                    "message": event.payload.get("message") or event.event_type,
                    "kind": event.payload.get("kind") or event.event_type,
                    "payload": event.payload,
                }
                for event in live_events[-50:]
            ],
            "block_count": len(session.blocks),
            "event_count": len(session.events),
        }

    @app.post("/reset")
    def reset():
        with run_lock:
            if run_state["running"]:
                return JSONResponse(
                    {"ok": False, "error": "Cannot reset while an agent loop is running."},
                    status_code=409,
                )
        session.reset()
        return {"ok": True}

    @app.post("/stop")
    def stop():
        session.stop()
        return {"ok": True}

    app.state.session = session
    app.state.registry = registry
    app.state.suite = suite
    app.state.run_state = run_state
    return app
