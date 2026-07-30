"""Tracks connected, *authenticated* WebSocket clients and broadcasts
messages to all of them. Supports multiple simultaneous clients (e.g. a
Command View and one or more Observer Views) watching the same
telemetry/detection/alert stream.

Connections are only registered here after the auth handshake succeeds (see
routers/ws.py) — `websocket.accept()` happens before that handshake, so it's
the caller's responsibility now, not this class's.
"""

from __future__ import annotations

import logging

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class ConnectionManager:
    def __init__(self) -> None:
        self._active: dict[WebSocket, str] = {}

    def connect(self, websocket: WebSocket, role: str) -> None:
        self._active[websocket] = role

    def disconnect(self, websocket: WebSocket) -> None:
        self._active.pop(websocket, None)

    @property
    def client_count(self) -> int:
        return len(self._active)

    async def broadcast(self, message: dict) -> None:
        dead: list[WebSocket] = []
        for connection in self._active:
            try:
                await connection.send_json(message)
            except Exception:
                dead.append(connection)
        for connection in dead:
            self.disconnect(connection)
