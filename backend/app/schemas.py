"""Pydantic models mirroring the wire contract in GCS_Dashboard_Clarity_Guide.md, Section 3.2.

These are the source of truth for message shapes sent over the WebSocket and
REST API. `frontend/src/types/contracts.ts` mirrors these and must be kept in
sync if a field changes here.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

# --- Telemetry ---------------------------------------------------------------


class Attitude(BaseModel):
    roll: float
    pitch: float
    yaw: float


class Position(BaseModel):
    lat: float
    lon: float
    alt_m: float
    rel_alt_m: float


class Battery(BaseModel):
    voltage: float
    current_a: float
    remaining_pct: float


class GpsFix(BaseModel):
    fix_type: int
    satellites: int
    hdop: float


class Vfr(BaseModel):
    groundspeed_ms: float
    heading: float


class TelemetryMessage(BaseModel):
    type: Literal["telemetry"] = "telemetry"
    ts: float
    attitude: Attitude
    # None when the aircraft has no GPS fix — indoors it sends no
    # GLOBAL_POSITION_INT at all. Fabricating a position would put the map
    # marker at 0,0 (a real spot in the Atlantic), so absence is reported
    # honestly instead. `gps.fix_type == 0` says the same thing in MAVLink's
    # own vocabulary.
    position: Position | None = None
    battery: Battery
    gps: GpsFix
    vfr: Vfr
    mode: str
    armed: bool
    ekf_ok: bool


# --- Detection ----------------------------------------------------------------


class Box(BaseModel):
    x: float
    y: float
    w: float
    h: float


class GpsPoint(BaseModel):
    lat: float
    lon: float


class Detection(BaseModel):
    box: Box
    identity: str
    confidence: float
    gps: GpsPoint


class DetectionMessage(BaseModel):
    type: Literal["detection"] = "detection"
    frame_ts: float
    detections: list[Detection]


# --- Alert ----------------------------------------------------------------


class AlertMessage(BaseModel):
    type: Literal["alert"] = "alert"
    id: str
    ts: float
    identity: str
    confidence: float
    gps: GpsPoint
    thumbnail: str | None = None


# --- Control (client -> server) --------------------------------------------


class ControlMessage(BaseModel):
    type: Literal["control"] = "control"
    seq: int
    axes: dict[str, float]
    buttons: int


# --- Auth (new — additions to the contract, not changes to the above) -------


class AuthMessage(BaseModel):
    """Client -> server, must be the first message sent after the socket opens."""

    type: Literal["auth"] = "auth"
    token: str


class SessionMessage(BaseModel):
    """Server -> client, sent once auth succeeds and again if a pilot connection
    is superseded by a newer one (guide's "newest pilot wins" access model)."""

    type: Literal["session"] = "session"
    role: str
    is_active_pilot: bool


# --- REST resources ----------------------------------------------------------


class IdentityRecord(BaseModel):
    id: str
    name: str
    sample_count: int
    enrolled_at: float


class EventRecord(BaseModel):
    id: str
    ts: float
    identity: str
    confidence: float
    gps: GpsPoint


class HealthStatus(BaseModel):
    status: str
    mode: str
    websocket_clients: int
    uptime_s: float


# --- Operator accounts (new) -------------------------------------------------


class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    token: str
    username: str
    role: str


class MeResponse(BaseModel):
    username: str
    role: str
