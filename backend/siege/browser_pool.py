import asyncio
import logging
import subprocess

import httpx

logger = logging.getLogger(__name__)

CDP_READY_TIMEOUT = 15  # seconds to wait for each Chrome CDP endpoint
CDP_POLL_INTERVAL = 0.3  # seconds between readiness checks


class BrowserPool:
    """Launches and manages Chromium instances with unique remote debugging ports."""

    def __init__(self):
        self._processes: list[subprocess.Popen] = []
        self._ports: list[int] = []

    async def launch(self, count: int, base_port: int = 9300) -> list[int]:
        chromium_path = await self._get_chromium_path()
        logger.info(f"Launching {count} Chromium instances (ports {base_port}-{base_port + count - 1})")

        ports: list[int] = []
        for i in range(count):
            port = base_port + i
            proc = subprocess.Popen(
                [
                    chromium_path,
                    f"--remote-debugging-port={port}",
                    "--headless=new",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--disable-gpu",
                    "--disable-extensions",
                    "--disable-background-networking",
                    "--disable-sync",
                    "--window-size=1280,800",
                    "about:blank",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            self._processes.append(proc)
            ports.append(port)
            logger.info(f"  Chrome PID {proc.pid} on :{port}")

        self._ports = ports

        # Wait for all CDP endpoints to become ready (in parallel)
        await asyncio.gather(*[self._wait_cdp_ready(port) for port in ports])
        logger.info("All CDP endpoints ready")
        return ports

    async def _get_chromium_path(self) -> str:
        """Get Chromium path without blocking the event loop."""
        loop = asyncio.get_running_loop()

        def _resolve():
            from playwright.sync_api import sync_playwright

            with sync_playwright() as p:
                return p.chromium.executable_path

        path = await loop.run_in_executor(None, _resolve)
        logger.info(f"Chromium binary: {path}")
        return path

    async def _wait_cdp_ready(self, port: int) -> None:
        """Poll the CDP /json/version endpoint until it responds."""
        url = f"http://localhost:{port}/json/version"
        deadline = asyncio.get_event_loop().time() + CDP_READY_TIMEOUT
        async with httpx.AsyncClient() as client:
            while asyncio.get_event_loop().time() < deadline:
                try:
                    resp = await client.get(url, timeout=1.0)
                    if resp.status_code == 200:
                        logger.debug(f"CDP ready on :{port}")
                        return
                except (httpx.ConnectError, httpx.ReadTimeout):
                    pass
                await asyncio.sleep(CDP_POLL_INTERVAL)
        logger.warning(f"CDP on :{port} not ready after {CDP_READY_TIMEOUT}s — continuing anyway")

    async def shutdown(self):
        logger.info(f"Shutting down {len(self._processes)} Chrome instances")
        for proc in self._processes:
            try:
                proc.terminate()
            except Exception:
                pass
        # Wait in executor to avoid blocking
        loop = asyncio.get_running_loop()
        for proc in self._processes:
            try:
                await loop.run_in_executor(None, proc.wait, 5)
            except subprocess.TimeoutExpired:
                proc.kill()
        self._processes.clear()
        self._ports.clear()

    @property
    def ports(self) -> list[int]:
        return list(self._ports)
