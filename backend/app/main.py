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
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import mock_generators
from app.db import init_db
from app.routers import auth, rest, ws
from app.state import manager

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    init_db()
    tasks = [
        asyncio.create_task(mock_generators.telemetry_loop(manager)),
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
