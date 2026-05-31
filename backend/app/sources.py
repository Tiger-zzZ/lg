"""Public source search shared by the local graph and the A2A worker."""

from __future__ import annotations

import asyncio
import html
import logging
import re
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from functools import partial

import httpx
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, ValidationError, field_validator

logger = logging.getLogger(__name__)


class ResearchError(Exception):
    """A research failure with a message suitable for the client."""


class Source(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=500)
    url: HttpUrl
    snippet: str = Field(min_length=1, max_length=1200)

    @field_validator("url")
    @classmethod
    def public_url(cls, value: HttpUrl) -> HttpUrl:
        if value.username or value.password:
            raise ValueError("Source links must not contain credentials.")
        return value


Search = Callable[[str], Awaitable[list[Source]]]


def _text(value: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", value)).split())


def _source(title, url, excerpt) -> Source | None:
    if not isinstance(title, str) or not isinstance(excerpt, str):
        return None
    text = _text(excerpt)
    if len(text) > 1200:
        text = text[:1199].rsplit(" ", 1)[0] + "…"
    try:
        return Source(title=_text(title)[:500], url=url, snippet=text)
    except ValidationError:
        # A malformed record must not discard other results from this provider.
        return None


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
    sources = []
    for page in sorted(pages, key=lambda item: item.get("index", 0)):
        source = _source(page.get("title"), page.get("fullurl"), page.get("extract"))
        if source:
            sources.append(source)
    return sources


async def _crossref(client: httpx.AsyncClient, query: str) -> list[Source]:
    response = await client.get(
        "https://api.crossref.org/works",
        params={
            "query.bibliographic": query, "filter": "has-abstract:true",
            "select": "title,abstract,URL,published", "rows": 4,
        },
    )
    response.raise_for_status()
    sources = []
    for item in response.json()["message"]["items"]:
        title = item.get("title")
        if not isinstance(title, list) or not title or not isinstance(title[0], str):
            continue
        name = title[0]
        dates = item.get("published", {}).get("date-parts")
        if dates and dates[0] and isinstance(dates[0][0], int):
            name += f" ({dates[0][0]})"
        source = _source(name, item.get("URL"), item.get("abstract"))
        if source:
            sources.append(source)
    return sources[:3]


async def _provider_search(provider: Search, query: str) -> list[Source]:
    # Bound queueing and one retry together. This also leaves time to return
    # a partial response before the coordinator's A2A deadline.
    async with asyncio.timeout(29):
        try:
            return await provider(query)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout, httpx.RemoteProtocolError):
            await asyncio.sleep(0.6)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code not in (429, 502, 503, 504):
                raise
            delay = exc.response.headers.get("Retry-After", "1")
            if not delay.isdigit() or int(delay) > 3:
                raise
            await asyncio.sleep(int(delay))
        return await provider(query)


async def _search(wikipedia: Search, crossref: Search, query: str) -> list[Source]:
    results = await asyncio.gather(
        _provider_search(wikipedia, query),
        _provider_search(crossref, query),
        return_exceptions=True,
    )
    sources = []
    for provider, result in zip(("Wikipedia", "Crossref"), results):
        if isinstance(result, (httpx.HTTPError, TimeoutError, ResearchError, ValueError, KeyError, TypeError)):
            logger.warning("%s search failed (%s)", provider, type(result).__name__)
        elif isinstance(result, BaseException):
            raise result
        else:
            sources.extend(result)
    if all(isinstance(result, Exception) for result in results):
        raise ResearchError("Source search failed. Check access to Wikipedia and Crossref.")
    return sources


@asynccontextmanager
async def public_search(*, transport=None):
    # Public Crossref queries allow one concurrent request and one start per second.
    crossref_slot = asyncio.Lock()
    next_crossref = 0.0
    wiki_slots = asyncio.Semaphore(2)
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(12, connect=7),
        transport=transport,
        headers={"User-Agent": "lg-research/0.2 (local research assistant)"},
    ) as client:
        async def crossref(query: str):
            nonlocal next_crossref
            async with crossref_slot:
                clock = asyncio.get_running_loop().time
                if next_crossref > clock():
                    await asyncio.sleep(next_crossref - clock())
                next_crossref = clock() + 1
                return await _crossref(client, query)

        async def wikipedia(query: str):
            async with wiki_slots:
                return await _wikipedia(client, query)

        yield partial(_search, wikipedia, crossref)


async def search_sources(query: str) -> list[Source]:
    async with public_search() as search:
        return await search(query)
