import asyncio
import base64
import logging
from datetime import datetime, timezone

from playwright.async_api import async_playwright

from .config import settings
from .ws_manager import ws_manager

logger = logging.getLogger(__name__)


class ScreenshotService:
    """Polls screenshots from Chrome instances via CDP and broadcasts over WebSocket."""

    def __init__(self):
        self._tasks: list[asyncio.Task] = []
        self._running = False
        self._playwright = None
        self._browsers = []

    async def start(self, ports: list[int], agent_ids: list[str]):
        self._running = True
        self._playwright = await async_playwright().start()

        for port, agent_id in zip(ports, agent_ids):
            try:
                browser = await self._playwright.chromium.connect_over_cdp(
                    f"http://localhost:{port}"
                )
                self._browsers.append(browser)
                task = asyncio.create_task(
                    self._poll_loop(browser, agent_id, port)
                )
                self._tasks.append(task)
                logger.info(f"Screenshot polling started for {agent_id} on :{port}")
            except Exception as e:
                logger.warning(f"Failed to connect to Chrome on :{port}: {e}")

    async def _poll_loop(self, browser, agent_id: str, port: int):
        while self._running:
            try:
                contexts = browser.contexts
                if contexts and contexts[0].pages:
                    page = contexts[0].pages[0]
                    screenshot = await page.screenshot(
                        type="jpeg", quality=settings.screenshot_quality
                    )
                    b64 = base64.b64encode(screenshot).decode("ascii")
                    await ws_manager.broadcast(
                        {
                            "agent_id": agent_id,
                            "event_type": "screenshot",
                            "timestamp": datetime.now(timezone.utc).isoformat(),
                            "payload": {"image": b64},
                        }
                    )
            except Exception:
                pass  # Browser may be navigating or not ready
            await asyncio.sleep(settings.screenshot_interval)

    async def stop(self):
        self._running = False
        for task in self._tasks:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        self._tasks.clear()

        for browser in self._browsers:
            try:
                await browser.close()
            except Exception:
                pass
        self._browsers.clear()

        if self._playwright:
            await self._playwright.stop()
            self._playwright = None
        logger.info("Screenshot service stopped")
