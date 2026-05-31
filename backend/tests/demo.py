"""Offline UI fixture for the question "How do solar panels generate electricity?"."""

import asyncio
import json
from tempfile import TemporaryDirectory

import uvicorn
from langchain_core.messages import AIMessage

from app.api import create_app
from app.config import Settings
from app.graphs.deep_research import ANALYST, PLANNER, WRITER
from app.sources import Source
from tests.fakes import FakeToolChatModel

QUESTION = "How do solar panels generate electricity?"
SEARCHES = {
    "photovoltaic effect": Source(
        title="Photovoltaic effect",
        url="https://en.wikipedia.org/wiki/Photovoltaic_effect",
        snippet="Light can create a voltage and an electric current in a semiconductor.",
    ),
    "solar inverter": Source(
        title="Solar inverter",
        url="https://en.wikipedia.org/wiki/Solar_inverter",
        snippet="A solar inverter converts a panel's direct current into alternating current.",
    ),
}
REPORT = """# How solar panels generate electricity

Solar cells convert light into electricity. An inverter then changes the current
into a form used by ordinary household appliances. [1] [2]

## From sunlight to current

Light creates a voltage in a semiconductor. Connecting the cell to a circuit
allows current to flow. This is the photovoltaic effect. [1]

## Connecting the panels

The panels produce direct current. An inverter converts that output into
alternating current. [2]

## Limits

These excerpts describe the conversion process. They do not predict output
for a particular installation."""


async def search(query: str) -> list[Source]:
    await asyncio.sleep(0.35)
    return [SEARCHES[query]]


class DemoModel(FakeToolChatModel):
    async def ainvoke(self, messages, **kwargs):
        role, payload = messages
        if role.content.startswith(PLANNER):
            return AIMessage(content="\n".join(SEARCHES))
        if role.content == ANALYST:
            await asyncio.sleep(0.25)
            source = json.loads(payload.content)["sources"][0]
            return AIMessage(content=f'{source["excerpt"]} [{source["id"]}]')
        return AIMessage(content=REPORT if role.content == WRITER else "ACCEPT")


if __name__ == "__main__":
    with TemporaryDirectory() as workspace:
        settings = Settings(
            workspace_dir=workspace, database_url=None, openai_api_key="",
            openai_model="Offline demo", a2a_research_url=None, mcp_enabled=False,
        )
        app = create_app(settings, model=DemoModel(responses=[]), search=search)
        uvicorn.run(app, host="127.0.0.1", port=8010)
