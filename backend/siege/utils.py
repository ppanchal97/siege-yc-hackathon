"""Shared utilities for siege agents."""

import logging
import os

from .config import settings

logger = logging.getLogger(__name__)


def get_oauth_token() -> str | None:
    """Extract the first OAuth token from the comma-separated OAUTH_TOKENS setting."""
    tokens = settings.oauth_tokens.split(",")
    return tokens[0].strip() if tokens and tokens[0].strip() else None


def build_agent_env() -> dict[str, str]:
    """Build environment dict for ClaudeSDKClient, matching fleet_engine patterns.

    - Strips VIRTUAL_ENV so SDK subprocess uses system Python
    - Sets CLAUDE_CODE_OAUTH_TOKEN for authentication
    - Sets MAX_THINKING_TOKENS for extended reasoning
    """
    # Strip VIRTUAL_ENV and all CLAUDE* session vars to avoid nested-session detection
    env = {
        k: v
        for k, v in os.environ.items()
        if k != "VIRTUAL_ENV" and not k.startswith("CLAUDECODE") and not k.startswith("CLAUDE_CODE_")
    }

    # Strip venv bin from PATH
    if "PATH" in env:
        venv_bin = os.path.join(os.environ.get("VIRTUAL_ENV", ""), "bin")
        env["PATH"] = os.pathsep.join(
            p for p in env["PATH"].split(os.pathsep) if p != venv_bin
        )

    env["MAX_THINKING_TOKENS"] = "31999"

    # SDK merges our env ON TOP of os.environ, so we must explicitly
    # unset nested-session detection vars (empty string = unset for the check)
    env["CLAUDECODE"] = ""
    env["CLAUDE_CODE_SSE_PORT"] = ""
    env["CLAUDE_CODE_ENTRYPOINT"] = ""

    oauth_token = get_oauth_token()
    if oauth_token:
        env["CLAUDE_CODE_OAUTH_TOKEN"] = oauth_token

    return env


def truncate_tool_input(input_data) -> dict:
    """Truncate tool input for broadcasting (avoid huge payloads)."""
    if not isinstance(input_data, dict):
        return {"raw": str(input_data)[:200]}
    result = {}
    for k, v in input_data.items():
        if isinstance(v, str) and len(v) > 200:
            result[k] = v[:200] + "..."
        else:
            result[k] = v
    return result


def stderr_handler(line: str) -> None:
    """Log SDK stderr output."""
    logger.warning(f"[SDK stderr] {line}")
