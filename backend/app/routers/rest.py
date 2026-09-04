"""Non-realtime REST endpoints: enrolment, identity management, historical
events, and health (guide §3.2). Phase 1 backs these with in-memory fake
data; Phase 3 swaps this for a real FaceNet embedding store + SQLite.
"""

from __future__ import annotations

import os
import time
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile

from app.auth import get_current_user, require_pilot_or_admin
from app.mock_generators import BASE_LAT, BASE_LON, KNOWN_IDENTITIES
from app.schemas import EventRecord, GpsPoint, HealthStatus, IdentityRecord
from app.state import manager

router = APIRouter(prefix="/api")

_start_time = time.monotonic()
_identities: dict[str, IdentityRecord] = {}
_events: list[EventRecord] = []


def _seed_mock_data() -> None:
    now = time.time()
    for name in KNOWN_IDENTITIES:
        record = IdentityRecord(
            id=str(uuid.uuid4()), name=name, sample_count=5, enrolled_at=now
        )
        _identities[record.id] = record
        _events.append(
            EventRecord(
                id=f"evt_{uuid.uuid4().hex[:8]}",
                ts=now - 3600,
                identity=name,
                confidence=0.9,
                gps=GpsPoint(lat=BASE_LAT, lon=BASE_LON),
            )
        )


_seed_mock_data()


@router.post(
    "/enrol",
    response_model=IdentityRecord,
    status_code=201,
    dependencies=[Depends(require_pilot_or_admin)],
)
async def enrol_identity(
    name: str = Form(...),
    id: str | None = Form(None),
    images: list[UploadFile] = File(...),
) -> IdentityRecord:
    if len(images) < 5:
        raise HTTPException(422, "At least 5 images are required to enrol an identity.")
    record_id = id or str(uuid.uuid4())
    record = IdentityRecord(
        id=record_id, name=name, sample_count=len(images), enrolled_at=time.time()
    )
    _identities[record_id] = record
    return record


@router.get("/identities", response_model=list[IdentityRecord], dependencies=[Depends(get_current_user)])
async def list_identities() -> list[IdentityRecord]:
    return list(_identities.values())


@router.delete(
    "/identities/{identity_id}",
    status_code=204,
    dependencies=[Depends(require_pilot_or_admin)],
)
async def delete_identity(identity_id: str) -> None:
    if identity_id not in _identities:
        raise HTTPException(404, "Identity not found.")
    del _identities[identity_id]


@router.get("/events", response_model=list[EventRecord], dependencies=[Depends(get_current_user)])
async def list_events(
    from_: float | None = Query(None, alias="from"),
    to: float | None = Query(None),
    identity: str | None = Query(None),
) -> list[EventRecord]:
    results = _events
    if identity:
        results = [e for e in results if e.identity == identity]
    if from_ is not None:
        results = [e for e in results if e.ts >= from_]
    if to is not None:
        results = [e for e in results if e.ts <= to]
    return results


@router.get("/health", response_model=HealthStatus)
async def health() -> HealthStatus:
    return HealthStatus(
        status="ok",
        # Reflects the actual telemetry source in use, not a hardcoded
        # label — was hardcoded "mock" before TELEMETRY_SOURCE existed,
        # which would silently lie once real MAVLink was wired in. Detection
        # and alerts are still always mock regardless (Phase 3 pieces 3/4).
        mode=(os.environ.get("TELEMETRY_SOURCE") or "mock").lower(),
        websocket_clients=manager.client_count,
        uptime_s=round(time.monotonic() - _start_time, 1),
    )
