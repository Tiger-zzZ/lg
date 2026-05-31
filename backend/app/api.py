from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx
import openai
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from langchain_core.messages import HumanMessage
from langgraph.types import Command
from pydantic import BaseModel

from app.checkpointer import open_checkpointer
from app.config import Settings
from app.graphs import GRAPH_BUILDERS, compile_graph
from app.graphs.deep_research import report_path
from app.mcp import load_mcp_tools
from app.models import get_chat_model
from app.sources import ResearchError, Search, public_search
from app.sse import encode_stream_item, sse_frame
from app.store import open_store

router = APIRouter()
logger = logging.getLogger(__name__)


def create_app(settings: Settings, *, model=None, search: Search | None = None) -> FastAPI:
    use_claude_code = settings.research_provider == "claude-code"

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with (
            open_checkpointer(settings) as checkpointer,
            open_store(settings) as store,
            public_search() as lookup,
        ):
            chat = model or get_chat_model(settings)
            tools = []
            if settings.mcp_enabled and not use_claude_code:
                tool_dir = Path(settings.workspace_dir) / "tools"
                tool_dir.mkdir(parents=True, exist_ok=True)
                tools = await load_mcp_tools(settings, str(tool_dir))
            app.state.graphs = {
                name: compile_graph(
                    name,
                    checkpointer=checkpointer,
                    model=chat if name != "deep_research" or app.state.has_model else None,
                    store=store,
                    tools=tools,
                    workspace_dir=settings.workspace_dir,
                    search=search or lookup,
                    a2a_research_url=str(settings.a2a_research_url) if settings.a2a_research_url else None,
                )
                for name in (["deep_research"] if use_claude_code else GRAPH_BUILDERS)
            }
            yield

    app = FastAPI(title="lg research", version="0.2.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.has_model = use_claude_code or model is not None or bool(settings.openai_api_key)
    app.state.busy = set()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router)
    return app


class ThreadCreate(BaseModel):
    graph_id: str = "hello"


class ThreadOut(BaseModel):
    thread_id: UUID
    graph_id: str


class StreamRequest(BaseModel):
    graph_id: str = "hello"
    thread_id: UUID
    message: str | None = None
    resume: Any | None = None
    draft_id: UUID | None = None
    team: bool = False


@router.get("/health")
async def health(request: Request) -> dict[str, Any]:
    state = request.app.state
    settings = state.settings
    return {
        "status": "ok",
        "graphs": list(state.graphs),
        "llm_configured": state.has_model,
        "a2a_configured": bool(settings.a2a_research_url),
        "model": "Claude Code" if settings.research_provider == "claude-code" else settings.openai_model,
        "checkpointer": "postgres" if settings.database_url else "memory",
    }


@router.get("/graphs")
async def list_graphs(request: Request) -> dict[str, list[str]]:
    return {"graphs": list(request.app.state.graphs)}


@router.post("/threads", response_model=ThreadOut)
async def create_thread(request: Request, body: ThreadCreate) -> ThreadOut:
    if body.graph_id not in request.app.state.graphs:
        raise HTTPException(status_code=404, detail="Unknown graph.")
    return ThreadOut(thread_id=uuid4(), graph_id=body.graph_id)


@router.get("/threads/{thread_id}/report")
async def download_report(request: Request, thread_id: UUID) -> FileResponse:
    workspace = Path(request.app.state.settings.workspace_dir)
    path = report_path(workspace, str(thread_id))
    if path.is_symlink() or not path.is_file():
        raise HTTPException(status_code=404, detail="No approved report.")
    return FileResponse(path, media_type="text/markdown", filename=f"report-{thread_id}.md")


async def reserve_thread(request: Request, body: StreamRequest):
    # A decision must apply to the checkpoint validated by this same request.
    busy = request.app.state.busy
    if body.thread_id in busy:
        raise HTTPException(status_code=409, detail="This thread is already running.")
    busy.add(body.thread_id)
    try:
        yield body
    finally:
        busy.remove(body.thread_id)


def _model_error(exc: Exception) -> str:
    """Translate provider failures without echoing upstream payloads or credentials."""
    if isinstance(exc, (TimeoutError, openai.APITimeoutError, httpx.TimeoutException)):
        return "The model timed out. Try a shorter question or a faster model."
    if isinstance(exc, (openai.APIConnectionError, httpx.RequestError)):
        return "Could not reach the model provider. Check OPENAI_BASE_URL and network access."
    if isinstance(exc, (openai.APIStatusError, httpx.HTTPStatusError)):
        response = exc.response
        if "budget_exceeded" in response.text.lower() or "insufficient_quota" in response.text.lower():
            return "The model provider's budget or quota is exhausted. Check billing or switch providers."
        if response.status_code in (401, 403):
            return "Model access denied. Check OPENAI_API_KEY and model permissions."
        if response.status_code == 429:
            return "The model provider is rate limiting requests. Try again later."
        if response.status_code in (400, 404, 422):
            return "The provider rejected this model request. Check OPENAI_MODEL and OPENAI_BASE_URL."
        return "The model provider is unavailable. Try again later."
    return "Run failed. Check model access and server settings."


@router.post("/runs/stream")
async def stream_run(
    request: Request, body: StreamRequest = Depends(reserve_thread)
) -> StreamingResponse:
    app = request.app.state
    graph = app.graphs.get(body.graph_id)
    if graph is None:
        raise HTTPException(status_code=404, detail="Unknown graph.")
    if body.resume is None and not (body.message or "").strip():
        raise HTTPException(status_code=400, detail="A message or decision is required.")

    research = body.graph_id == "deep_research"
    if body.team and not research:
        raise HTTPException(status_code=400, detail="Team mode is available for deep research.")
    if body.team and not app.has_model:
        raise HTTPException(status_code=400, detail="Configure a model to use team mode.")
    if not research and not app.has_model:
        raise HTTPException(status_code=400, detail="Set OPENAI_API_KEY to use this graph.")
    thread = str(body.thread_id) if research else f"{body.graph_id}:{body.thread_id}"
    config = {"configurable": {"thread_id": thread}}
    if research:
        snapshot = await graph.aget_state(config)
        if body.resume is not None:
            if body.message is not None or body.resume not in ("approve", "reject"):
                raise HTTPException(status_code=400, detail="Send approve or reject.")
            if not snapshot.interrupts or snapshot.values["draft_id"] != str(body.draft_id):
                raise HTTPException(status_code=409, detail="This draft is no longer pending.")
        elif snapshot.interrupts:
            raise HTTPException(status_code=409, detail="Review the pending draft first.")

    if body.resume is not None:
        decision = {"resume": body.resume, "draft_id": str(body.draft_id)} if research else body.resume
        payload = Command(resume=decision)
    else:
        payload = {"messages": [HumanMessage(content=body.message)]}
        if research:
            payload["team"] = body.team

    async def event_source():
        try:
            async for item in graph.astream(
                payload,
                config=config,
                stream_mode=["custom", "updates"] if research else ["messages", "updates"],
                subgraphs=not research,
            ):
                for frame in encode_stream_item(item):
                    yield sse_frame(frame)
            yield sse_frame({"type": "done"})
        except ResearchError as exc:
            yield sse_frame({"type": "error", "content": str(exc)})
        except Exception as exc:
            logger.error("Run failed in %s (%s)", body.graph_id, type(exc).__name__)
            yield sse_frame({"type": "error", "content": _model_error(exc)})

    return StreamingResponse(event_source(), media_type="text/event-stream")
