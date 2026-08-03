"""Tests for the MANUAL_CONTROL uplink (guide §3.1 control out).

Axis scaling is a pure function; the disabled-by-default safety behaviour is
checked directly. The live encode-and-send path (pilot WS -> MANUAL_CONTROL on
the wire) is exercised by the end-to-end check with a pymavlink receiver.
"""

from app.mavlink_control import ControlOutput, scale_axis


def test_scale_axis_endpoints_and_midpoint() -> None:
    assert scale_axis(0.0) == 0
    assert scale_axis(1.0) == 1000
    assert scale_axis(-1.0) == -1000
    assert scale_axis(0.5) == 500
    assert scale_axis(-0.25) == -250


def test_scale_axis_clamps_out_of_range() -> None:
    assert scale_axis(2.5) == 1000
    assert scale_axis(-9.0) == -1000


def test_send_is_noop_when_disabled() -> None:
    # The default posture: no connection opened, send() must not raise or emit.
    out = ControlOutput(enabled=False)
    out.start()  # disabled -> opens nothing
    assert out._conn is None
    out.send({"x": 1.0, "y": 0.0, "z": 0.0, "r": 0.0}, buttons=0)  # no-op, no error
    out.close()


def test_send_before_start_is_noop() -> None:
    # Even when "enabled", nothing is sent until start() opens the link, so a
    # stray early send() can't blow up.
    out = ControlOutput(enabled=True)
    assert out._conn is None
    out.send({"x": 0.5}, buttons=0)  # no connection yet -> no-op
