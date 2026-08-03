"""Tests for the SQLite-backed identities watchlist and recognition events.

The isolated_db fixture (conftest.py) points each test at its own fresh DB and
runs init_db(), so db-level tests start empty. REST tests go through
TestClient, whose app lifespan also seeds the reference identities.
"""

from fastapi.testclient import TestClient

from app import db
from app.auth import create_token, hash_password
from app.db import create_user
from app.main import app


# --- db layer ---------------------------------------------------------------


def test_identity_create_list_delete_roundtrip() -> None:
    assert db.count_identities() == 0
    db.create_identity("id-1", "Jane Doe", 5, 1000.0)
    db.create_identity("id-2", "John Smith", 6, 1001.0)

    names = {i.name for i in db.list_identities()}
    assert names == {"Jane Doe", "John Smith"}
    assert db.count_identities() == 2

    assert db.delete_identity("id-1") is True
    assert db.delete_identity("id-1") is False  # already gone
    assert [i.id for i in db.list_identities()] == ["id-2"]


def test_create_identity_overwrites_same_id() -> None:
    db.create_identity("same", "First", 5, 1000.0)
    db.create_identity("same", "Second", 9, 1002.0)
    identities = db.list_identities()
    assert len(identities) == 1
    assert identities[0].name == "Second"
    assert identities[0].sample_count == 9


def test_events_query_filters_and_ordering() -> None:
    db.append_event("e1", 100.0, "Jane Doe", 0.9, 6.60, 3.35)
    db.append_event("e2", 200.0, "John Smith", 0.8, 6.61, 3.36)
    db.append_event("e3", 300.0, "Jane Doe", 0.95, 6.62, 3.37)

    # newest first
    assert [e.id for e in db.query_events()] == ["e3", "e2", "e1"]
    # by identity
    assert [e.id for e in db.query_events(identity="Jane Doe")] == ["e3", "e1"]
    # by time window (inclusive)
    assert [e.id for e in db.query_events(from_ts=150.0, to_ts=250.0)] == ["e2"]
    # nested gps rebuilt from the lat/lon columns
    assert db.query_events(identity="John Smith")[0].gps.lon == 3.36


# --- REST layer -------------------------------------------------------------


def _token(username: str, role: str) -> str:
    return create_token(create_user(username, hash_password("pw"), role))


def _enrol_files() -> list[tuple[str, tuple[str, bytes, str]]]:
    return [("images", (f"{i}.jpg", b"fake-image-bytes", "image/jpeg")) for i in range(5)]


def test_enrol_then_appears_in_list_then_deletable() -> None:
    token = _token("pilot_e", "pilot")
    headers = {"Authorization": f"Bearer {token}"}
    with TestClient(app) as client:
        created = client.post(
            "/api/enrol", data={"name": "New Face"}, files=_enrol_files(), headers=headers
        )
        assert created.status_code == 201
        new_id = created.json()["id"]

        listed = client.get("/api/identities", headers=headers)
        assert listed.status_code == 200
        assert "New Face" in {i["name"] for i in listed.json()}

        assert client.delete(f"/api/identities/{new_id}", headers=headers).status_code == 204
        # second delete now 404s (persisted removal, not just a dict pop)
        assert client.delete(f"/api/identities/{new_id}", headers=headers).status_code == 404


def test_events_endpoint_filters_by_identity() -> None:
    token = _token("obs_e", "observer")
    headers = {"Authorization": f"Bearer {token}"}
    db.append_event("evt_a", 100.0, "Alpha", 0.9, 6.6, 3.3)
    db.append_event("evt_b", 200.0, "Beta", 0.9, 6.6, 3.3)
    with TestClient(app) as client:
        response = client.get("/api/events", params={"identity": "Beta"}, headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert [e["id"] for e in body] == ["evt_b"]
