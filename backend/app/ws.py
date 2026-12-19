"""WebSocket broadcast: every connected screen gets every update.

Screens filter messages themselves (a hospital only shows its own requests).
For a demo with a handful of screens this is simpler than per-topic channels.
"""
from fastapi import WebSocket


class ConnectionManager:
    def __init__(self):
        self.active: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.active.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self.active.discard(ws)

    async def broadcast(self, messages: list[dict]) -> None:
        for ws in list(self.active):
            try:
                for message in messages:
                    await ws.send_json(message)
            except Exception:  # closed tab, dropped connection, ...
                self.disconnect(ws)
