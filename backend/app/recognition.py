"""Face-recognition matching pipeline (guide §2 "Backend — recognition").

This is the model-agnostic core of recognition: turn enrolment images into a
representative embedding, and match a probe embedding against the enrolled
watchlist by cosine similarity with a threshold, yielding an identity name or
"Unknown". That matching logic is exactly what stays when real FaceNet lands —
only the embedding *function* changes.

The embedder is behind the `FaceEmbedder` protocol. The production
implementation is FaceNet (an InceptionResnetV1 producing a 512-d embedding per
detected face, guide §2/§7.6) — a substantial CV subproject that needs a real
face detector (e.g. MTCNN), a chosen ML stack, and real face-bearing video to
run on, so it's intentionally not wired here. `HashEmbedder` is a
dependency-free, deterministic stand-in so the enrolment → embedding → match →
identify path is real and testable today; swap it for a FaceNet-backed embedder
that implements the same protocol.
"""

from __future__ import annotations

import hashlib
import os
import struct
from typing import Protocol

import numpy as np

# Embedding dimensionality. FaceNet is 512; the stand-in uses a smaller vector
# (the matching math is identical regardless of dimension).
EMBEDDING_DIM = 128

# Cosine-similarity threshold above which a probe is considered a known
# identity. FaceNet needs this retuned against real aerial faces (§7.4).
DEFAULT_THRESHOLD = 0.6


class FaceEmbedder(Protocol):
    """Maps one image's bytes to a unit-length embedding vector."""

    def embed(self, image_bytes: bytes) -> list[float]: ...


class HashEmbedder:
    """Deterministic stand-in for FaceNet: a fixed, L2-normalized pseudo-random
    vector derived from the image bytes. Same bytes → same vector, different
    bytes → near-orthogonal vectors, which is enough to exercise the matching
    and threshold logic. It does NOT recognize faces — replace with a
    FaceNet-backed embedder for real recognition.
    """

    def embed(self, image_bytes: bytes) -> list[float]:
        seed = hashlib.sha256(image_bytes).digest()
        values: list[float] = []
        counter = 0
        while len(values) < EMBEDDING_DIM:
            block = hashlib.sha256(seed + counter.to_bytes(4, "big")).digest()
            for offset in range(0, len(block), 4):
                if len(values) >= EMBEDDING_DIM:
                    break
                (raw,) = struct.unpack(">I", block[offset : offset + 4])
                values.append(raw / 2**32 * 2 - 1)  # -> [-1, 1)
            counter += 1
        return _l2_normalize(np.asarray(values, dtype=np.float64)).tolist()


def _l2_normalize(vec: np.ndarray) -> np.ndarray:
    norm = float(np.linalg.norm(vec))
    if norm == 0.0:
        return vec
    return vec / norm


def mean_embedding(embeddings: list[list[float]]) -> list[float]:
    """Average several per-image embeddings into one representative vector
    (renormalized), as enrolment does over an identity's sample images."""
    if not embeddings:
        raise ValueError("need at least one embedding")
    stacked = np.asarray(embeddings, dtype=np.float64)
    return _l2_normalize(stacked.mean(axis=0)).tolist()


def cosine_similarity(a: list[float], b: list[float]) -> float:
    va = np.asarray(a, dtype=np.float64)
    vb = np.asarray(b, dtype=np.float64)
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    if denom == 0.0:
        return 0.0
    return float(np.dot(va, vb) / denom)


class Recognizer:
    """Matches a probe embedding against the enrolled watchlist."""

    def __init__(self, threshold: float = DEFAULT_THRESHOLD) -> None:
        self.threshold = threshold

    def match(
        self, probe: list[float], enrolled: list[tuple[str, list[float]]]
    ) -> tuple[str, float]:
        """Return (identity_name, similarity) for the best match at/above the
        threshold, else ("Unknown", best_similarity). Empty watchlist →
        ("Unknown", 0.0)."""
        best_name = "Unknown"
        best_sim = 0.0
        for name, embedding in enrolled:
            sim = cosine_similarity(probe, embedding)
            if sim > best_sim:
                best_sim = sim
                best_name = name
        if best_sim >= self.threshold:
            return best_name, best_sim
        return "Unknown", best_sim


def get_embedder() -> FaceEmbedder:
    """The active embedder. Returns the stand-in today; swap here (or dispatch
    on an env var) once a FaceNet-backed embedder is available."""
    return HashEmbedder()


def get_recognizer() -> Recognizer:
    threshold = float(os.environ.get("RECOGNITION_THRESHOLD", DEFAULT_THRESHOLD))
    return Recognizer(threshold=threshold)
