import asyncio
import json
import shutil
from tempfile import TemporaryDirectory

from langchain.chat_models import init_chat_model
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.config import Settings, get_settings
from app.sources import ResearchError


class ClaudeCodeResearchModel:
    """One isolated, text-only CLI call for each research role."""

    async def ainvoke(self, messages: list[SystemMessage | HumanMessage]) -> AIMessage:
        system, task = messages
        executable = shutil.which("claude")
        if not executable:
            raise ResearchError("Install and sign in to Claude Code, then restart the research server.")
        # The role comes from the graph. Only stdin carries the question and retrieved text.
        with TemporaryDirectory(prefix="lg-research-") as cwd:
            proc = await asyncio.create_subprocess_exec(
                executable, "-p", "--safe-mode", "--tools", "", "--strict-mcp-config",
                "--disable-slash-commands", "--no-session-persistence", "--output-format", "json",
                "--model", "haiku", "--system-prompt", system.content,
                cwd=cwd, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            try:
                stdout, _ = await asyncio.wait_for(proc.communicate(task.content.encode()), 120)
            except TimeoutError as exc:
                raise ResearchError("Claude Code timed out. Try a narrower question.") from exc
            finally:
                if proc.returncode is None:
                    try:
                        proc.kill()
                    except ProcessLookupError:
                        pass
                    await proc.wait()

        # Diagnostics can include account details and excerpts from the input.
        try:
            result = json.loads(stdout)
        except ValueError:
            raise ResearchError("Check Claude Code sign-in and support for --safe-mode.") from None
        if proc.returncode or not isinstance(result, dict) or result.get("is_error"):
            raise ResearchError("Claude Code failed. Check your sign-in, model access and usage limits.")
        if not isinstance(result.get("result"), str):
            raise ResearchError("Claude Code returned no report text.")
        return AIMessage(content=result["result"])


def resolve_model_id(settings: Settings) -> str:
    model = (settings.openai_model or "gpt-4o-mini").strip()
    if ":" in model:
        return model
    return f"openai:{model}"


def get_chat_model(settings: Settings | None = None) -> BaseChatModel | ClaudeCodeResearchModel:
    settings = settings or get_settings()
    if settings.research_provider == "claude-code":
        return ClaudeCodeResearchModel()
    kwargs: dict = {
        "api_key": settings.openai_api_key or "not-set",
        "timeout": 90,
        "max_retries": 0,
    }
    if settings.openai_base_url:
        kwargs["base_url"] = settings.openai_base_url
    return init_chat_model(resolve_model_id(settings), **kwargs)
