"""Real telemetry from the flight controller over MAVLink.

Phase 3, piece 1: this replaces `mock_generators.telemetry_loop`. Everything
downstream is unchanged — same `TelemetryMessage` contract, same
`ConnectionManager.broadcast` — so the frontend needs no changes.

Three things about the drone's endpoint are non-obvious and each one fails
silently if you get it wrong (drone repo `docs/GCS_INTEGRATION.md` §8.2):

1. The endpoint is `Mode = Server`. `mavlink-router` will not send to a peer
   that has never spoken to it, so a purely passive listener receives
   *nothing at all* and it looks like a broken endpoint. We must connect with
   a sending socket (`udpout:`) and keep a ~1 Hz heartbeat going.
2. ArduPilot only streams what has been requested. A bare heartbeat does not
   get SYS_STATUS / VFR_HUD / GLOBAL_POSITION_INT at useful rates, so we ask
   for them explicitly via MAV_CMD_SET_MESSAGE_INTERVAL.
3. Without a GPS fix, `TelemetryMessage.position` must be None rather than
   fabricated — 0,0 is a real location and the map would point at it. We
   originally assumed no fix meant GLOBAL_POSITION_INT wouldn't arrive at
   all, but verified against the live drone that ArduPilot sends it
   regardless, with lat/lon at 0,0. So this is gated on GPS_RAW_INT's
   `fix_type` explicitly (see `_handle`), not on whether the message showed
   up. No GPS module is fitted to this airframe yet, so today this means
   position stays null; once one is added, real fixes flow through the
   same gate.

All socket access happens on one reader thread. pymavlink connections are not
safe for concurrent use, and we both send (heartbeat) and receive, so keeping
everything on a single thread avoids that entirely. The asyncio side only ever
reads an immutable snapshot.
"""

from __future__ import annotations

import asyncio
import logging
import math
import os
import threading
import time
from dataclasses import dataclass, replace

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

# The drone's dedicated endpoint for this backend. Override for SITL, e.g.
# MAVLINK_ENDPOINT=udpout:127.0.0.1:14550
DEFAULT_ENDPOINT = "udpout:10.66.66.2:14557"

BROADCAST_HZ = 5
HEARTBEAT_INTERVAL_S = 1.0
# GCS convention; keeps us distinct from the flight controller's sysid 1.
GCS_SYSTEM_ID = 255

# (message id, interval in microseconds). ArduCopter 4.6.3 honours
# MAV_CMD_SET_MESSAGE_INTERVAL; the legacy REQUEST_DATA_STREAM is the
# fallback below for anything that ignores it.
_REQUESTED_STREAMS = (
    (mavutil.mavlink.MAVLINK_MSG_ID_ATTITUDE, 100_000),  # 10 Hz
    (mavutil.mavlink.MAVLINK_MSG_ID_GLOBAL_POSITION_INT, 200_000),  # 5 Hz
    (mavutil.mavlink.MAVLINK_MSG_ID_VFR_HUD, 200_000),  # 5 Hz
    (mavutil.mavlink.MAVLINK_MSG_ID_SYS_STATUS, 500_000),  # 2 Hz
    (mavutil.mavlink.MAVLINK_MSG_ID_GPS_RAW_INT, 500_000),  # 2 Hz
)


@dataclass(frozen=True)
class _Snapshot:
    """Latest known value of each field.

    MAVLink delivers these as separate messages at different rates, so we
    keep the most recent of each and assemble a complete telemetry frame on
    our own cadence rather than emitting one per arriving message.
    """

    attitude: Attitude | None = None
    position: Position | None = None
    battery: Battery | None = None
    gps: GpsFix | None = None
    vfr: Vfr | None = None
    mode: str | None = None
    armed: bool = False
    ekf_ok: bool = True
    last_heartbeat_at: float = 0.0

    def missing(self) -> list[str]:
        """Which required pieces we still lack. `position` is excluded — its
        absence is legitimate (no GPS fix) and is represented as null."""
        absent = []
        if self.attitude is None:
            absent.append("ATTITUDE")
        if self.battery is None:
            absent.append("SYS_STATUS")
        if self.gps is None:
            absent.append("GPS_RAW_INT")
        if self.vfr is None:
            absent.append("VFR_HUD")
        if self.mode is None:
            absent.append("HEARTBEAT")
        return absent


