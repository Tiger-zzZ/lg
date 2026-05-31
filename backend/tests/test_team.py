import asyncio
import json

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from app.api import create_app
from app.graphs.deep_research import ANALYST, PLANNER, REVIEWER, WRITER
from app.sources import Source
from tests.test_research import pending, run, thread


def test_team_uses_independent_evidence_and_rechecks_revised_report(settings, monkeypatch):
    settings.research_provider = "claude-code"
    settings.mcp_enabled = True
    searches = []
    readers = []
    drafts = []
    reviews = []

    async def search(query):
        searches.append(query)
        if query == "cost":
            raise TimeoutError
        if query == "capacity":
            # The first search must not block the others or lose source ID 1.
            await asyncio.sleep(0.02)
        return [Source(title=query, url=f"https://example.org/{query}", snippet=f"Data on {query}")]

    class TextOnlyModel:
        async def ainvoke(self, messages):
            role = messages[0].content
            payload = json.loads(messages[1].content)
            if role.startswith(PLANNER):
                return AIMessage(content="capacity\nefficiency\ncost")
            if role == ANALYST:
                readers.append(payload)
                query = payload["query"]
                if query == "capacity":
                    await asyncio.sleep(0.02)
                if query == "efficiency":
                    return AIMessage(content="Wrong analyst's evidence [1]")
                return AIMessage(content=f'{query} note [{payload["sources"][0]["id"]}]')
            if role == REVIEWER:
                reviews.append(payload)
                return AIMessage(content="SEARCH: price\nCheck costs." if len(reviews) == 1 else "ACCEPT")
            assert role == WRITER
            drafts.append(payload)
            return AIMessage(content="Capacity [1]" if len(drafts) == 1 else "Capacity and price [1][3]")

    async def unexpected_mcp(*args):
        raise AssertionError("The text-only provider must not launch MCP.")

    monkeypatch.setattr("app.api.get_chat_model", lambda _: TextOnlyModel())
    monkeypatch.setattr("app.api.load_mcp_tools", unexpected_mcp)
    with TestClient(create_app(settings, search=search)) as client:
        health = client.get("/health").json()
        assert health["model"] == "Claude Code" and health["llm_configured"]
        assert health["graphs"] == ["deep_research"]
        params = thread(client)
        events = run(client, params, message="Compare storage", team=True)
        draft = pending(events)
        assert "Capacity and price [1] [3]" in draft["draft"]
        assert "[3] [price](https://example.org/price)" in draft["draft"]
        assert "https://example.org/efficiency" not in draft["draft"]
        saved = run(client, params, resume="approve", draft_id=draft["draft_id"])
        assert saved[0]["stage"] == "saved"

    assert searches == ["capacity", "efficiency", "cost", "price"]
    assert [event["title"] for event in events if event["type"] == "source"] == [
        "capacity", "efficiency", "price"
    ]
    assert [r["query"] for r in readers] == ["capacity", "efficiency", "price"]
    assert all([s["title"] for s in r["sources"]] == [r["query"]] for r in readers)
    activity = [event for event in events if event.get("stage") == "analyst"]
    assert [event["status"] for event in activity[:2]] == ["started", "started"]
    assert [e["source_ids"] for e in activity if e["status"] == "started"] == [[1], [2], [3]]
    assert "Wrong analyst" not in str(events)
    assert [n["query"] for n in drafts[1]["analyst_notes"]] == ["capacity", "price"]
    assert len(reviews) == 2 and all("analyst_notes" not in review for review in reviews)
    assert [len(review["sources"]) for review in reviews] == [2, 3]


def test_source_digest_requires_a_model_for_team_mode(settings):
    with TestClient(create_app(settings)) as client:
        body = {**thread(client), "message": "Question", "team": True}
        assert client.post("/runs/stream", json=body).status_code == 400
