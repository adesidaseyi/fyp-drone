"""Process-wide singletons shared between the WebSocket router, REST router,
and the mock generators (avoids circular imports between those modules).
"""

from __future__ import annotations

from app.connection_manager import ConnectionManager
from app.pilot_registry import PilotRegistry

manager = ConnectionManager()
pilot_registry = PilotRegistry()
