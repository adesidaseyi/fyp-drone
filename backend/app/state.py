"""Process-wide singletons shared between the WebSocket router, REST router,
and the mock generators (avoids circular imports between those modules).
"""

from __future__ import annotations

from app.connection_manager import ConnectionManager
from app.mavlink_control import from_env as _control_from_env
from app.pilot_registry import PilotRegistry

manager = ConnectionManager()
pilot_registry = PilotRegistry()
# Control uplink to the flight controller. Disabled unless CONTROL_SINK=mavlink
# (see mavlink_control.py for the safety rationale); send() is a no-op when off.
control_output = _control_from_env()