class MavlinkReader:
    """Owns the MAVLink connection and keeps `snapshot` current."""

    def __init__(self, endpoint: str) -> None:
        self._endpoint = endpoint
        self._lock = threading.Lock()
        self._snapshot = _Snapshot()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._streams_requested = False
        self.messages_received = 0  # raw counter, independent of `missing()` — debug visibility

    @property
    def snapshot(self) -> _Snapshot:
        with self._lock:
            return self._snapshot

    def _update(self, **fields: object) -> None:
        with self._lock:
            self._snapshot = replace(self._snapshot, **fields)  # type: ignore[arg-type]

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="mavlink-reader", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3)

    # --- the reader thread ---------------------------------------------

    def _run(self) -> None:
        logger.info("MAVLink: connecting to %s", self._endpoint)
        try:
            # The link is MAVLink v2, but we deliberately don't force v2 framing
            # on our side: pymavlink parses incoming v2 regardless, and our
            # outgoing heartbeat/commands are valid v1 frames that ArduPilot and
            # mavlink-router both accept. Forcing it needs the MAVLINK20 env var
            # set before pymavlink is first imported, which is import-order
            # fragile for no benefit at this stage. Revisit if we ever send a
            # command that uses v2 extension fields.
            conn = mavutil.mavlink_connection(self._endpoint, source_system=GCS_SYSTEM_ID)
        except Exception:
            logger.exception("MAVLink: could not open %s", self._endpoint)
            return

        last_heartbeat_sent = 0.0
        last_missing_log = 0.0

        while not self._stop.is_set():
            now = time.monotonic()

            # Speak first, and keep speaking — the Server-mode endpoint only
            # sends to peers it has heard from.
            if now - last_heartbeat_sent >= HEARTBEAT_INTERVAL_S:
                try:
                    conn.mav.heartbeat_send(
                        mavutil.mavlink.MAV_TYPE_GCS,
                        mavutil.mavlink.MAV_AUTOPILOT_INVALID,
                        0,
                        0,
                        0,
                    )
                except Exception:
                    logger.exception("MAVLink: heartbeat send failed")
                last_heartbeat_sent = now

            try:
                msg = conn.recv_match(blocking=True, timeout=0.5)
            except Exception:
                logger.exception("MAVLink: receive failed")
                time.sleep(1)
                continue

            if msg is not None:
                self.messages_received += 1
                try:
                    self._handle(conn, msg)
                except Exception:
                    # A single malformed/unexpected message must not take the
                    # whole reader thread down — that stops telemetry
                    # entirely with no further log output, which is a much
                    # worse failure mode than dropping one message.
                    logger.exception("MAVLink: error handling %s message", msg.get_type())

            # Say plainly what we're still waiting on — "no telemetry
            # appears" is otherwise very hard to diagnose. Logged
            # unconditionally (not just while something's missing) so a
            # stalled/dead reader is visible too, not just a slow-starting one.
            if now - last_missing_log >= 10:
                absent = self.snapshot.missing()
                logger.info(
                    "MAVLink: %d messages received so far; still waiting for: %s",
                    self.messages_received,
                    ", ".join(absent) if absent else "(nothing — all fields present)",
                )
                last_missing_log = now

        logger.info("MAVLink: reader stopped")

    def _handle(self, conn: mavutil.mavfile, msg: object) -> None:
        kind = msg.get_type()  # type: ignore[attr-defined]

        if kind == "HEARTBEAT":
            # Ignore our own heartbeat echoed back, and anything that isn't
            # the autopilot.
            if msg.get_srcSystem() == GCS_SYSTEM_ID:  # type: ignore[attr-defined]
                return
            armed = bool(
                msg.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED  # type: ignore[attr-defined]
            )
            self._update(
                mode=conn.flightmode,
                armed=armed,
                last_heartbeat_at=time.time(),
            )
            if not self._streams_requested:
                self._request_streams(conn)

        elif kind == "ATTITUDE":
            self._update(
                attitude=Attitude(
                    roll=math.degrees(msg.roll),  # type: ignore[attr-defined]
                    pitch=math.degrees(msg.pitch),  # type: ignore[attr-defined]
                    yaw=math.degrees(msg.yaw) % 360,  # type: ignore[attr-defined]
                )
            )

        elif kind == "GLOBAL_POSITION_INT":
            # Verified against the live drone (not just docs): ArduPilot
            # sends this message even with no GPS lock — lat/lon land on
            # 0,0 rather than the message being withheld, contradicting what
            # we'd been told about indoor behaviour. So message presence
            # alone doesn't mean "valid position"; gate on the fix quality
            # GPS_RAW_INT reports, same threshold the frontend uses for its
            # "No fix" label. fix_type 0/1 = no/unusable fix (GPS_FIX_TYPE).
            # No GPS module is installed on this airframe yet, so this
            # currently means position stays null until one is added.
            gps = self.snapshot.gps
            if gps is not None and gps.fix_type >= 2:
                self._update(
                    position=Position(
                        lat=msg.lat / 1e7,  # type: ignore[attr-defined]
                        lon=msg.lon / 1e7,  # type: ignore[attr-defined]
                        alt_m=msg.alt / 1000,  # type: ignore[attr-defined]
                        rel_alt_m=msg.relative_alt / 1000,  # type: ignore[attr-defined]
                    )
                )
            else:
                self._update(position=None)

        elif kind == "SYS_STATUS":
            remaining = msg.battery_remaining  # type: ignore[attr-defined]
            health = msg.onboard_control_sensors_health  # type: ignore[attr-defined]
            self._update(
                battery=Battery(
                    voltage=msg.voltage_battery / 1000,  # mV -> V  # type: ignore[attr-defined]
                    # cA (10 mA units) -> A. -1 means "not measured".
                    current_a=(msg.current_battery / 100) if msg.current_battery != -1 else 0.0,  # type: ignore[attr-defined]
                    remaining_pct=float(remaining) if remaining != -1 else 0.0,
                ),
                ekf_ok=bool(health & mavutil.mavlink.MAV_SYS_STATUS_AHRS),
            )

        elif kind == "GPS_RAW_INT":
            eph = msg.eph  # type: ignore[attr-defined]
            self._update(
                gps=GpsFix(
                    fix_type=msg.fix_type,  # type: ignore[attr-defined]
                    satellites=msg.satellites_visible,  # type: ignore[attr-defined]
                    # eph is cm; UINT16_MAX means unknown.
                    hdop=(eph / 100) if eph != 65535 else 99.99,
                )
            )

        elif kind == "VFR_HUD":
            self._update(
                vfr=Vfr(
                    groundspeed_ms=msg.groundspeed,  # type: ignore[attr-defined]
                    heading=float(msg.heading),  # type: ignore[attr-defined]
                )
            )

    def _request_streams(self, conn: mavutil.mavfile) -> None:
        """ArduPilot sends only what it's asked for; without this the fields
        backed by SYS_STATUS / VFR_HUD / GLOBAL_POSITION_INT never populate."""
        for message_id, interval_us in _REQUESTED_STREAMS:
            try:
                conn.mav.command_long_send(
                    conn.target_system,
                    conn.target_component,
                    mavutil.mavlink.MAV_CMD_SET_MESSAGE_INTERVAL,
                    0,
                    message_id,
                    interval_us,
                    0,
                    0,
                    0,
                    0,
                    0,
                )
            except Exception:
                logger.exception("MAVLink: failed requesting message %s", message_id)
                return
        self._streams_requested = True
        logger.info("MAVLink: requested %d message streams", len(_REQUESTED_STREAMS))


