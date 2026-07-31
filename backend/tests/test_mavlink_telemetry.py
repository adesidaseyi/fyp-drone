"""Unit tests for the MAVLink -> TelemetryMessage translation.

These exercise the pure field mapping in `TelemetrySnapshot` with lightweight
fake MAVLink messages (a `get_type()` plus attributes — the same shape
pymavlink message objects expose), so they run fast and need no UDP socket.
The real wire-format path is covered by the live sim + backend check.
"""

from __future__ import annotations

import math

from app.mavlink_telemetry import TelemetrySnapshot


class FakeMsg:
    """Stand-in for a decoded pymavlink message."""

    def __init__(self, mtype: str, **fields) -> None:
        self._type = mtype
        self.__dict__.update(fields)

    def get_type(self) -> str:
        return self._type


def _attitude() -> FakeMsg:
    # yaw 3*pi/2 rad -> 270 deg, roll 0.1 rad -> ~5.73 deg
    return FakeMsg("ATTITUDE", roll=0.1, pitch=-0.05, yaw=3 * math.pi / 2)


def _position() -> FakeMsg:
    return FakeMsg(
        "GLOBAL_POSITION_INT",
        lat=66_018_000,       # 6.6018 * 1e7
        lon=33_515_000,       # 3.3515 * 1e7
        alt=83_200,           # mm MSL -> 83.2 m
        relative_alt=81_000,  # mm -> 81.0 m
    )


def _sys_status(remaining: int = 50) -> FakeMsg:
    return FakeMsg(
        "SYS_STATUS",
        voltage_battery=15_600,  # mV -> 15.6 V
        current_battery=1210,    # cA -> 12.1 A
        battery_remaining=remaining,
    )


def _gps() -> FakeMsg:
    return FakeMsg("GPS_RAW_INT", fix_type=3, satellites_visible=14, eph=90)  # HDOP 0.9


def _vfr() -> FakeMsg:
    return FakeMsg("VFR_HUD", groundspeed=6.14, heading=325)


def _fully_populated() -> TelemetrySnapshot:
    snap = TelemetrySnapshot()
    for msg in (_attitude(), _position(), _sys_status(), _gps(), _vfr()):
        snap.update(msg)
    return snap


def test_build_message_is_none_until_all_fields_present() -> None:
    snap = TelemetrySnapshot()
    assert snap.build_message() is None
    snap.update(_attitude())
    snap.update(_position())
    # still missing battery/gps/vfr
    assert snap.build_message() is None


def test_full_translation_maps_every_field() -> None:
    msg = _fully_populated().build_message()
    assert msg is not None
    assert msg.type == "telemetry"

    # radians -> degrees, yaw normalized into 0..360
    assert msg.attitude.roll == round(math.degrees(0.1), 2)
    assert msg.attitude.yaw == 270.0

    # 1e7 lat/lon scaling and mm -> m altitude
    assert msg.position.lat == 6.6018
    assert msg.position.lon == 3.3515
    assert msg.position.alt_m == 83.2
    assert msg.position.rel_alt_m == 81.0

    # mV -> V, cA -> A
    assert msg.battery.voltage == 15.6
    assert msg.battery.current_a == 12.1
    assert msg.battery.remaining_pct == 50.0

    assert msg.gps.fix_type == 3
    assert msg.gps.satellites == 14
    assert msg.gps.hdop == 0.9

    assert msg.vfr.groundspeed_ms == 6.1
    assert msg.vfr.heading == 325.0


def test_heartbeat_sets_armed_and_mode() -> None:
    snap = _fully_populated()
    # base_mode with the safety-armed bit (128) set, custom_mode 4 -> GUIDED
    snap.update(FakeMsg("HEARTBEAT", base_mode=0b1000_0000, custom_mode=4))
    msg = snap.build_message()
    assert msg is not None
    assert msg.armed is True
    assert msg.mode == "GUIDED"


def test_heartbeat_disarmed_and_unknown_mode_falls_back() -> None:
    snap = _fully_populated()
    snap.update(FakeMsg("HEARTBEAT", base_mode=0, custom_mode=999))
    msg = snap.build_message()
    assert msg is not None
    assert msg.armed is False
    assert msg.mode == "MODE_999"  # unmapped mode stays visible as its raw number


def test_unknown_battery_remaining_clamped_to_zero() -> None:
    snap = _fully_populated()
    snap.update(_sys_status(remaining=-1))  # MAVLink "unknown" sentinel
    msg = snap.build_message()
    assert msg is not None
    assert msg.battery.remaining_pct == 0.0


def test_unknown_hdop_sentinel_becomes_zero() -> None:
    snap = _fully_populated()
    snap.update(FakeMsg("GPS_RAW_INT", fix_type=1, satellites_visible=0, eph=65535))
    msg = snap.build_message()
    assert msg is not None
    assert msg.gps.hdop == 0.0


def test_ekf_status_report_toggles_ekf_ok() -> None:
    snap = _fully_populated()
    assert snap.build_message().ekf_ok is True  # optimistic default

    snap.update(FakeMsg("EKF_STATUS_REPORT", flags=0))  # nothing healthy
    assert snap.build_message().ekf_ok is False

    snap.update(FakeMsg("EKF_STATUS_REPORT", flags=1 | 2 | 8))  # att+velH+posH
    assert snap.build_message().ekf_ok is True
