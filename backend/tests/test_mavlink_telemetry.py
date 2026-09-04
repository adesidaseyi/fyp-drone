"""Unit conversions from raw MAVLink fields to our telemetry contract.

These are the error-prone part of the real telemetry path: MAVLink reports
angles in radians, coordinates as 1e7-scaled integers, altitudes in mm,
voltage in mV and current in centiamps. Getting one of those wrong produces
plausible-looking numbers rather than an obvious failure, so they're pinned
here.

Messages are stubbed with SimpleNamespace rather than real pymavlink message
classes: we're testing our arithmetic, not pymavlink's constructors, and the
stubs don't break when pymavlink adds extension fields to a message.
"""

from types import SimpleNamespace

from app.mavlink_telemetry import GCS_SYSTEM_ID, MavlinkReader


def _msg(kind: str, src_system: int = 1, **fields):
    ns = SimpleNamespace(**fields)
    ns.get_type = lambda: kind
    ns.get_srcSystem = lambda: src_system
    return ns


def _reader() -> MavlinkReader:
    return MavlinkReader("udpout:127.0.0.1:1")  # never connected; we call _handle directly


class _FakeConn:
    """Only `flightmode` is read by _handle, and only on HEARTBEAT."""

    flightmode = "GUIDED"
    target_system = 1
    target_component = 1


def test_attitude_radians_become_degrees() -> None:
    reader = _reader()
    reader._handle(_FakeConn(), _msg("ATTITUDE", roll=0.5, pitch=-0.25, yaw=1.0))

    attitude = reader.snapshot.attitude
    assert attitude is not None
    assert round(attitude.roll, 2) == 28.65
    assert round(attitude.pitch, 2) == -14.32
    assert round(attitude.yaw, 2) == 57.30


def test_negative_yaw_normalises_to_compass_range() -> None:
    reader = _reader()
    reader._handle(_FakeConn(), _msg("ATTITUDE", roll=0.0, pitch=0.0, yaw=-1.0))

    attitude = reader.snapshot.attitude
    assert attitude is not None
    assert round(attitude.yaw, 2) == 302.70  # not -57.3


def test_global_position_scaling_with_a_good_fix() -> None:
    reader = _reader()
    reader._handle(_FakeConn(), _msg("GPS_RAW_INT", fix_type=3, satellites_visible=14, eph=90))
    reader._handle(
        _FakeConn(),
        _msg("GLOBAL_POSITION_INT", lat=66018000, lon=33515000, alt=83200, relative_alt=81000),
    )

    position = reader.snapshot.position
    assert position is not None
    assert round(position.lat, 5) == 6.6018
    assert round(position.lon, 5) == 3.3515
    assert position.alt_m == 83.2
    assert position.rel_alt_m == 81.0


def test_global_position_int_ignored_without_a_fix() -> None:
    """Verified against the live drone: ArduPilot sends GLOBAL_POSITION_INT
    even with no GPS lock at all, landing on lat=0/lon=0 — a real location
    in the Atlantic. Message presence isn't a valid signal on its own; this
    must gate on GPS_RAW_INT's fix_type, the same as the frontend's "No fix"
    label does."""
    reader = _reader()
    reader._handle(_FakeConn(), _msg("GPS_RAW_INT", fix_type=0, satellites_visible=0, eph=65535))
    reader._handle(
        _FakeConn(), _msg("GLOBAL_POSITION_INT", lat=0, lon=0, alt=130, relative_alt=2956)
    )

    assert reader.snapshot.position is None


def test_position_cleared_if_fix_is_lost_after_being_acquired() -> None:
    reader = _reader()
    reader._handle(_FakeConn(), _msg("GPS_RAW_INT", fix_type=3, satellites_visible=14, eph=90))
    reader._handle(
        _FakeConn(),
        _msg("GLOBAL_POSITION_INT", lat=66018000, lon=33515000, alt=83200, relative_alt=81000),
    )
    assert reader.snapshot.position is not None

    reader._handle(_FakeConn(), _msg("GPS_RAW_INT", fix_type=0, satellites_visible=0, eph=65535))
    reader._handle(
        _FakeConn(), _msg("GLOBAL_POSITION_INT", lat=66018001, lon=33515001, alt=83200, relative_alt=81000)
    )
    assert reader.snapshot.position is None


