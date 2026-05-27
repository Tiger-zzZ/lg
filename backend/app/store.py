"""LangGraph store: Postgres when DATABASE_URL is set, otherwise in-memory."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from langgraph.store.base import BaseStore
from langgraph.store.memory import InMemoryStore

from app.config import Settings


@asynccontextmanager
async def open_store(settings: Settings) -> AsyncIterator[BaseStore]:
    """Shared LangGraph store.

    `langgraph dev` injects its own store and ignores this.
    """
    if not settings.database_url:
        yield InMemoryStore()
        return

    from langgraph.store.postgres.aio import AsyncPostgresStore

    async with AsyncPostgresStore.from_conn_string(
        settings.database_url,
        pool_config={"min_size": 1, "max_size": 5},
    ) as store:
        await store.setup()
        yield store
