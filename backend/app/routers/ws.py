"""The single realtime WebSocket endpoint.

Client -> server: an `auth` message must be the very first thing sent after
the socket opens (never a token in the URL); after that, `control` messages
from the pilot's gamepad — honored only from the single active pilot
connection (guide's "newest pilot wins" access model), ignored otherwise.

Server -> client: a `session` message right after auth succeeds (and again
if a pilot connection gets superseded by a newer one), then the usual
telemetry / detection / alert broadcast traffic (mock generators in Phase 1,
real pipelines from Phase 3 onward).
"""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from app.auth import decode_token
from app.schemas import AuthMessage, ControlMessage, SessionMessage
from app.state import control_output, manager, pilot_registry

logger = logging.getLogger(__name__)

router = APIRouter()

AUTH_TIMEOUT_S = 5
UNAUTHORIZED_CLOSE_CODE = 4401


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    await websocket.accept()

    role = await _authenticate(websocket)
    if role is None:
        return  # already closed by _authenticate

    manager.connect(websocket, role)
    is_active_pilot = False
    if role == "pilot":
        await pilot_registry.claim(websocket)
        is_active_pilot = True

    await websocket.send_json(SessionMessage(role=role, is_active_pilot=is_active_pilot).model_dump())

    try:
        while True:
            raw = await websocket.receive_json()
            try:
                control = ControlMessage.model_validate(raw)
            except ValidationError:
                logger.warning("Ignoring malformed client message: %r", raw)
                continue

            if role == "pilot" and pilot_registry.is_active(websocket):
                logger.debug(
                    "control seq=%s axes=%s buttons=%s", control.seq, control.axes, control.buttons
                )
                # Forward to the flight controller as MANUAL_CONTROL. No-op
                # unless the control sink is enabled (disabled by default).
                control_output.send(control.axes, control.buttons)
            else:
                logger.debug("ignoring control from non-active connection (role=%s)", role)
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(websocket)
        pilot_registry.release(websocket)


async def _authenticate(websocket: WebSocket) -> str | None:
    """Validates the first client message as `{"type": "auth", "token": ...}`.

    Returns the authenticated role, or None (having already closed the
    socket with `UNAUTHORIZED_CLOSE_CODE`) if anything about the handshake
    is wrong — missing/malformed message, bad/expired token, or a timeout.
    """
    payload = None
    try:
        raw = await asyncio.wait_for(websocket.receive_json(), timeout=AUTH_TIMEOUT_S)
        auth = AuthMessage.model_validate(raw)
        payload = decode_token(auth.token)
    except Exception:
        payload = None

    if payload is None:
        try:
            await websocket.close(code=UNAUTHORIZED_CLOSE_CODE)
        except Exception:
            pass
        return None

    return payload.role
