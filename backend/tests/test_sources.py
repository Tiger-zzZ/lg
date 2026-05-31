import httpx

from app.sources import public_search


async def test_transient_retry_and_malformed_results_preserve_good_records(monkeypatch):
    calls = []
    waits = []

    async def sleep(seconds):
        waits.append(seconds)

    def respond(request):
        host = request.url.host
        calls.append(host)
        if host == "en.wikipedia.org":
            if calls.count(host) == 1:
                raise httpx.ConnectError("connection interrupted")
            return httpx.Response(200, json={"query": {"pages": [
                {"title": "Unsafe", "fullurl": "file:///bad", "extract": "Skip me"},
                {"title": "Storage", "fullurl": "https://example.org/topic", "extract": "Good excerpt"},
            ]}})
        return httpx.Response(200, json={"message": {"items": [
            {"title": [], "abstract": "Missing title"},
            {"title": ["Paper"], "URL": "https://doi.org/10.1000/example",
             "abstract": "<jats:p>Paper &amp; evidence</jats:p>", "published": {"date-parts": [[2024]]}},
        ]}})

    monkeypatch.setattr("app.sources.asyncio.sleep", sleep)
    async with public_search(transport=httpx.MockTransport(respond)) as search:
        result = await search("energy storage")
    assert [s.title for s in result] == ["Storage", "Paper (2024)"]
    assert result[1].snippet == "Paper & evidence"
    assert calls.count("en.wikipedia.org") == 2 and len(waits) == 1


async def test_crossref_queries_queue_independently_of_wikipedia():
    import asyncio

    starts = []
    wiki_requests = []

    async def respond(request):
        if request.url.host == "en.wikipedia.org":
            wiki_requests.append(request.url.params["gsrsearch"])
            return httpx.Response(200, json={})
        starts.append(asyncio.get_running_loop().time())
        return httpx.Response(200, json={"message": {"items": []}})

    async with public_search(transport=httpx.MockTransport(respond)) as search:
        await asyncio.gather(search("first"), search("second"))
    assert len(starts) == 2 and starts[1] - starts[0] >= 0.95
    assert wiki_requests == ["first", "second"]