def test_battery_units() -> None:
    reader = _reader()
    reader._handle(
        _FakeConn(),
        _msg(
            "SYS_STATUS",
            voltage_battery=15600,  # mV
            current_battery=1210,  # centiamps
            battery_remaining=50,
            onboard_control_sensors_health=0xFFFFFFFF,
        ),
    )

    battery = reader.snapshot.battery
    assert battery is not None
    assert battery.voltage == 15.6
    assert battery.current_a == 12.1
    assert battery.remaining_pct == 50.0


def test_unmeasured_battery_current_is_not_negative() -> None:
    """MAVLink uses -1 for "not measured"; passing that straight through would
    render as a nonsensical -0.01 A."""
    reader = _reader()
    reader._handle(
        _FakeConn(),
        _msg(
            "SYS_STATUS",
            voltage_battery=15600,
            current_battery=-1,
            battery_remaining=-1,
            onboard_control_sensors_health=0,
        ),
    )

    battery = reader.snapshot.battery
    assert battery is not None
    assert battery.current_a == 0.0
    assert battery.remaining_pct == 0.0


def test_ekf_health_comes_from_sys_status_ahrs_bit() -> None:
    reader = _reader()
    reader._handle(
        _FakeConn(),
        _msg(
            "SYS_STATUS",
            voltage_battery=15600,
            current_battery=0,
            battery_remaining=100,
            onboard_control_sensors_health=0,  # AHRS bit clear
        ),
    )
    assert reader.snapshot.ekf_ok is False


def test_gps_eph_becomes_hdop_and_unknown_is_handled() -> None:
    reader = _reader()
    reader._handle(_FakeConn(), _msg("GPS_RAW_INT", fix_type=3, satellites_visible=14, eph=90))
    gps = reader.snapshot.gps
    assert gps is not None
    assert gps.fix_type == 3
    assert gps.satellites == 14
    assert gps.hdop == 0.9

    reader._handle(_FakeConn(), _msg("GPS_RAW_INT", fix_type=0, satellites_visible=0, eph=65535))
    gps = reader.snapshot.gps
    assert gps is not None
    assert gps.hdop == 99.99


def test_heartbeat_sets_mode_and_armed() -> None:
    reader = _reader()
    reader._handle(_FakeConn(), _msg("HEARTBEAT", base_mode=128, custom_mode=4))

    assert reader.snapshot.mode == "GUIDED"
    assert reader.snapshot.armed is True

    reader._handle(_FakeConn(), _msg("HEARTBEAT", base_mode=0, custom_mode=4))
    assert reader.snapshot.armed is False


def test_our_own_heartbeat_is_ignored() -> None:
    """We send heartbeats too; mavlink-router may echo them back. Treating one
    as the autopilot's would report the GCS's own mode as the aircraft's."""
    reader = _reader()
    reader._handle(
        _FakeConn(), _msg("HEARTBEAT", src_system=GCS_SYSTEM_ID, base_mode=128, custom_mode=0)
    )
    assert reader.snapshot.mode is None
    assert reader.snapshot.armed is False


def test_position_absent_until_a_fix_arrives() -> None:
    """Indoors there is no GLOBAL_POSITION_INT at all. Position must stay None
    rather than defaulting to 0,0 (a real location in the Atlantic)."""
    reader = _reader()
    reader._handle(_FakeConn(), _msg("ATTITUDE", roll=0.0, pitch=0.0, yaw=0.0))
    reader._handle(_FakeConn(), _msg("GPS_RAW_INT", fix_type=0, satellites_visible=0, eph=65535))

    assert reader.snapshot.position is None
    # ...and position is not counted as "missing", since its absence is valid.
    assert "GLOBAL_POSITION_INT" not in reader.snapshot.missing()


def test_missing_reports_what_has_not_arrived_yet() -> None:
    reader = _reader()
    assert set(reader.snapshot.missing()) == {
        "ATTITUDE",
        "SYS_STATUS",
        "GPS_RAW_INT",
        "VFR_HUD",
        "HEARTBEAT",
    }

    reader._handle(_FakeConn(), _msg("VFR_HUD", groundspeed=6.1, heading=325))
    assert "VFR_HUD" not in reader.snapshot.missing()
    vfr = reader.snapshot.vfr
    assert vfr is not None
    assert vfr.groundspeed_ms == 6.1
    assert vfr.heading == 325.0
