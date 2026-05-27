from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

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
from app.sources import ResearchError, Search, search_sources
from app.sse import encode_stream_item, sse_frame
from app.store import open_store

router = APIRouter()
logger = logging.getLogger(__name__)


def create_app(settings: Settings, *, model=None, search: Search = search_sources) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with open_checkpointer(settings) as checkpointer, open_store(settings) as store:
            chat = model or get_chat_model(settings)
            tool_dir = Path(settings.workspace_dir) / "tools"
            if settings.mcp_enabled:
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
                    search=search,
                    a2a_research_url=str(settings.a2a_research_url) if settings.a2a_research_url else None,
                )
                for name in GRAPH_BUILDERS
            }
            yield

    app = FastAPI(title="lg research", version="0.2.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.has_model = model is not None or bool(settings.openai_api_key)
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


@router.get("/health")
async def health(request: Request) -> dict[str, Any]:
    state = request.app.state
    settings = state.settings
    return {
        "status": "ok",
        "graphs": list(state.graphs),
        "llm_configured": state.has_model,
        "a2a_configured": bool(settings.a2a_research_url),
        "model": settings.openai_model,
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

    payload = (
        Command(resume=body.resume) if body.resume is not None
        else {"messages": [HumanMessage(content=body.message)]}
    )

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
            yield sse_frame({"type": "error", "content": "Run failed. Check model access and server settings."})

    return StreamingResponse(event_source(), media_type="text/event-stream")
