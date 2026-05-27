from pathlib import Path

from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore

from app.graphs import GRAPH_BUILDERS, compile_graph
from app.graphs.deep_research import build_deep_research_agent
from app.graphs.supervisor import build_supervisor_graph
from tests.fakes import FakeToolChatModel


def test_all_graphs_registered():
    assert set(GRAPH_BUILDERS) == {"hello", "deep_research", "supervisor"}


def test_deep_research_compiles(tmp_path: Path):
    graph = build_deep_research_agent(
        model=FakeToolChatModel(responses=[AIMessage(content="ok")]),
        checkpointer=InMemorySaver(),
        store=InMemoryStore(),
        workspace_dir=tmp_path,
    )
    assert graph is not None
    assert {"plan", "research", "write", "review", "revise", "approval"} <= graph.nodes.keys()


def test_research_agent_builder_compiles():
    from app.graphs.supervisor import build_research_agent

    graph = build_research_agent(
        model=FakeToolChatModel(responses=[AIMessage(content="notes")])
    )
    assert graph is not None


def test_supervisor_compiles():
    graph = build_supervisor_graph(
        model=FakeToolChatModel(responses=[AIMessage(content="done")]),
        checkpointer=InMemorySaver(),
        store=InMemoryStore(),
    )
    assert graph is not None
    for name in ("supervisor", "research_agent", "writer_agent", "critic_agent"):
        assert name in graph.nodes


def test_deep_research_studio_export_has_no_custom_store(tmp_path: Path):
    graph = build_deep_research_agent(
        model=FakeToolChatModel(responses=[AIMessage(content="ok")]),
        workspace_dir=tmp_path,
    )
    assert getattr(graph, "store", None) is None


def test_compile_graph_unknown():
    try:
        compile_graph("nope")
    except KeyError as exc:
        assert "unknown graph" in str(exc)
    else:
        raise AssertionError("expected KeyError")
