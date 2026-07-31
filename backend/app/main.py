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

from app import mavlink_telemetry, mock_generators, webrtc_video
from app.db import init_db
from app.routers import auth, rest, webrtc, ws
from app.state import control_output, manager

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Which telemetry source to run (guide §6, Phase 3 swaps mock pieces for real
# ones one at a time). "mock" = fabricated data (default; needs no drone);
# "mavlink" = real MAVLink from the drone/ArduPilot SITL (see mavlink_telemetry).
# Detection + alert stay mock until their own Phase 3 steps land.
TELEMETRY_SOURCE = os.environ.get("TELEMETRY_SOURCE", "mock").strip().lower()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    init_db()
    rest.seed_reference_data()  # idempotently enrol the mock watchlist on a fresh DB
    control_output.start()  # opens the control uplink only if CONTROL_SINK=mavlink
    if TELEMETRY_SOURCE == "mavlink":
        logger.info("telemetry source: mavlink (real)")
        telemetry_task = asyncio.create_task(mavlink_telemetry.telemetry_loop(manager))
    else:
        if TELEMETRY_SOURCE != "mock":
            logger.warning("unknown TELEMETRY_SOURCE=%r; falling back to mock", TELEMETRY_SOURCE)
        logger.info("telemetry source: mock")
        telemetry_task = asyncio.create_task(mock_generators.telemetry_loop(manager))
    tasks = [
        telemetry_task,
        asyncio.create_task(mock_generators.detection_loop(manager)),
        asyncio.create_task(mock_generators.alert_loop(manager)),
    ]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await webrtc_video.close_all()  # tear down any open WebRTC peer connections
        control_output.close()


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
app.include_router(webrtc.router)
