"""FastAPI application entrypoint.

Wires up the WebSocket + REST routers and starts the Phase 1 mock data
generators for the lifetime of the process (see app/mock_generators.py).
Phase 3 of GCS_Dashboard_Clarity_Guide.md replaces these generators with
real MAVLink telemetry, real recognition output, etc., one piece at a time,
behind this same app.
"""

from __future__ import annotations

from dotenv import load_dotenv

load_dotenv()  # must run before `app.auth` (imported below) reads JWT_SECRET at import time

import asyncio
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import mavlink_telemetry, mock_generators
from app.db import init_db
from app.routers import auth, rest, ws
from app.state import manager

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    init_db()

    # Phase 3 piece 1 swaps telemetry from fabricated to real MAVLink.
    # TODO: flip the default to "mavlink" once it's been verified against the
    # real drone (needs wg0 up) or SITL. Until then the mock keeps the
    # frontend dev loop working, and this switch avoids a code change to test.
    # `or`, not `.get(key, default)` — an empty-but-present .env line must
    # fall back too, not just a fully absent variable (see db.py's _db_path).
    source = (os.environ.get("TELEMETRY_SOURCE") or "mock").lower()
    if source == "mavlink":
        telemetry_task = mavlink_telemetry.telemetry_loop(manager)
        logger.info("telemetry source: real MAVLink")
    else:
        telemetry_task = mock_generators.telemetry_loop(manager)
        logger.info("telemetry source: mock (set TELEMETRY_SOURCE=mavlink for the real drone)")

    tasks = [
        asyncio.create_task(telemetry_task),
        # Detection and alerts stay mocked — those are Phase 3 piece 3.
        asyncio.create_task(mock_generators.detection_loop(manager)),
        asyncio.create_task(mock_generators.alert_loop(manager)),
    ]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


app = FastAPI(title="GCS Backend (mock)", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(ws.router)
app.include_router(rest.router)
app.include_router(auth.router)