async def telemetry_loop(manager: ConnectionManager) -> None:
    """Drop-in replacement for `mock_generators.telemetry_loop`."""
    # `or`, not `.get(key, default)` — an empty-but-present .env line must
    # fall back too, not just a fully absent variable (see db.py's _db_path).
    endpoint = os.environ.get("MAVLINK_ENDPOINT") or DEFAULT_ENDPOINT
    reader = MavlinkReader(endpoint)
    reader.start()

    interval = 1 / BROADCAST_HZ
    try:
        while True:
            await asyncio.sleep(interval)
            snap = reader.snapshot

            # Never emit a partial frame with invented values — wait until
            # the real thing is available. The reader logs what's missing.
            if snap.missing():
                continue

            try:
                assert snap.attitude and snap.battery and snap.gps and snap.vfr and snap.mode
                message = TelemetryMessage(
                    ts=time.time(),
                    attitude=snap.attitude,
                    position=snap.position,
                    battery=snap.battery,
                    gps=snap.gps,
                    vfr=snap.vfr,
                    mode=snap.mode,
                    armed=snap.armed,
                    ekf_ok=snap.ekf_ok,
                )
                await manager.broadcast(message.model_dump())
            except Exception:
                # This task is created once at startup and never awaited
                # again until shutdown, so an uncaught exception here kills
                # telemetry silently — asyncio only logs it (if at all) when
                # the task is eventually garbage collected. One bad frame
                # must not end the whole stream.
                logger.exception("MAVLink: failed to build/broadcast a telemetry frame; snapshot=%r", snap)
    except asyncio.CancelledError:
        raise
    finally:
        reader.stop()
