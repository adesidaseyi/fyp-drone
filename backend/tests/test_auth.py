from fastapi.testclient import TestClient

from app.auth import create_token, hash_password
from app.db import create_user
from app.main import app


def _make_token(username: str, password: str, role: str) -> str:
    user = create_user(username, hash_password(password), role)
    return create_token(user)


def _enrol_files() -> list[tuple[str, tuple[str, bytes, str]]]:
    return [("images", (f"{i}.jpg", b"fake-image-bytes", "image/jpeg")) for i in range(5)]


def test_login_success() -> None:
    create_user("alice", hash_password("secret123"), "pilot")
    with TestClient(app) as client:
        response = client.post("/api/login", json={"username": "alice", "password": "secret123"})
    assert response.status_code == 200
    body = response.json()
    assert body["username"] == "alice"
    assert body["role"] == "pilot"
    assert body["token"]


def test_login_wrong_password() -> None:
    create_user("alice", hash_password("secret123"), "pilot")
    with TestClient(app) as client:
        response = client.post("/api/login", json={"username": "alice", "password": "wrong"})
    assert response.status_code == 401


def test_login_unknown_user() -> None:
    with TestClient(app) as client:
        response = client.post("/api/login", json={"username": "nobody", "password": "x"})
    assert response.status_code == 401


def test_me_requires_token() -> None:
    with TestClient(app) as client:
        response = client.get("/api/me")
    assert response.status_code == 401


def test_me_with_valid_token() -> None:
    token = _make_token("bob", "pw", "observer")
    with TestClient(app) as client:
        response = client.get("/api/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json() == {"username": "bob", "role": "observer"}


def test_enrol_rejected_for_observer() -> None:
    token = _make_token("obs", "pw", "observer")
    with TestClient(app) as client:
        response = client.post(
            "/api/enrol",
            data={"name": "Test Person"},
            files=_enrol_files(),
            headers={"Authorization": f"Bearer {token}"},
        )
    assert response.status_code == 403


def test_enrol_accepted_for_pilot() -> None:
    token = _make_token("pilot1", "pw", "pilot")
    with TestClient(app) as client:
        response = client.post(
            "/api/enrol",
            data={"name": "Test Person"},
            files=_enrol_files(),
            headers={"Authorization": f"Bearer {token}"},
        )
    assert response.status_code == 201


def test_enrol_requires_auth_at_all() -> None:
    with TestClient(app) as client:
        response = client.post("/api/enrol", data={"name": "Test Person"}, files=_enrol_files())
    assert response.status_code == 401


def test_delete_identity_rejected_for_observer() -> None:
    token = _make_token("obs2", "pw", "observer")
    with TestClient(app) as client:
        # Any id is fine — auth must reject before the 404-not-found check.
        response = client.delete("/api/identities/does-not-exist", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 403


def test_identities_read_open_to_observer() -> None:
    token = _make_token("obs3", "pw", "observer")
    with TestClient(app) as client:
        response = client.get("/api/identities", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200


def test_health_still_unauthenticated() -> None:
    with TestClient(app) as client:
        response = client.get("/api/health")
    assert response.status_code == 200


def test_blank_but_present_env_var_falls_back_to_default_path(monkeypatch) -> None:
    """Regression test: a `.env` line present but with nothing after the `=`
    (e.g. `GCS_DB_PATH=`) sets the variable to "", not "unset". `.get(key,
    default)` only falls back on a fully missing key, so this used to
    resolve to an empty path — which sqlite3.connect() treats as "make a
    private temporary database and discard it when the connection closes".
    Every query then looked like "no such table: users" even though the
    real database on disk (at the intended default path) was completely
    fine and untouched. `_db_path()` must treat blank the same as absent."""
    from app.db import _db_path

    monkeypatch.delenv("GCS_DB_PATH", raising=False)
    assert _db_path() == "gcs_users.db"

    monkeypatch.setenv("GCS_DB_PATH", "")  # present but blank, like the .env bug
    assert _db_path() == "gcs_users.db"

    monkeypatch.setenv("GCS_DB_PATH", "/some/real/path.db")
    assert _db_path() == "/some/real/path.db"
