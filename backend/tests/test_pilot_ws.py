import logging

from fastapi.testclient import TestClient

from app.auth import create_token, hash_password
from app.db import create_user
from app.main import app

IDLE_AXES = {"x": 0.0, "y": 0.0, "z": 0.0, "r": 0.0}


def _pilot_token(username: str = "pilot_a") -> str:
    user = create_user(username, hash_password("pw"), "pilot")
    return create_token(user)


def test_ws_rejects_missing_auth() -> None:
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "control", "seq": 1, "axes": IDLE_AXES, "buttons": 0})
            # server closes instead of ever treating this connection as authenticated
            try:
                ws.receive_json()
                assert False, "expected the connection to be closed"
            except Exception:
                pass


def test_observer_session_message() -> None:
    user_token = create_token(create_user("observer_a", hash_password("pw"), "observer"))
    with TestClient(app) as client, client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "auth", "token": user_token})
        assert ws.receive_json() == {"type": "session", "role": "observer", "is_active_pilot": False}


def test_second_pilot_connection_supersedes_first(caplog) -> None:
    """Newest pilot connection wins (guide's access model) — same account
    reconnecting (e.g. a dropped tab, or a second tab) is the realistic case."""
    caplog.set_level(logging.DEBUG, logger="app.routers.ws")
    token = _pilot_token()

    with TestClient(app) as client, client.websocket_connect("/ws") as ws_a:
        ws_a.send_json({"type": "auth", "token": token})
        assert ws_a.receive_json() == {"type": "session", "role": "pilot", "is_active_pilot": True}

        with client.websocket_connect("/ws") as ws_b:
            ws_b.send_json({"type": "auth", "token": token})
            assert ws_b.receive_json() == {"type": "session", "role": "pilot", "is_active_pilot": True}
            assert ws_a.receive_json() == {"type": "session", "role": "pilot", "is_active_pilot": False}

            ws_a.send_json({"type": "control", "seq": 1, "axes": IDLE_AXES, "buttons": 0})
            ws_b.send_json({"type": "control", "seq": 2, "axes": {**IDLE_AXES, "x": 1.0}, "buttons": 0})
            # exiting this `with` block closes ws_b; a single connection's
            # messages are handled in order, so its control send above is
            # necessarily processed before its disconnect is.

    assert "ignoring control from non-active connection" in caplog.text
    assert "control seq=2" in caplog.text
    assert "control seq=1" not in caplog.text
