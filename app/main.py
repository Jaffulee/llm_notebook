import json

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from audited_agent.config import get_settings
from audited_agent.controller import AgentController
from audited_agent.llm_adapters.groq_adapter import GroqAdapter
from audited_agent.llm_adapters.scripted_adapter import ScriptedWikiAdapter
from audited_agent.session import SessionStore
from audited_agent.tools.registry import ToolRegistry
from examples.mcp_docs_explorer.tools import build_docs_tools
from examples.wiki.tools import build_wiki_tools


settings = get_settings()
session = SessionStore()
registry = ToolRegistry(build_wiki_tools() + build_docs_tools())

app = FastAPI(title="LLM Notebook")
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")


def to_json(value: object) -> str:
    return json.dumps(value, indent=2, default=str)


templates.env.filters["to_json"] = to_json


def build_controller() -> AgentController:
    if settings.groq_api_key:
        adapter = GroqAdapter(settings)
    else:
        adapter = ScriptedWikiAdapter()
    return AgentController(adapter=adapter, registry=registry, session=session, settings=settings)


@app.get("/")
def index(request: Request):
    return templates.TemplateResponse(
        request,
        "index.html",
        context={
            "request": request,
            "blocks": session.blocks,
            "events": session.events,
            "tool_summaries": registry.summaries(),
            "using_groq": bool(settings.groq_api_key),
            "model": settings.groq_model,
        },
    )


@app.post("/ask")
async def ask(request: Request):
    payload = await request.json()
    message = str(payload.get("message", "")).strip()
    if not message:
        return JSONResponse({"ok": False, "error": "Message is required."}, status_code=400)

    controller = build_controller()
    controller.submit(message)
    return {"ok": True}


@app.post("/reset")
def reset():
    session.reset()
    return {"ok": True}


@app.post("/stop")
def stop():
    session.stop()
    return {"ok": True}
