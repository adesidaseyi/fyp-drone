"""Non-realtime REST endpoints: enrolment, identity management, historical
events, and health (guide §3.2).

Identities and events are persisted in SQLite (app/db.py) so they survive a
restart. Enrolment still just records the sample count for now; Phase 3's
recognition step computes and stores a real FaceNet embedding per identity
behind this same endpoint.
"""

from __future__ import annotations

import time
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile

from app import db
from app.auth import get_current_user, require_pilot_or_admin
from app.mock_generators import KNOWN_IDENTITIES
from app.recognition import get_embedder, mean_embedding
from app.schemas import EventRecord, HealthStatus, IdentityRecord
from app.state import manager

router = APIRouter(prefix="/api")

_start_time = time.monotonic()

MIN_ENROL_IMAGES = 5


def seed_reference_data() -> None:
    """Idempotently enrol the mock watchlist identities on a fresh DB, so the
    enrolment panel and alert feed line up with the names the mock generators
    "recognize". A no-op once anything is enrolled (including real enrolments)."""
    if db.count_identities() > 0:
        return
    now = time.time()
    for name in KNOWN_IDENTITIES:
        db.create_identity(str(uuid.uuid4()), name, MIN_ENROL_IMAGES, now)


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
    if len(images) < MIN_ENROL_IMAGES:
        raise HTTPException(422, f"At least {MIN_ENROL_IMAGES} images are required to enrol an identity.")
    record_id = id or str(uuid.uuid4())
    # Compute one embedding per image and store their mean as the identity's
    # representative vector (guide §3.2). The embedder is the FaceNet swap seam
    # (see recognition.py); the mean + storage here are the real pipeline.
    embedder = get_embedder()
    per_image = [embedder.embed(await image.read()) for image in images]
    embedding = mean_embedding(per_image)
    return db.create_identity(record_id, name, len(images), time.time(), embedding=embedding)


@router.get("/identities", response_model=list[IdentityRecord], dependencies=[Depends(get_current_user)])
async def list_identities() -> list[IdentityRecord]:
    return db.list_identities()


@router.delete(
    "/identities/{identity_id}",
    status_code=204,
    dependencies=[Depends(require_pilot_or_admin)],
)
async def delete_identity(identity_id: str) -> None:
    if not db.delete_identity(identity_id):
        raise HTTPException(404, "Identity not found.")


@router.get("/events", response_model=list[EventRecord], dependencies=[Depends(get_current_user)])
async def list_events(
    from_: float | None = Query(None, alias="from"),
    to: float | None = Query(None),
    identity: str | None = Query(None),
) -> list[EventRecord]:
    return db.query_events(from_ts=from_, to_ts=to, identity=identity)


@router.get("/health", response_model=HealthStatus)
async def health() -> HealthStatus:
    return HealthStatus(
        status="ok",
        mode="mock",
        websocket_clients=manager.client_count,
        uptime_s=round(time.monotonic() - _start_time, 1),
    )
