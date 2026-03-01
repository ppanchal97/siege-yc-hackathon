"""Attack agent — executes a single attack chain against the target.

Supports two modes:
  - Browser agent (debug_port set): Uses Chrome DevTools MCP, no Bash
  - Terminal agent (debug_port=None): Uses Bash (curl/python3), no browser
"""

import logging
import time

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    ResultMessage,
    ToolUseBlock,
)
from claude_agent_sdk.types import StreamEvent

from .config import settings
from .events import SiegeEvent
from .memory_tools import create_siege_tools
from .prompts import BROWSER_AGENT_PROMPT, TERMINAL_AGENT_PROMPT
from .utils import build_agent_env, stderr_handler, truncate_tool_input
from .ws_manager import ws_manager

logger = logging.getLogger(__name__)

STREAM_THROTTLE_SEC = 0.05  # 50ms


class AttackAgent:
    def __init__(
        self,
        agent_id: str,
        run_id: str,
        chain: dict,
        target_url: str,
        debug_port: int | None = None,
        mcp_override: dict | None = None,
        prompt_override: str | None = None,
    ):
        self.agent_id = agent_id
        self.run_id = run_id
        self.chain = chain
        self.target_url = target_url
        self.debug_port = debug_port  # None = terminal agent
        self.mcp_override = mcp_override  # Custom MCP servers (fingerprint agent)
        self.prompt_override = prompt_override  # Custom prompt (fingerprint agent)
        self._last_text_broadcast = 0.0
        self._pending_text = ""
        self._pending_thinking = ""

    @property
    def is_browser_agent(self) -> bool:
        return self.debug_port is not None

    async def run(self) -> None:
        """Execute the assigned attack chain."""
        chain_name = self.chain.get("name", "Unknown")
        mode = "browser" if self.is_browser_agent else "terminal"
        logger.info(f"[{self.agent_id}] Starting ({mode}): {chain_name}")

        # Use prompt override (fingerprint agent) or format from chain
        if self.prompt_override:
            prompt = self.prompt_override
        else:
            tasks_formatted = "\n".join(
                f"  {i}. {task}"
                for i, task in enumerate(self.chain.get("tasks", []), 1)
            )
            prompt_template = BROWSER_AGENT_PROMPT if self.is_browser_agent else TERMINAL_AGENT_PROMPT
            prompt = prompt_template.format(
                chain_name=chain_name,
                chain_category=self.chain.get("category", "general"),
                chain_tasks=tasks_formatted,
                target_url=self.target_url,
            )

        # Use MCP override (fingerprint agent) or build from agent type
        if self.mcp_override:
            mcp_servers = self.mcp_override
        else:
            siege_tools = create_siege_tools(self.agent_id, self.run_id)
            mcp_servers = {"siege": siege_tools}

        # Build disallowed tools list
        disallowed = [
            "Read", "Write", "Edit", "Glob", "Grep",
            "WebFetch", "WebSearch", "Agent", "NotebookEdit",
        ]

        if self.is_browser_agent:
            # Browser agent: Chrome DevTools MCP, no Bash
            mcp_servers["browser"] = {
                "command": settings.chrome_devtools_mcp_command,
                "args": [
                    settings.chrome_devtools_mcp_script,
                    f"--browserUrl=http://localhost:{self.debug_port}",
                ],
            }
            disallowed.append("Bash")
        # Terminal agent: Bash allowed (not in disallowed list), no browser MCP

        env = build_agent_env()

        options = ClaudeAgentOptions(
            model=settings.model,
            system_prompt=prompt,
            permission_mode="bypassPermissions",
            mcp_servers=mcp_servers,
            disallowed_tools=disallowed,
            max_buffer_size=10 * 1024 * 1024,
            include_partial_messages=True,
            env=env,
            stderr=stderr_handler,
        )

        processed_tool_blocks = 0

        query_msg = (
            f"Begin reconnaissance of {self.target_url}"
            if self.prompt_override
            else f"Execute attack chain: {chain_name}\nTarget: {self.target_url}"
        )

        async with ClaudeSDKClient(options=options) as client:
            await client.query(query_msg)

            async for msg in client.receive_response():
                if isinstance(msg, StreamEvent):
                    await self._handle_stream_event(msg)
                elif isinstance(msg, AssistantMessage):
                    for block in msg.content[processed_tool_blocks:]:
                        if isinstance(block, ToolUseBlock):
                            await ws_manager.broadcast(
                                SiegeEvent(
                                    agent_id=self.agent_id,
                                    event_type="tool_call",
                                    payload={
                                        "tool": block.name,
                                        "input": truncate_tool_input(block.input),
                                    },
                                ).to_dict()
                            )
                    processed_tool_blocks = len(msg.content)
                elif isinstance(msg, ResultMessage):
                    await self._flush_pending()
                    logger.info(
                        f"[{self.agent_id}] Finished: {msg.num_turns} turns, "
                        f"cost=${msg.total_cost_usd or 0:.4f}"
                    )

    async def _handle_stream_event(self, msg: StreamEvent):
        event = msg.event
        event_type = event.get("type", "")
        if event_type == "content_block_delta":
            delta = event.get("delta", {})
            delta_type = delta.get("type", "")
            if delta_type == "text_delta":
                text = delta.get("text", "")
                if text:
                    self._pending_text += text
                    now = time.monotonic()
                    if now - self._last_text_broadcast >= STREAM_THROTTLE_SEC:
                        await self._broadcast_text()
            elif delta_type == "thinking_delta":
                thinking = delta.get("thinking", "")
                if thinking:
                    self._pending_thinking += thinking
                    # Accumulate per block — broadcast on content_block_stop
        elif event_type == "content_block_stop":
            await self._flush_pending()

    async def _broadcast_text(self):
        if not self._pending_text:
            return
        await ws_manager.broadcast(
            SiegeEvent(
                agent_id=self.agent_id,
                event_type="agent_text",
                payload={"text": self._pending_text},
            ).to_dict()
        )
        self._pending_text = ""
        self._last_text_broadcast = time.monotonic()

    async def _broadcast_thinking(self):
        if not self._pending_thinking:
            return
        await ws_manager.broadcast(
            SiegeEvent(
                agent_id=self.agent_id,
                event_type="agent_thinking",
                payload={"text": self._pending_thinking[:2000]},
            ).to_dict()
        )
        self._pending_thinking = ""

    async def _flush_pending(self):
        await self._broadcast_text()
        await self._broadcast_thinking()
