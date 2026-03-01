import json

from fastapi import WebSocket


class SiegeWSManager:
    """Flat WebSocket manager — no auth, just broadcast to all connections."""

    def __init__(self):
        self.connections: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.connections.add(ws)
        await ws.send_text(json.dumps({"type": "connected"}))

    def disconnect(self, ws: WebSocket) -> None:
        self.connections.discard(ws)

    async def broadcast(self, data: dict) -> None:
        if not self.connections:
            return
        text = json.dumps(data)
        dead: list[WebSocket] = []
        for ws in list(self.connections):
            try:
                await ws.send_text(text)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.connections.discard(ws)


ws_manager = SiegeWSManager()
