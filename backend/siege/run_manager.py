"""Run manager — coordinates the full attack lifecycle.

Three-phase model:
  1. Fingerprinting — terminal agent probes target, generates tailored attack chains
  2. Starting — launch browsers, start screenshots
  3. Attacking — 10 agents execute generated chains in parallel
Coordination happens through shared Supermemory.
"""

import asyncio
import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from . import memory
from .attack_agent import AttackAgent
from .attack_chains import BROWSER_CHAINS, TERMINAL_CHAINS
from .browser_pool import BrowserPool
from .config import settings
from .events import SiegeEvent
from .memory_tools import create_fingerprint_tools
from .prompts import FINGERPRINT_PROMPT
from .screenshot_service import ScreenshotService
from .ws_manager import ws_manager

logger = logging.getLogger(__name__)

FINGERPRINT_TIMEOUT = 120  # seconds — max wait for fingerprint agent


@dataclass
class RunState:
    run_id: str
    target_url: str
    status: str = "starting"
    phase: str = "starting"
    findings: list[dict] = field(default_factory=list)
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class RunManager:
    def __init__(self):
        self._runs: dict[str, RunState] = {}
        self._active_tasks: dict[str, asyncio.Task] = {}
        self._browser_pool = BrowserPool()
        self._screenshot_service = ScreenshotService()

    @property
    def is_running(self) -> bool:
        return any(not t.done() for t in self._active_tasks.values())

    async def start_run(self, target_url: str) -> str:
        if self.is_running:
            raise RuntimeError("A run is already in progress")

        run_id = uuid.uuid4().hex[:8]
        state = RunState(run_id=run_id, target_url=target_url)
        self._runs[run_id] = state

        task = asyncio.create_task(self._execute(state))
        self._active_tasks[run_id] = task
        return run_id

    async def _execute(self, state: RunState):
        browser_count = settings.browser_count

        try:
            # ============================================
            # PHASE 1: FINGERPRINTING
            # ============================================
            await self._set_phase(state, "fingerprinting")

            browser_chains, terminal_chains = await self._run_fingerprinting(
                state
            )

            # ============================================
            # PHASE 2: LAUNCH BROWSERS + SCREENSHOTS
            # ============================================
            await self._set_phase(state, "starting")

            browser_chains = browser_chains[:browser_count]
            browser_ids = [f"browser-{i + 1}" for i in range(len(browser_chains))]
            terminal_ids = [f"terminal-{i + 1}" for i in range(len(terminal_chains))]

            ports = await self._browser_pool.launch(
                len(browser_chains), settings.base_debug_port
            )

            # Broadcast agent labels
            for agent_id, chain in zip(browser_ids, browser_chains):
                await self._set_agent_status(
                    agent_id, "idle", label=chain["name"]
                )
            for agent_id, chain in zip(terminal_ids, terminal_chains):
                await self._set_agent_status(
                    agent_id, "idle", label=chain["name"]
                )

            await self._screenshot_service.start(ports, browser_ids)

            # ============================================
            # PHASE 3: ATTACK (all agents simultaneously)
            # ============================================
            await self._set_phase(state, "attacking")

            agents: list[AttackAgent] = []

            # Browser agents
            for i, chain in enumerate(browser_chains):
                agent_id = browser_ids[i]
                agent = AttackAgent(
                    agent_id=agent_id,
                    run_id=state.run_id,
                    chain=chain,
                    target_url=state.target_url,
                    debug_port=ports[i],
                )
                agents.append(agent)
                await self._set_agent_status(agent_id, "running")

            # Terminal agents
            for i, chain in enumerate(terminal_chains):
                agent_id = terminal_ids[i]
                agent = AttackAgent(
                    agent_id=agent_id,
                    run_id=state.run_id,
                    chain=chain,
                    target_url=state.target_url,
                    debug_port=None,
                )
                agents.append(agent)
                await self._set_agent_status(agent_id, "running")

            logger.info(
                f"Launched {len(browser_ids)} browser + {len(terminal_ids)} terminal agents"
            )

            results = await asyncio.gather(
                *[a.run() for a in agents],
                return_exceptions=True,
            )

            all_ids = browser_ids + terminal_ids
            for i, result in enumerate(results):
                agent_id = all_ids[i]
                if isinstance(result, Exception):
                    logger.error(f"[{agent_id}] Failed: {result}")
                    await self._set_agent_status(agent_id, "error")
                else:
                    await self._set_agent_status(agent_id, "complete")

            # ============================================
            # PHASE 4: COMPLETE
            # ============================================
            await self._set_phase(state, "complete")
            state.status = "complete"
            logger.info(f"Run {state.run_id} complete")

        except asyncio.CancelledError:
            await self._set_phase(state, "cancelled")
            state.status = "cancelled"
            logger.info(f"Run {state.run_id} cancelled")
        except Exception as e:
            logger.error(f"Run {state.run_id} failed: {e}", exc_info=True)
            await self._set_phase(state, "error")
            state.status = "error"
        finally:
            await self._screenshot_service.stop()
            await self._browser_pool.shutdown()
            await memory.cleanup(state.run_id)
            self._active_tasks.pop(state.run_id, None)

    async def _run_fingerprinting(
        self, state: RunState
    ) -> tuple[list[dict], list[dict]]:
        """Run fingerprint agent and return (browser_chains, terminal_chains)."""
        fingerprint_id = "fingerprint-1"
        await self._set_agent_status(fingerprint_id, "idle", label="Reconnaissance")

        plan_future: asyncio.Future = asyncio.get_running_loop().create_future()

        fingerprint_prompt = FINGERPRINT_PROMPT.format(
            target_url=state.target_url
        )
        fingerprint_mcp = {
            "siege": create_fingerprint_tools(
                fingerprint_id, state.run_id, plan_future
            )
        }

        fingerprint_agent = AttackAgent(
            agent_id=fingerprint_id,
            run_id=state.run_id,
            chain={"name": "Reconnaissance", "category": "recon"},
            target_url=state.target_url,
            debug_port=None,  # terminal agent
            mcp_override=fingerprint_mcp,
            prompt_override=fingerprint_prompt,
        )

        await self._set_agent_status(fingerprint_id, "running")
        agent_task = asyncio.create_task(fingerprint_agent.run())

        # Wrap plan_future as a task so asyncio.wait can track it
        plan_task = asyncio.ensure_future(plan_future)

        try:
            # Wait for EITHER the plan to be submitted OR the agent to finish
            # This avoids waiting 120s if the agent errors out quickly
            done, _ = await asyncio.wait(
                {plan_task, agent_task},
                timeout=FINGERPRINT_TIMEOUT,
                return_when=asyncio.FIRST_COMPLETED,
            )

            if plan_future.done() and not plan_future.cancelled():
                generated_plan = plan_future.result()

                # Let agent finish gracefully (final memory writes, etc.)
                if not agent_task.done():
                    try:
                        await asyncio.wait_for(agent_task, timeout=10)
                    except asyncio.TimeoutError:
                        agent_task.cancel()

                browser_chains = generated_plan["browser_chains"]
                terminal_chains = generated_plan["terminal_chains"]

                # Pad if insufficient chains
                while len(browser_chains) < settings.browser_count:
                    idx = len(browser_chains)
                    if idx < len(BROWSER_CHAINS):
                        browser_chains.append(BROWSER_CHAINS[idx])
                    else:
                        break
                while len(terminal_chains) < 6:
                    idx = len(terminal_chains)
                    if idx < len(TERMINAL_CHAINS):
                        terminal_chains.append(TERMINAL_CHAINS[idx])
                    else:
                        break

                logger.info(
                    f"Fingerprinting complete: {len(browser_chains)} browser + "
                    f"{len(terminal_chains)} terminal chains generated"
                )
            else:
                # Agent finished without submitting plan, or timeout
                reason = "timeout" if not done else "agent finished without plan"
                logger.warning(
                    f"Fingerprinting failed ({reason}), falling back to hardcoded chains"
                )
                browser_chains = BROWSER_CHAINS[: settings.browser_count]
                terminal_chains = list(TERMINAL_CHAINS)
                if not agent_task.done():
                    agent_task.cancel()

        except Exception as e:
            logger.warning(
                f"Fingerprinting failed ({e}), falling back to hardcoded chains"
            )
            browser_chains = BROWSER_CHAINS[: settings.browser_count]
            terminal_chains = list(TERMINAL_CHAINS)
            if not agent_task.done():
                agent_task.cancel()

        await self._set_agent_status(fingerprint_id, "complete")
        return browser_chains, terminal_chains

    async def _set_phase(self, state: RunState, phase: str):
        state.phase = phase
        state.status = phase
        logger.info(f"Run {state.run_id}: phase -> {phase}")
        await ws_manager.broadcast(
            SiegeEvent(
                agent_id="system",
                event_type="run_status",
                payload={"phase": phase, "run_id": state.run_id},
            ).to_dict()
        )

    async def _set_agent_status(
        self, agent_id: str, status: str, label: str | None = None
    ):
        payload: dict = {"status": status}
        if label:
            payload["label"] = label
        await ws_manager.broadcast(
            SiegeEvent(
                agent_id=agent_id,
                event_type="agent_status",
                payload=payload,
            ).to_dict()
        )

    def get_run(self, run_id: str) -> RunState | None:
        return self._runs.get(run_id)

    async def cancel_run(self, run_id: str) -> bool:
        task = self._active_tasks.get(run_id)
        if task and not task.done():
            task.cancel()
            return True
        return False


run_manager = RunManager()
