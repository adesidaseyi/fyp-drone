"""Real telemetry source: MAVLink in -> the guide's `telemetry` contract out.

This is Phase 3, step 1 of GCS_Dashboard_Clarity_Guide.md — the first mock
piece swapped for a real one. It reads MAVLink v2 from the drone (or ArduPilot
SITL) over UDP and republishes it as the *exact same* `TelemetryMessage` the
mock generator emits, so nothing downstream (WebSocket, frontend, panels) has
to change. Select it with `TELEMETRY_SOURCE=mavlink` (see main.py); the mock
stays the default.

South-boundary contract (guide §3.1): MAVLink v2, forwarded to the backend on
**UDP 14550** through WireGuard. `MAVLINK_ENDPOINT` overrides the address.

Assumes **ArduPilot** (guide's baked-in assumption; ArduCopter flight-mode
numbers below). If the fleet turns out to be PX4, the HEARTBEAT `custom_mode`
decoding is what changes.
"""

from __future__ import annotations

import asyncio
import logging
import math
import os
import threading
import time

from pymavlink import mavutil

from app.connection_manager import ConnectionManager
from app.schemas import (
    Attitude,
    Battery,
    GpsFix,
    Position,
    TelemetryMessage,
    Vfr,
)

logger = logging.getLogger(__name__)

# Listen for MAVLink on the port the south-boundary contract specifies. `udpin`
# binds and waits for the drone/SITL to send to us (the usual GCS direction).
DEFAULT_ENDPOINT = "udpin:0.0.0.0:14550"

# Republish cadence — matches the mock's 5 Hz so the frontend sees no change in
# rhythm when the source is swapped. ArduPilot streams the underlying messages
# at varying rates; we hold the latest of each and stitch on this clock.
BROADCAST_HZ = 5.0

# Bit 7 of HEARTBEAT.base_mode (MAV_MODE_FLAG_SAFETY_ARMED).
_MAV_MODE_FLAG_SAFETY_ARMED = 0b1000_0000

# ArduCopter flight-mode numbers (HEARTBEAT.custom_mode) -> names. The common
# ones the dashboard is likely to show; anything else falls back to the raw
# number so an unmapped mode is still visible rather than hidden.
_COPTER_MODES: dict[int, str] = {
    0: "STABILIZE",
    1: "ACRO",
    2: "ALT_HOLD",
    3: "AUTO",
    4: "GUIDED",
    5: "LOITER",
    6: "RTL",
    7: "CIRCLE",
    9: "LAND",
    11: "DRIFT",
    13: "SPORT",
    16: "POSHOLD",
    17: "BRAKE",
    20: "GUIDED_NOGPS",
    21: "SMART_RTL",
}

# EKF_STATUS_REPORT.flags bits we treat as "the estimator is usable".
_EKF_ATTITUDE = 1
_EKF_VELOCITY_HORIZ = 2
_EKF_POS_HORIZ_REL = 8
_EKF_HEALTHY_MASK = _EKF_ATTITUDE | _EKF_VELOCITY_HORIZ | _EKF_POS_HORIZ_REL


