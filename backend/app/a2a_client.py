"""A2A 1.0 JSON-RPC client for the research_notes skill."""

from __future__ import annotations

import asyncio
from uuid import uuid4

import httpx

from app.sources import ResearchError, Search, Source


def select_search(url: str | None, local: Search) -> Search:
    async def search(query: str) -> list[Source]:
        try:
            async with asyncio.timeout(35):
                return await delegate_search(url, query) if url else await local(query)
        except TimeoutError as exc:
            raise ResearchError("Source search timed out. Try again later.") from exc

    return search


async def delegate_search(url: str, query: str, *, transport=None) -> list[Source]:
    request_id = str(uuid4())
    payload = {
        "jsonrpc": "2.0",
        "id": request_id,
        "method": "SendMessage",
        "params": {
            "message": {
                "messageId": str(uuid4()),
                "role": "ROLE_USER",
                "parts": [{"text": query}],
            },
        },
    }
    try:
        async with httpx.AsyncClient(transport=transport, timeout=40) as client:
            response = await client.post(url, json=payload, headers={"A2A-Version": "1.0"})
            response.raise_for_status()
        body = response.json()
        if body["jsonrpc"] != "2.0" or body["id"] != request_id or "error" in body:
            raise ResearchError("The A2A worker rejected the request.")
        task = body["result"]["task"]
        if task["status"]["state"] != "TASK_STATE_COMPLETED":
            raise ResearchError("The A2A worker did not complete the search.")
        artifact = next(a for a in task["artifacts"] if a["name"] == "sources")
        sources = artifact["parts"][0]["data"]["sources"]
        if not isinstance(sources, list):
            raise ResearchError("Expected a list of sources from the A2A worker.")
        return [Source.model_validate(source) for source in sources[:6]]
    except httpx.TimeoutException as exc:
        raise ResearchError("The A2A research worker timed out.") from exc
    except httpx.HTTPStatusError as exc:
        raise ResearchError(f"The A2A worker returned HTTP {exc.response.status_code}. Check A2A_RESEARCH_URL.") from exc
    except httpx.HTTPError as exc:
        raise ResearchError("Could not reach the A2A research worker.") from exc
    except (ValueError, KeyError, IndexError, TypeError, StopIteration) as exc:
        raise ResearchError("The A2A worker returned an invalid source artifact.") from exc
