"""Control uplink: the pilot's gamepad -> MAVLink `MANUAL_CONTROL` (guide §3.1
"control out" + Decision #4).

The frontend already sends `control` messages (normalized axes) over the
WebSocket; this is the backend leg that turns the active pilot's input into
MANUAL_CONTROL and sends it toward the flight controller through the WireGuard
tunnel. It's the mirror image of the telemetry source: telemetry decodes
MAVLink *in*, this encodes MAVLink *out*.

⚠️ SAFETY / LEGALITY (guide §7.2). Hand-flying a drone beyond visual line of
sight over 4G means control inputs travel with variable, unbounded latency —
genuinely risky and often not legal without authorization. The guide's advice
is to prefer guided/waypoint control and raise raw stick control with your
supervisor first. Because of that, this output is **disabled by default**
(`CONTROL_SINK` unset / "none"); when disabled, `send()` is a safe no-op and no
MAVLink ever leaves the backend. Turn it on deliberately, against SITL first.

Decision #4 also settled on MANUAL_CONTROL over RC_CHANNELS_OVERRIDE, so this
does not fight the flight controller's RC failsafe.
"""

from __future__ import annotations

import logging
import os

from pymavlink import mavutil

logger = logging.getLogger(__name__)

# South-boundary contract (§3.1): control goes back to the FC through WireGuard.
# udpout means "send to" this address; default targets a local SITL.
DEFAULT_ENDPOINT = "udpout:127.0.0.1:14556"
# GCS ground-station source id (255 is the conventional value for a GCS).
GCS_SOURCE_SYSTEM = 255

# MANUAL_CONTROL axes are int16 in the range [-1000, 1000].
AXIS_MAX = 1000


def scale_axis(value: float) -> int:
    """Map a normalized axis in [-1.0, 1.0] to a MANUAL_CONTROL int in
    [-1000, 1000], clamping anything out of range."""
    clamped = max(-1.0, min(1.0, value))
    return int(round(clamped * AXIS_MAX))


class ControlOutput:
    """Sends MANUAL_CONTROL to the flight controller, or does nothing when the
    control sink is disabled (the default)."""

    def __init__(
        self,
        enabled: bool,
        endpoint: str = DEFAULT_ENDPOINT,
        target_system: int = 1,
    ) -> None:
        self.enabled = enabled
        self.endpoint = endpoint
        self.target_system = target_system
        self._conn: mavutil.mavfile | None = None

    def start(self) -> None:
        if not self.enabled:
            logger.info("control sink disabled — MANUAL_CONTROL will not be sent")
            return
        logger.warning(
            "control sink ENABLED — sending MANUAL_CONTROL to %s (target system %d). "
            "Confirm this is intended and authorized (guide §7.2).",
            self.endpoint,
            self.target_system,
        )
        self._conn = mavutil.mavlink_connection(
            self.endpoint, source_system=GCS_SOURCE_SYSTEM, dialect="ardupilotmega"
        )

    def send(self, axes: dict[str, float], buttons: int) -> None:
        """Encode one control frame as MANUAL_CONTROL and send it. A no-op when
        disabled (or before start()), so callers never need to special-case it.

        Contract axes are {x, y, z, r} in [-1, 1] (guide §3.2). ArduPilot reads
        MANUAL_CONTROL as x=pitch, y=roll, z=throttle, r=yaw. The linear
        [-1,1]->[-1000,1000] mapping here (throttle included) is the starting
        point — confirm ArduPilot's throttle convention and the accepting
        flight mode during integration (§3.1)."""
        if not self.enabled or self._conn is None:
            return
        self._conn.mav.manual_control_send(
            self.target_system,
            scale_axis(axes.get("x", 0.0)),
            scale_axis(axes.get("y", 0.0)),
            scale_axis(axes.get("z", 0.0)),
            scale_axis(axes.get("r", 0.0)),
            buttons & 0xFFFF,
        )

    def close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None


def from_env() -> ControlOutput:
    """Build the control output from environment config (disabled by default)."""
    enabled = os.environ.get("CONTROL_SINK", "none").strip().lower() == "mavlink"
    endpoint = os.environ.get("MAVLINK_CONTROL_ENDPOINT", DEFAULT_ENDPOINT)
    target_system = int(os.environ.get("MAVLINK_TARGET_SYSTEM", "1"))
    return ControlOutput(enabled=enabled, endpoint=endpoint, target_system=target_system)
