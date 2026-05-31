import json

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from app.api import create_app
from app.sources import Source
from tests.fakes import FakeToolChatModel


def thread(client):
    return client.post("/threads", json={"graph_id": "deep_research"}).json()


def run(client, params, **fields):
    response = client.post("/runs/stream", json={**params, **fields})
    assert response.status_code == 200
    return [
        json.loads(line.removeprefix("data: "))
        for line in response.text.splitlines()
        if line
    ]


def pending(frames):
    assert frames[-1] == {"type": "done"}
    assert frames[-2]["type"] == "interrupt"
    return frames[-2]["value"]


async def search(query):
    return [Source(title="Example", url="https://example.org/paper", snippet=query)]


def test_approval_is_bound_to_current_draft_and_thread(settings):
    with TestClient(create_app(settings, search=search)) as client:
        first, second = thread(client), thread(client)
        url = f"/threads/{first['thread_id']}/report"
        draft = pending(run(client, first, message="First question"))
        assert client.get(url).status_code == 404
        assert client.post("/runs/stream", json={**first, "message": "Next"}).status_code == 409
        rejected = run(client, first, resume="reject", draft_id=draft["draft_id"])
        assert rejected[0]["stage"] == "rejected"
        assert client.get(url).status_code == 404

        next_draft = pending(run(client, first, message="Second question"))
        assert "First question" not in next_draft["draft"]
        assert "Second question" in next_draft["draft"]
        old = {"resume": "approve", "draft_id": draft["draft_id"]}
        assert client.post("/runs/stream", json={**first, **old}).status_code == 409
        decision = {"resume": "approve", "draft_id": next_draft["draft_id"]}
        assert client.post("/runs/stream", json={**second, **decision}).status_code == 409
        saved = run(client, first, **decision)
        assert {"type": "report", "url": url} in saved
        assert client.get(url).text == next_draft["draft"]
        assert client.get(f"/threads/{second['thread_id']}/report").status_code == 404
        assert client.post("/runs/stream", json={**first, **decision}).status_code == 409

        other = pending(run(client, second, message="Independent question"))
        run(client, second, resume="approve", draft_id=other["draft_id"])
        assert client.get(url).text == next_draft["draft"]


def test_writer_gets_one_revision_and_can_only_cite_retrieved_sources(settings):
    model = FakeToolChatModel(responses=[
        AIMessage(content="one query\nanother query"),
        AIMessage(content="Unsupported claim [99]"),
        AIMessage(content="ACCEPT"),
        AIMessage(content="Revised but still unsupported [3]"),
    ])
    with TestClient(create_app(settings, model=model, search=search)) as client:
        frames = run(client, thread(client), message="Question")
    assert [f.get("stage") for f in frames].count("revise") == 1
    assert frames[-1]["type"] == "error"
    assert "invalid citations" in frames[-1]["content"]
    assert all(f["type"] != "interrupt" for f in frames)


def test_empty_sources_block_approval(settings):
    async def empty(query):
        return []

    with TestClient(create_app(settings, search=empty)) as client:
        frames = run(client, thread(client), message="Question")
    assert frames[-1]["type"] == "error"
    assert "No sources" in frames[-1]["content"]


def test_internal_exception_does_not_reach_the_stream(settings):
    async def broken(query):
        raise RuntimeError("private diagnostics")

    with TestClient(create_app(settings, search=broken)) as client:
        frames = run(client, thread(client), message="Question")
    assert frames[-1]["type"] == "error"
    assert "private diagnostics" not in str(frames)


def test_review_decision_is_separate_from_its_explanation(settings):
    model = FakeToolChatModel(responses=[
        AIMessage(content="storage"),
        AIMessage(content="A supported claim [1]"),
        AIMessage(content="ACCEPT\nThe excerpt supports the claim."),
    ])
    with TestClient(create_app(settings, model=model, search=search)) as client:
        frames = run(client, thread(client), message="Question")
        assert pending(frames)["draft"].startswith("A supported claim [1]")
        assert [f["feedback"] for f in frames if "feedback" in f] == ["The excerpt supports the claim."]
        assert all(f.get("stage") != "revise" for f in frames)


def test_revised_draft_must_pass_review(settings):
    model = FakeToolChatModel(responses=[
        AIMessage(content="example"),
        AIMessage(content="Claim [1]"),
        AIMessage(content="ACCEPTABLE but unsupported"),
        AIMessage(content="Different claim [1]"),
        AIMessage(content="ACCEPT\nREVISE. Still unsupported."),
    ])
    with TestClient(create_app(settings, model=model, search=search)) as client:
        params = thread(client)
        frames = run(client, params, message="Question")
        assert [f["feedback"] for f in frames if "feedback" in f] == [
            "ACCEPTABLE but unsupported", "ACCEPT\nREVISE. Still unsupported."
        ]
        assert frames[-1]["type"] == "error"
        assert not any(f["type"] == "interrupt" for f in frames)
        assert client.get(f"/threads/{params['thread_id']}/report").status_code == 404


def test_budget_error_explains_the_cause_without_provider_text(settings):
    import httpx
    from openai import UnprocessableEntityError

    class Unavailable(FakeToolChatModel):
        async def ainvoke(self, messages, **kwargs):
            body = {"code": "budget_exceeded", "message": "private account details"}
            response = httpx.Response(
                422, json=body, request=httpx.Request("POST", "https://example.org/chat")
            )
            raise UnprocessableEntityError("provider details", response=response, body=body)

    with TestClient(create_app(settings, model=Unavailable(responses=[]))) as client:
        frames = run(client, thread(client), message="Question")
        assert frames[-1]["type"] == "error"
        assert "budget" in frames[-1]["content"]
        assert "private" not in str(frames)
