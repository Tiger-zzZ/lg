import asyncio
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import HumanMessage, SystemMessage

from app.config import Settings
from app.models import ClaudeCodeResearchModel, get_chat_model, resolve_model_id
from app.sources import ResearchError


def test_resolve_model_id_adds_openai_prefix():
    assert resolve_model_id(Settings(openai_model="gpt-4o-mini")) == "openai:gpt-4o-mini"


def test_resolve_model_id_keeps_provider_prefix():
    assert (
        resolve_model_id(Settings(openai_model="openai:deepseek-chat"))
        == "openai:deepseek-chat"
    )


async def test_cli_research_keeps_retrieved_text_off_the_command_line(monkeypatch):
    proc = AsyncMock()
    proc.returncode = 0
    proc.communicate.return_value = (b'{"result":"Source note [1]","is_error":false}', None)
    start = AsyncMock(return_value=proc)
    monkeypatch.setattr("app.models.shutil.which", lambda _: "/cli/claude")
    monkeypatch.setattr(asyncio, "create_subprocess_exec", start)
    model = get_chat_model(Settings(research_provider="claude-code"))
    message = await model.ainvoke([SystemMessage(content="Read"), HumanMessage(content="Excerpt")])
    args = start.call_args.args
    assert "Excerpt" not in args
    assert args[args.index("--tools") + 1] == ""
    assert {"--safe-mode", "--strict-mcp-config", "--no-session-persistence"} <= set(args)
    proc.communicate.assert_awaited_once_with(b"Excerpt")
    assert not Path(start.call_args.kwargs["cwd"]).exists()
    assert message.content == "Source note [1]"


async def test_cli_error_does_not_expose_provider_details(monkeypatch):
    proc = AsyncMock()
    proc.returncode = 1
    proc.communicate.return_value = (b'{"is_error":true,"result":"private details"}', None)
    monkeypatch.setattr("app.models.shutil.which", lambda _: "/cli/claude")
    monkeypatch.setattr(asyncio, "create_subprocess_exec", AsyncMock(return_value=proc))
    with pytest.raises(ResearchError) as error:
        await ClaudeCodeResearchModel().ainvoke([SystemMessage(content="Read"), HumanMessage(content="Data")])
    assert "private details" not in str(error.value)
