"""Tracks the single active pilot connection.

Access model (guide's new design): exactly one connection may ever be the
active pilot. Newest pilot connection wins — no takeover/handoff flow, no
grace period. This also makes reconnecting after a dropout painless: no
stale session locks the real pilot out.
"""

from __future__ import annotations

from fastapi import WebSocket


class PilotRegistry:
    def __init__(self) -> None:
        self._active: WebSocket | None = None

    async def claim(self, websocket: WebSocket) -> None:
        """Make `websocket` the active pilot, notifying whichever connection it displaces."""
        previous = self._active
        self._active = websocket
        if previous is not None and previous is not websocket:
            try:
                await previous.send_json({"type": "session", "role": "pilot", "is_active_pilot": False})
            except Exception:
                pass  # previous connection is likely already gone

    def release(self, websocket: WebSocket) -> None:
        if self._active is websocket:
            self._active = None

    def is_active(self, websocket: WebSocket) -> bool:
        return self._active is websocket
