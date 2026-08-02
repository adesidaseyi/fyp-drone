"""Tests for the recognition matching pipeline (model-agnostic core).

These exercise the embedding + cosine-matching + threshold logic that stays put
when real FaceNet replaces the stand-in embedder, plus the embedding storage
roundtrip in the DB.
"""

import math

from fastapi.testclient import TestClient

from app import db
from app.auth import create_token, hash_password
from app.main import app
from app.recognition import (
    EMBEDDING_DIM,
    HashEmbedder,
    Recognizer,
    cosine_similarity,
    mean_embedding,
)


def _norm(vec: list[float]) -> float:
    return math.sqrt(sum(v * v for v in vec))


def test_embedder_is_deterministic_and_unit_length() -> None:
    embedder = HashEmbedder()
    a1 = embedder.embed(b"same-image-bytes")
    a2 = embedder.embed(b"same-image-bytes")
    assert a1 == a2  # deterministic
    assert len(a1) == EMBEDDING_DIM
    assert abs(_norm(a1) - 1.0) < 1e-9  # L2-normalized


def test_distinct_inputs_are_near_orthogonal() -> None:
    embedder = HashEmbedder()
    a = embedder.embed(b"person-a")
    b = embedder.embed(b"person-b")
    # Two independent unit vectors in 128-d sit close to orthogonal.
    assert abs(cosine_similarity(a, b)) < 0.4


def test_mean_embedding_is_unit_length() -> None:
    embedder = HashEmbedder()
    samples = [embedder.embed(f"img-{i}".encode()) for i in range(5)]
    mean = mean_embedding(samples)
    assert len(mean) == EMBEDDING_DIM
    assert abs(_norm(mean) - 1.0) < 1e-9


def test_recognizer_matches_nearest_above_threshold() -> None:
    embedder = HashEmbedder()
    jane = embedder.embed(b"jane")
    john = embedder.embed(b"john")
    recognizer = Recognizer(threshold=0.6)

    # A probe identical to Jane's embedding matches Jane at similarity 1.0.
    name, sim = recognizer.match(jane, [("Jane", jane), ("John", john)])
    assert name == "Jane"
    assert sim > 0.99


def test_recognizer_returns_unknown_below_threshold() -> None:
    embedder = HashEmbedder()
    enrolled = [("Jane", embedder.embed(b"jane")), ("John", embedder.embed(b"john"))]
    stranger = embedder.embed(b"a-total-stranger")
    name, _ = Recognizer(threshold=0.6).match(stranger, enrolled)
    assert name == "Unknown"


def test_recognizer_empty_watchlist_is_unknown() -> None:
    name, sim = Recognizer().match(HashEmbedder().embed(b"anyone"), [])
    assert name == "Unknown"
    assert sim == 0.0


def test_db_stores_and_lists_embeddings() -> None:
    # Reference-style seed without an embedding is excluded from the watchlist.
    db.create_identity("seed", "Seed Only", 5, 1000.0)
    db.create_identity("with-emb", "Has Embedding", 5, 1001.0, embedding=[0.1] * EMBEDDING_DIM)

    enrolled = db.list_enrolled_embeddings()
    assert [name for name, _ in enrolled] == ["Has Embedding"]
    assert len(enrolled[0][1]) == EMBEDDING_DIM


def test_enrol_endpoint_stores_matchable_embedding() -> None:
    """Full loop: enrol over HTTP computes + stores a mean embedding, and the
    recognizer then matches a probe built the same way from the same images."""
    sample_bytes = [f"face-sample-{i}".encode() for i in range(5)]
    files = [("images", (f"{i}.jpg", data, "image/jpeg")) for i, data in enumerate(sample_bytes)]
    token = create_token(db.create_user("pilot_r", hash_password("pw"), "pilot"))

    with TestClient(app) as client:
        created = client.post(
            "/api/enrol",
            data={"name": "Probe Match"},
            files=files,
            headers={"Authorization": f"Bearer {token}"},
        )
        assert created.status_code == 201

    embedder = HashEmbedder()
    probe = mean_embedding([embedder.embed(b) for b in sample_bytes])
    name, sim = get_recognizer_for_test().match(probe, db.list_enrolled_embeddings())
    assert name == "Probe Match"
    assert sim > 0.99


def get_recognizer_for_test() -> Recognizer:
    return Recognizer(threshold=0.6)
