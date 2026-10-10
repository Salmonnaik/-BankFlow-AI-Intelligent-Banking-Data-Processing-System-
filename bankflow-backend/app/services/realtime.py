"""WebSocket hub. Message shape (matches the frontend's RealtimeMessage): {type, payload, timestamp}."""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone

from fastapi import WebSocket

log = logging.getLogger("bankflow.realtime")


class ConnectionHub:
    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()

    @property
    def count(self) -> int:
        return len(self._connections)

    async def register(self, ws: WebSocket) -> None:
        self._connections.add(ws)

    def unregister(self, ws: WebSocket) -> None:
        self._connections.discard(ws)

    async def broadcast(self, event_type: str, payload: dict) -> None:
        if not self._connections:
            return
        message = json.dumps({
            "type": event_type,
            "payload": payload,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

        async def _send(ws: WebSocket) -> None:
            try:
                await asyncio.wait_for(ws.send_text(message), timeout=5)
            except Exception:  # slow or dead client: drop it, never block processing
                self._connections.discard(ws)

        await asyncio.gather(*(_send(ws) for ws in list(self._connections)))


hub = ConnectionHub()
