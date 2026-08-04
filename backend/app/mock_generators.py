"""Background asyncio loops that fabricate telemetry/detection/alert traffic.

This is Phase 1 of GCS_Dashboard_Clarity_Guide.md: enough realistic-looking
fake data to build and test the whole frontend against, with no drone
anywhere. Phase 3 replaces these loops one at a time with real MAVLink
telemetry, real recognition output, etc., behind the same message contract.
"""

from __future__ import annotations

import asyncio
import math
import random
import time
import uuid

from app import db
from app.connection_manager import ConnectionManager
from app.schemas import (
    AlertMessage,
    Attitude,
    Battery,
    Box,
    Detection,
    DetectionMessage,
    GpsFix,
    GpsPoint,
    Position,
    TelemetryMessage,
    Vfr,
)

# Example coordinates lifted from the guide's own §3.2 examples.
BASE_LAT = 6.6018
BASE_LON = 3.3515

KNOWN_IDENTITIES = ["Jane Doe", "John Smith"]
FLIGHT_MODES = ["GUIDED", "LOITER", "AUTO"]


class MockWorld:
    """Shared simulated drone state so detection/alert GPS lines up with telemetry."""

    def __init__(self) -> None:
        self.lat = BASE_LAT
        self.lon = BASE_LON
        self.mode = FLIGHT_MODES[0]
        self._t0 = time.monotonic()

    def elapsed(self) -> float:
        return time.monotonic() - self._t0


world = MockWorld()


async def telemetry_loop(manager: ConnectionManager) -> None:
    tick = 0
    while True:
        t = world.elapsed()
        world.lat = BASE_LAT + 0.0006 * math.sin(t / 20)
        world.lon = BASE_LON + 0.0006 * math.cos(t / 20)
        if tick > 0 and tick % 150 == 0:  # ~every 30s at 5 Hz
            world.mode = random.choice(FLIGHT_MODES)

        remaining_pct = 55 + 40 * math.sin(t / 120)  # slow oscillation, never near 0
        heading = (t * 6) % 360

        message = TelemetryMessage(
            ts=time.time(),
            attitude=Attitude(
                roll=round(8 * math.sin(t / 3), 2),
                pitch=round(4 * math.sin(t / 4 + 1), 2),
                yaw=round(heading, 1),
            ),
            position=Position(
                lat=round(world.lat, 6),
                lon=round(world.lon, 6),
                alt_m=round(83.0 + math.sin(t / 7), 1),
                rel_alt_m=round(81.0 + math.sin(t / 7), 1),
            ),
            battery=Battery(
                voltage=round(15.6 + 0.3 * math.sin(t / 60), 2),
                current_a=round(12.0 + random.uniform(-1.5, 1.5), 2),
                remaining_pct=round(remaining_pct, 1),
            ),
            gps=GpsFix(
                fix_type=3,
                satellites=random.randint(11, 16),
                hdop=round(random.uniform(0.7, 1.2), 2),
            ),
            vfr=Vfr(
                groundspeed_ms=round(5.5 + random.uniform(-1, 1.5), 1),
                heading=round(heading, 1),
            ),
            mode=world.mode,
            armed=True,
            ekf_ok=True,
        )
        await manager.broadcast(message.model_dump())
        tick += 1
        await asyncio.sleep(0.2)


async def detection_loop(manager: ConnectionManager) -> None:
    while True:
        num_detections = random.choice([0, 0, 1, 1, 1, 2])
        detections: list[Detection] = []
        for _ in range(num_detections):
            is_known = random.random() < 0.5
            identity = random.choice(KNOWN_IDENTITIES) if is_known else "Unknown"
            confidence = round(
                random.uniform(0.78, 0.97) if is_known else random.uniform(0.3, 0.6), 2
            )
            detections.append(
                Detection(
                    box=Box(
                        x=round(random.uniform(0.1, 0.75), 2),
                        y=round(random.uniform(0.1, 0.7), 2),
                        w=round(random.uniform(0.06, 0.14), 2),
                        h=round(random.uniform(0.1, 0.2), 2),
                    ),
                    identity=identity,
                    confidence=confidence,
                    gps=GpsPoint(lat=round(world.lat, 6), lon=round(world.lon, 6)),
                )
            )
        message = DetectionMessage(frame_ts=time.time(), detections=detections)
        await manager.broadcast(message.model_dump())
        await asyncio.sleep(2)


async def alert_loop(manager: ConnectionManager) -> None:
    while True:
        await asyncio.sleep(random.uniform(20, 30))
        identity = random.choice(KNOWN_IDENTITIES)
        message = AlertMessage(
            id=f"evt_{uuid.uuid4().hex[:8]}",
            ts=time.time(),
            identity=identity,
            confidence=round(random.uniform(0.8, 0.97), 2),
            gps=GpsPoint(lat=round(world.lat, 6), lon=round(world.lon, 6)),
        )
        # An alert *is* a recognition event — log it so /api/events reflects
        # live history, not just what was there at startup. (Real recognition
        # in a later Phase 3 step emits alerts the same way.)
        db.append_event(
            event_id=message.id,
            ts=message.ts,
            identity=message.identity,
            confidence=message.confidence,
            lat=message.gps.lat,
            lon=message.gps.lon,
        )
        await manager.broadcast(message.model_dump())
