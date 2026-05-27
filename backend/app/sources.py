"""Public source search shared by the local graph and the A2A worker."""

from __future__ import annotations

import asyncio
import html
import logging
import re
from collections.abc import Awaitable, Callable

import httpx
from pydantic import BaseModel, ConfigDict, Field, HttpUrl

logger = logging.getLogger(__name__)


class ResearchError(Exception):
    """A research failure with a message suitable for the client."""


class Source(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=500)
    url: HttpUrl
    snippet: str = Field(min_length=1, max_length=1200)


Search = Callable[[str], Awaitable[list[Source]]]


def _text(value: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", value)).split())


async def _wikipedia(client: httpx.AsyncClient, query: str) -> list[Source]:
    response = await client.get(
        "https://en.wikipedia.org/w/api.php",
        params={
            "action": "query", "generator": "search", "gsrsearch": query, "gsrlimit": 3,
            "prop": "extracts|info", "exintro": 1, "explaintext": 1, "exchars": 800,
            "inprop": "url", "format": "json", "formatversion": 2,
        },
    )
    response.raise_for_status()
    body = response.json()
    if "error" in body:
        raise ResearchError("Wikipedia could not complete the search.")
    pages = body.get("query", {}).get("pages", [])
    return [
        Source(title=page["title"], url=page["fullurl"], snippet=_text(page["extract"])[:1200])
        for page in sorted(pages, key=lambda item: item["index"])
        if page.get("extract", "").strip()
    ]


async def _crossref(client: httpx.AsyncClient, query: str) -> list[Source]:
    response = await client.get(
        "https://api.crossref.org/works",
        params={
            "query.bibliographic": query, "filter": "has-abstract:true",
            "select": "title,abstract,URL", "rows": 3,
        },
    )
    response.raise_for_status()
    return [
        Source(title=_text(item["title"][0])[:500], url=item["URL"], snippet=_text(item["abstract"])[:1200])
        for item in response.json()["message"]["items"]
        if item.get("title") and item.get("abstract")
    ]


async def search_sources(query: str) -> list[Source]:
    async with httpx.AsyncClient(
        timeout=15, headers={"User-Agent": "lg-research/0.2 (local research assistant)"}
    ) as client:
        results = await asyncio.gather(
            _wikipedia(client, query), _crossref(client, query), return_exceptions=True
        )
    sources = []
    for provider, result in zip(("Wikipedia", "Crossref"), results):
        if isinstance(result, (httpx.HTTPError, ResearchError, ValueError, KeyError, TypeError)):
            logger.warning("%s search failed (%s)", provider, type(result).__name__)
        elif isinstance(result, BaseException):
            raise result
        else:
            sources.extend(result)
    if all(isinstance(result, Exception) for result in results):
        raise ResearchError("Source search failed. Check access to Wikipedia and Crossref.")
    return sources
