"""A tiny MAVLink drone simulator — enough to exercise the real telemetry path.

Streams HEARTBEAT / ATTITUDE / GLOBAL_POSITION_INT / SYS_STATUS / GPS_RAW_INT /
VFR_HUD over UDP in the real MAVLink v2 wire format, so you can run the
`TELEMETRY_SOURCE=mavlink` backend and watch genuine decoded telemetry with no
drone and without standing up ArduPilot SITL.

This is a stand-in for development only. ArduPilot SITL (the guide's suggested
Phase 3 test target) is the real next validation step — it sends the same
message types this script does, so the backend needs no changes to move to it.

Usage (from backend/, with the venv):

    uv run python -m tools.mavlink_sim               # -> 127.0.0.1:14550
    uv run python -m tools.mavlink_sim --endpoint udpout:127.0.0.1:14550

Then, in another shell, run the backend against it:

    TELEMETRY_SOURCE=mavlink uv run uvicorn app.main:app --port 8000
"""

from __future__ import annotations

import argparse
import math
import time

from pymavlink import mavutil

# Same base coordinates and gentle motion as the mock generator, so the sim
# "flies" a familiar little circle.
BASE_LAT = 6.6018
BASE_LON = 3.3515
SEND_HZ = 5.0

MODE_GUIDED = 4  # ArduCopter custom_mode


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--endpoint",
        default="udpout:127.0.0.1:14550",
        help="MAVLink endpoint to send to (default: udpout:127.0.0.1:14550)",
    )
    args = parser.parse_args()

    conn = mavutil.mavlink_connection(args.endpoint, source_system=1, source_component=1)
    mav = conn.mav
    print(f"mavlink_sim: streaming to {args.endpoint} at {SEND_HZ:g} Hz (Ctrl-C to stop)")

    t0 = time.monotonic()
    interval = 1.0 / SEND_HZ
    while True:
        t = time.monotonic() - t0
        boot_ms = int(t * 1000)

        lat = BASE_LAT + 0.0006 * math.sin(t / 20)
        lon = BASE_LON + 0.0006 * math.cos(t / 20)
        heading_deg = (t * 6) % 360
        rel_alt_m = 81.0 + math.sin(t / 7)
        alt_m = 83.0 + math.sin(t / 7)
        groundspeed = 5.5 + 0.5 * math.sin(t / 5)
        remaining_pct = int(55 + 40 * math.sin(t / 120))
        voltage_mv = int((15.6 + 0.3 * math.sin(t / 60)) * 1000)

        # armed + GUIDED, matching a live, flying drone.
        mav.heartbeat_send(
            mavutil.mavlink.MAV_TYPE_QUADROTOR,
            mavutil.mavlink.MAV_AUTOPILOT_ARDUPILOTMEGA,
            mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED,
            MODE_GUIDED,
            mavutil.mavlink.MAV_STATE_ACTIVE,
        )
        mav.attitude_send(
            boot_ms,
            math.radians(8 * math.sin(t / 3)),   # roll
            math.radians(4 * math.sin(t / 4 + 1)),  # pitch
            math.radians(heading_deg),            # yaw
            0.0,
            0.0,
            0.0,
        )
        mav.global_position_int_send(
            boot_ms,
            int(lat * 1e7),
            int(lon * 1e7),
            int(alt_m * 1000),      # mm MSL
            int(rel_alt_m * 1000),  # mm above home
            0,
            0,
            0,
            int(heading_deg * 100),  # cdeg
        )
        mav.sys_status_send(
            0,  # sensors present
            0,  # sensors enabled
            0,  # sensors health
            500,  # load (0.1%)
            voltage_mv,
            1210,  # current: cA -> 12.1 A
            remaining_pct,
            0,
            0,
            0,
            0,
            0,
            0,
        )
        mav.gps_raw_int_send(
            int(t * 1e6),
            3,  # fix_type: 3D fix
            int(lat * 1e7),
            int(lon * 1e7),
            int(alt_m * 1000),
            90,   # eph: HDOP*100 -> 0.9
            120,  # epv
            int(groundspeed * 100),
            int(heading_deg * 100),
            14,  # satellites_visible
        )
        mav.vfr_hud_send(
            groundspeed,       # airspeed
            groundspeed,       # groundspeed
            int(heading_deg),  # heading
            50,                # throttle %
            alt_m,
            0.0,               # climb
        )

        time.sleep(interval)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nmavlink_sim: stopped")
