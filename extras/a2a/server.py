"""A2A research worker. Start from backend with the a2a extra installed."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager

from a2a.helpers import get_message_text, new_data_part, new_task_from_user_message, new_text_message
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore, TaskUpdater
from a2a.types import AgentCapabilities, AgentCard, AgentInterface, AgentSkill, Role, TaskState
from starlette.applications import Starlette

from app.sources import ResearchError, Search, public_search, search_sources

HOST = os.environ.get("A2A_HOST", "127.0.0.1")
PORT = int(os.environ.get("A2A_PORT", "9999"))
BASE_URL = os.environ.get("A2A_URL", f"http://{HOST}:{PORT}/")


def build_agent_card(*, url: str = BASE_URL) -> AgentCard:
    return AgentCard(
        name="lg-research-agent",
        description="Search Wikipedia and Crossref for evidence on a research question.",
        version="0.2.0",
        default_input_modes=["text/plain"],
        default_output_modes=["application/json"],
        capabilities=AgentCapabilities(streaming=True),
        supported_interfaces=[
            AgentInterface(protocol_binding="JSONRPC", url=url, protocol_version="1.0")
        ],
        skills=[
            AgentSkill(
                id="research_notes",
                name="Research notes",
                description="Return a sources artifact with titles, URLs and excerpts.",
                tags=["research", "sources"],
            )
        ],
    )


class ResearchAgentExecutor(AgentExecutor):
    def __init__(self, search: Search = search_sources):
        self.search = search

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        task = context.current_task or new_task_from_user_message(context.message)
        if context.current_task is None:
            await event_queue.enqueue_event(task)
        updater = TaskUpdater(event_queue=event_queue, task_id=task.id, context_id=task.context_id)
        await updater.update_status(state=TaskState.TASK_STATE_WORKING)
        query = get_message_text(context.message).strip()
        try:
            if not query or len(query) > 500:
                raise ResearchError("Send a search query of 1 to 500 characters.")
            sources = await self.search(query)
        except ResearchError as exc:
            await updater.failed(new_text_message(str(exc), role=Role.ROLE_AGENT))
            return
        data = {"sources": [source.model_dump(mode="json") for source in sources]}
        await updater.add_artifact(name="sources", parts=[new_data_part(data, "application/json")])
        await updater.complete()

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        raise NotImplementedError("Cancellation is unavailable.")


def build_app(*, executor: AgentExecutor | None = None, url: str = BASE_URL) -> Starlette:
    card = build_agent_card(url=url)
    worker = executor or ResearchAgentExecutor()

    @asynccontextmanager
    async def lifespan(app):
        async with public_search() as search:
            if executor is None:
                worker.search = search
            yield

    handler = DefaultRequestHandler(
        agent_executor=worker,
        task_store=InMemoryTaskStore(),
        agent_card=card,
    )
    routes = [*create_agent_card_routes(card), *create_jsonrpc_routes(handler, "/")]
    return Starlette(routes=routes, lifespan=lifespan)


app = build_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=HOST, port=PORT, loop="asyncio")
