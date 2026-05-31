import json
import sys
from functools import partial
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from pydantic import HttpUrl

from app.a2a_client import delegate_search
from app.api import create_app
from app.sources import ResearchError
from tests.demo import QUESTION, REPORT, SEARCHES
from tests.fakes import FakeToolChatModel
from tests.test_research import pending, run, thread

pytest.importorskip("a2a")
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "extras" / "a2a"))
from server import ResearchAgentExecutor, build_app


def test_research_graph_uses_a2a_task_and_source_artifact(settings, monkeypatch):
    calls = []

    async def remote(query):
        calls.append(query)
        return [SEARCHES[query], SEARCHES[query]]

    worker = build_app(executor=ResearchAgentExecutor(remote), url="http://worker/")
    with TestClient(worker) as client:
        card = client.get("/.well-known/agent-card.json").json()
        assert card["skills"][0]["id"] == "research_notes"
        assert card["supportedInterfaces"][0]["protocolBinding"] == "JSONRPC"
        assert card["supportedInterfaces"][0]["url"] == "http://worker/"

    rpc = partial(delegate_search, transport=httpx.ASGITransport(app=worker))
    monkeypatch.setattr("app.a2a_client.delegate_search", rpc)
    settings.a2a_research_url = HttpUrl("http://worker/")
    model = FakeToolChatModel(responses=[
        AIMessage(content="\n".join(SEARCHES)),
        AIMessage(content="Initial draft [1]"),
        AIMessage(content="REVISE. Describe the inverter."),
        AIMessage(content=REPORT),
        AIMessage(content="ACCEPT"),
    ])
    with TestClient(create_app(settings, model=model)) as client:
        params = thread(client)
        frames = run(client, params, message=QUESTION)
        assert calls == list(SEARCHES)
        assert [f["query"] for f in frames if "query" in f] == calls
        assert [f["id"] for f in frames if f["type"] == "source"] == [1, 2]
        assert [f["stage"] for f in frames if "stage" in f][-4:] == ["review", "revise", "review", "approval"]
        draft = pending(frames)
        assert draft["draft"].startswith(REPORT)
        assert all(str(source.url) in draft["draft"] for source in SEARCHES.values())
        events = run(client, params, resume="approve", draft_id=draft["draft_id"])
        url = next(event["url"] for event in events if event["type"] == "report")
        assert client.get(url).text == draft["draft"]


async def test_failed_worker_cannot_generate_a_report():
    async def failure(query):
        raise ResearchError("Search unavailable.")

    worker = build_app(executor=ResearchAgentExecutor(failure))
    with pytest.raises(ResearchError, match="did not complete"):
        await delegate_search("http://worker/", "test", transport=httpx.ASGITransport(app=worker))


async def test_remote_non_http_source_is_rejected():
    def invalid(request):
        source = {"title": "Example", "url": "file:///private", "snippet": "excerpt"}
        return httpx.Response(200, json={
            "jsonrpc": "2.0",
            "id": json.loads(request.content)["id"],
            "result": {"task": {
                "status": {"state": "TASK_STATE_COMPLETED"},
                "artifacts": [{"name": "sources", "parts": [{"data": {"sources": [source]}}]}],
            }},
        })

    with pytest.raises(ResearchError, match="invalid source"):
        await delegate_search("http://worker/", "test", transport=httpx.MockTransport(invalid))


def test_supervisor_hands_off_to_three_workers_and_calls_a2a(settings, monkeypatch):
    calls = []

    async def remote(query):
        calls.append(query)
        return [SEARCHES[query]]

    def tool(name, **args):
        return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": name}])

    worker = build_app(executor=ResearchAgentExecutor(remote))
    rpc = partial(delegate_search, transport=httpx.ASGITransport(app=worker))
    monkeypatch.setattr("app.a2a_client.delegate_search", rpc)
    settings.a2a_research_url = HttpUrl("http://worker/")
    model = FakeToolChatModel(responses=[
        tool("transfer_to_research_agent"),
        tool("find_sources", query="solar inverter"),
        AIMessage(content="Notes on inverters"),
        tool("transfer_to_writer_agent"),
        AIMessage(content="Draft report"),
        tool("transfer_to_critic_agent"),
        AIMessage(content="ACCEPT"),
        AIMessage(content="Final report"),
    ])
    with TestClient(create_app(settings, model=model)) as client:
        params = client.post("/threads", json={"graph_id": "supervisor"}).json()
        frames = run(client, params, message=QUESTION)

    assert calls == ["solar inverter"]
    assert [f["agent"] for f in frames if f["type"] == "message" and "agent" in f] == [
        "research_agent", "writer_agent", "critic_agent", "supervisor"
    ]
    result = next(f for f in frames if f.get("name") == "find_sources")
    assert "https://en.wikipedia.org/wiki/Solar_inverter" in result["content"]
    assert frames[-2]["content"] == "Final report"
