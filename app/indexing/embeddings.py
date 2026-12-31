"""Deterministic test vectors and a pinned, local-only embedding model."""

import json
import math
import re
from hashlib import blake2b
from pathlib import Path
from typing import Protocol

DIMENSIONS = 384
MINILM_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
MINILM_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
_IDENTIFIER = re.compile(r"[A-Za-z0-9]+")
_CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


def terms(value: str) -> list[str]:
    return [
        piece.lower()
        for token in _IDENTIFIER.findall(value)
        for piece in _CAMEL_BOUNDARY.split(token)
        if len(piece) <= 64
    ]


class Embedder(Protocol):
    profile: str

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class FixtureEmbeddings:
    profile = "fixture-hash-v1"

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors = []
        for text in texts:
            vector = [0.0] * DIMENSIONS
            for token in terms(text):
                bucket = (
                    int.from_bytes(blake2b(token.encode(), digest_size=4).digest())
                    % DIMENSIONS
                )
                vector[bucket] += 1
            if not any(vector):
                vector[0] = 1.0
            length = math.sqrt(sum(value * value for value in vector))
            vectors.append([value / length for value in vector])
        return vectors


class MiniLMEmbeddings:
    profile = f"minilm-{MINILM_REVISION}-l2-v1"

    def __init__(self, path: Path):
        from sentence_transformers import SentenceTransformer

        # Hugging Face's pinned cache layout binds the revision to the local snapshot.
        if (
            path.name != MINILM_REVISION
            or path.parent.name != "snapshots"
            or not (path / "model.safetensors").is_file()
        ):
            raise ValueError(
                "EMBEDDING_PATH must be the pinned Hugging Face snapshot directory"
            )
        self.model = SentenceTransformer(
            str(path),
            local_files_only=True,
            trust_remote_code=False,
            device="cpu",
            model_kwargs={"use_safetensors": True},
        )
        if self.model.get_sentence_embedding_dimension() != DIMENSIONS:
            raise ValueError("unexpected embedding dimension")

    def embed(self, texts: list[str]) -> list[list[float]]:
        return self.model.encode(
            texts, batch_size=16, normalize_embeddings=True, show_progress_bar=False
        ).tolist()


def vector_literal(vector: list[float]) -> str:
    if (
        len(vector) != DIMENSIONS
        or not all(math.isfinite(value) for value in vector)
        or not any(vector)
    ):
        raise ValueError("invalid embedding vector")
    return json.dumps(vector, separators=(",", ":"), allow_nan=False)