class TelemetrySnapshot:
    """Holds the most-recent value of each MAVLink field and renders a
    `TelemetryMessage` from them.

    A vehicle streams ATTITUDE, GLOBAL_POSITION_INT, SYS_STATUS, etc. as
    separate messages at different rates, so we keep the latest of each and
    combine them on a fixed clock. Fields are plain attribute rebinds, which
    are atomic under the GIL — the reader thread writes them and the broadcast
    task reads them without a lock; the worst case is one field being a tick
    stale, which is fine for telemetry.
    """

    def __init__(self) -> None:
        self._attitude: Attitude | None = None
        self._position: Position | None = None
        self._battery: Battery | None = None
        self._gps: GpsFix | None = None
        self._vfr: Vfr | None = None
        self._mode: str = "UNKNOWN"
        self._armed: bool = False
        self._ekf_ok: bool = True  # optimistic until EKF_STATUS_REPORT says otherwise

    def update(self, msg) -> None:
        """Fold one decoded MAVLink message into the snapshot."""
        mtype = msg.get_type()
        if mtype == "ATTITUDE":
            self._attitude = Attitude(
                roll=round(math.degrees(msg.roll), 2),
                pitch=round(math.degrees(msg.pitch), 2),
                yaw=round(math.degrees(msg.yaw) % 360, 1),
            )
        elif mtype == "GLOBAL_POSITION_INT":
            self._position = Position(
                lat=round(msg.lat / 1e7, 6),
                lon=round(msg.lon / 1e7, 6),
                alt_m=round(msg.alt / 1000, 1),  # mm (MSL) -> m
                rel_alt_m=round(msg.relative_alt / 1000, 1),  # mm (above home) -> m
            )
        elif mtype == "SYS_STATUS":
            self._battery = Battery(
                voltage=round(msg.voltage_battery / 1000, 2),  # mV -> V
                current_a=round(msg.current_battery / 100, 2),  # cA -> A
                # -1 means "unknown" in MAVLink; surface 0 rather than a negative %.
                remaining_pct=float(max(msg.battery_remaining, 0)),
            )
        elif mtype == "GPS_RAW_INT":
            self._gps = GpsFix(
                fix_type=int(msg.fix_type),
                satellites=int(msg.satellites_visible),
                # eph is HDOP*100; 65535 is the "unknown" sentinel.
                hdop=round(msg.eph / 100, 2) if msg.eph != 65535 else 0.0,
            )
        elif mtype == "VFR_HUD":
            self._vfr = Vfr(
                groundspeed_ms=round(msg.groundspeed, 1),
                heading=float(msg.heading),
            )
        elif mtype == "HEARTBEAT":
            self._armed = bool(msg.base_mode & _MAV_MODE_FLAG_SAFETY_ARMED)
            self._mode = _COPTER_MODES.get(int(msg.custom_mode), f"MODE_{int(msg.custom_mode)}")
        elif mtype == "EKF_STATUS_REPORT":
            self._ekf_ok = (msg.flags & _EKF_HEALTHY_MASK) == _EKF_HEALTHY_MASK

    def build_message(self) -> TelemetryMessage | None:
        """Render the current snapshot, or None until every field has arrived.

        Gating on all five sub-structs avoids broadcasting a half-populated
        frame in the first moments after connect (e.g. attitude before the
        first GPS fix).
        """
        if (
            self._attitude is None
            or self._position is None
            or self._battery is None
            or self._gps is None
            or self._vfr is None
        ):
            return None
        return TelemetryMessage(
            ts=time.time(),
            attitude=self._attitude,
            position=self._position,
            battery=self._battery,
            gps=self._gps,
            vfr=self._vfr,
            mode=self._mode,
            armed=self._armed,
            ekf_ok=self._ekf_ok,
        )


async def telemetry_loop(manager: ConnectionManager, endpoint: str | None = None) -> None:
    """Broadcast real MAVLink telemetry until cancelled.

    Runs the blocking pymavlink reader on a worker thread (so it never stalls
    the event loop) and broadcasts the stitched snapshot on the async side at
    `BROADCAST_HZ`. The reader reconnects on its own across transient link
    errors — a cellular dropout shouldn't kill the source.
    """
    endpoint = endpoint or os.environ.get("MAVLINK_ENDPOINT", DEFAULT_ENDPOINT)
    snapshot = TelemetrySnapshot()
    stop = threading.Event()

    def _reader() -> None:
        conn = None
        while not stop.is_set():
            try:
                if conn is None:
                    logger.info("connecting to MAVLink endpoint %s", endpoint)
                    conn = mavutil.mavlink_connection(endpoint, dialect="ardupilotmega")
                msg = conn.recv_match(blocking=True, timeout=1.0)
                if msg is not None and msg.get_type() != "BAD_DATA":
                    snapshot.update(msg)
            except Exception:
                logger.exception("MAVLink reader error; will reconnect")
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass
                conn = None
                stop.wait(1.0)  # brief backoff before reconnecting
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    reader = threading.Thread(target=_reader, name="mavlink-reader", daemon=True)
    reader.start()
    logger.info("MAVLink telemetry source active (endpoint=%s, %g Hz)", endpoint, BROADCAST_HZ)

    interval = 1.0 / BROADCAST_HZ
    try:
        while True:
            message = snapshot.build_message()
            if message is not None:
                await manager.broadcast(message.model_dump())
            await asyncio.sleep(interval)
    finally:
        stop.set()
        reader.join(timeout=2.0)
