import pytest

from app.config import Settings


@pytest.fixture
def settings(tmp_path):
    return Settings(
        research_provider="openai",
        workspace_dir=str(tmp_path),
        database_url=None,
        openai_api_key="",
        openai_base_url=None,
        a2a_research_url=None,
        mcp_enabled=False,
    )
