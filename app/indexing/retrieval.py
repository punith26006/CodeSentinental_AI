"""Persist immutable snapshots and query scoped PostgreSQL rankings."""

import json
from dataclasses import asdict, dataclass
from hashlib import sha256
from time import monotonic
from typing import Literal

from psycopg.types.json import Jsonb

from app.config import Repository
from app.db import Database

from .chunking import Chunk
from .embeddings import Embedder, terms, vector_literal
from .snapshot import PARSER_VERSION, CachedSource, SourceFile, ingest, source_parser

Mode = Literal["lexical", "vector", "hybrid"]
_COLUMNS = (
    "c.id, c.path, c.start_line, c.end_line, c.symbol, c.parser, c.checksum, c.content"
)
_SCOPE = "c.scope = %s AND c.commit_id = %s AND c.profile = %s"
_LEXICAL = f"""
    SELECT {_COLUMNS}, ts_rank_cd(c.lexical, query.terms)::float8 AS score
    FROM chunks c CROSS JOIN plainto_tsquery('simple', %s) AS query(terms)
    WHERE {_SCOPE} AND c.lexical @@ query.terms
    ORDER BY score DESC, c.id LIMIT %s
"""
_VECTOR = f"""
    SELECT {_COLUMNS}, (e.value <=> %s::vector)::float8 AS score
    FROM chunks c JOIN embeddings e USING (scope, profile, checksum)
    WHERE {_SCOPE}
    ORDER BY score, c.id LIMIT %s
"""


@dataclass(frozen=True)
class IndexStats:
    files: int
    chunks: int
    skipped: int
    new_embeddings: int
    reused_embeddings: int
    elapsed_ms: int
    reused_files: int = 0
    existing: bool = False


def reciprocal_rank(lists: list[list[str]], *, constant: int = 60) -> dict[str, float]:
    if constant < 1:
        raise ValueError("fusion constant must be positive")
    scores: dict[str, float] = {}
    for ranking in lists:
        for rank, identifier in enumerate(dict.fromkeys(ranking), start=1):
            scores[identifier] = scores.get(identifier, 0.0) + 1 / (constant + rank)
    return dict(sorted(scores.items(), key=lambda item: (-item[1], item[0])))


class Index:
    def __init__(self, db: Database, embedder: Embedder):
        self.db = db
        self.embedder = embedder
        self.profile = f"parser-{PARSER_VERSION}/{embedder.profile}"

    def _key(self, repo: Repository, commit: str) -> tuple[str, str, str]:
        return repo.scope, commit, self.profile

    def publish(self, repo: Repository, commit: str) -> IndexStats:
        commit = commit.lower()
        key = self._key(repo, commit)
        started = monotonic()
        with self.db.transaction() as connection:
            connection.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                ("index/" + repo.scope,),
            )
            existing = connection.execute(
                "SELECT stats FROM snapshots WHERE scope = %s AND commit_id = %s AND profile = %s",
                key,
            ).fetchone()
            if existing:
                return IndexStats(
                    **(
                        existing["stats"]
                        | {
                            "existing": True,
                            "new_embeddings": 0,
                            "reused_files": existing["stats"]["files"],
                            "reused_embeddings": existing["stats"]["chunks"],
                            "elapsed_ms": round((monotonic() - started) * 1000),
                        }
                    )
                )
            snapshot = ingest(
                repo.checkout, commit, cached=self._previous(connection, repo)
            )
            contents = {chunk.sha256: chunk.text for chunk in snapshot.chunks}
            cached = connection.execute(
                "SELECT checksum FROM embeddings WHERE scope = %s AND profile = %s AND checksum = ANY(%s::text[])",
                (repo.scope, self.profile, list(contents)),
            ).fetchall()
            cached_ids = {row["checksum"] for row in cached}
            missing = [checksum for checksum in contents if checksum not in cached_ids]
            stats = IndexStats(
                len(snapshot.files),
                len(snapshot.chunks),
                len(snapshot.skipped),
                len(missing),
                len(snapshot.chunks) - len(missing),
                0,
                snapshot.reused_files,
            )
            files = [asdict(file) for file in snapshot.files]
            checksum = sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
            connection.execute(
                "INSERT INTO snapshots (scope, commit_id, profile, checksum, files, skipped, stats) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (
                    *key,
                    checksum,
                    Jsonb(files),
                    Jsonb([asdict(file) for file in snapshot.skipped]),
                    Jsonb(asdict(stats)),
                ),
            )
            with connection.cursor() as cursor:
                for offset in range(0, len(missing), 32):
                    batch = missing[offset : offset + 32]
                    vectors = self.embedder.embed([contents[check] for check in batch])
                    cursor.executemany(
                        "INSERT INTO embeddings (scope, profile, checksum, value) VALUES (%s, %s, %s, %s::vector)",
                        [
                            (repo.scope, self.profile, check, vector_literal(vector))
                            for check, vector in zip(batch, vectors, strict=True)
                        ],
                    )
                cursor.executemany(
                    """
                    INSERT INTO chunks (
                        scope, commit_id, profile, id, path, start_line, end_line, symbol, parser,
                        checksum, content, lexical
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, to_tsvector('simple', %s))
                    """,
                    [
                        (
                            *key,
                            chunk_id(chunk.path, chunk.start_line, chunk.sha256),
                            chunk.path,
                            chunk.start_line,
                            chunk.end_line,
                            chunk.symbol,
                            chunk.parser,
                            chunk.sha256,
                            chunk.text,
                            " ".join(
                                terms(f"{chunk.path} {chunk.symbol or ''} {chunk.text}")
                            ),
                        )
                        for chunk in snapshot.chunks
                    ],
                )
            stats = IndexStats(
                **(
                    asdict(stats)
                    | {"elapsed_ms": round((monotonic() - started) * 1000)}
                )
            )
            connection.execute(
                "UPDATE snapshots SET stats = %s WHERE scope = %s AND commit_id = %s AND profile = %s",
                (Jsonb(asdict(stats)), *key),
            )
            return stats

    def _previous(
        self, connection, repo: Repository
    ) -> dict[tuple[str, str], CachedSource]:
        previous = connection.execute(
            "SELECT commit_id, files FROM snapshots WHERE scope = %s AND profile = %s "
            "ORDER BY created_at DESC, commit_id LIMIT 1",
            (repo.scope, self.profile),
        ).fetchone()
        if previous is None:
            return {}
        commit = previous["commit_id"]
        rows = connection.execute(
            f"SELECT {_COLUMNS} FROM chunks c WHERE {_SCOPE} ORDER BY c.start_line",
            self._key(repo, commit),
        ).fetchall()
        by_path: dict[str, list[Chunk]] = {}
        for row in rows:
            by_path.setdefault(row["path"], []).append(
                Chunk(
                    row["path"],
                    commit,
                    row["start_line"],
                    row["end_line"],
                    row["symbol"],
                    row["parser"],
                    row["checksum"],
                    row["content"],
                )
            )
        return {
            (file["object_id"], source_parser(file["path"])): CachedSource(
                SourceFile(**file),
                tuple(by_path.get(file["path"], ())),
            )
            for file in previous["files"]
        }

    def search(
        self, repo: Repository, commit: str, query: str, k: int, mode: Mode = "hybrid"
    ) -> list[dict]:
        normalized = " ".join(terms(query))
        if (
            not normalized
            or len(query) > 512
            or not 1 <= k <= 20
            or mode not in {"lexical", "vector", "hybrid"}
        ):
            raise ValueError("invalid search request")
        key = self._key(repo, commit)
        candidates = max(20, k * 2)
        with self.db.transaction() as connection:
            if mode != "vector":
                lexical = connection.execute(
                    _LEXICAL, (normalized, *key, candidates)
                ).fetchall()
            else:
                lexical = []
            if mode != "lexical":
                vector = vector_literal(self.embedder.embed([query])[0])
                semantic = connection.execute(
                    _VECTOR, (vector, *key, candidates)
                ).fetchall()
            else:
                semantic = []
        rankings = [[row["id"] for row in rows] for rows in (lexical, semantic)]
        items: dict[str, dict] = {}
        for scheme, rows in (("lexical", lexical), ("vector", semantic)):
            for rank, row in enumerate(rows, start=1):
                score = row.pop("score")
                item = items.setdefault(row["id"], self._cite(repo, commit, row))
                item[f"{scheme}_rank"] = rank
                item[f"{scheme}_score"] = score
        if mode == "hybrid":
            ordered = reciprocal_rank(rankings)
            return [
                items[identifier] | {"rrf_score": score}
                for identifier, score in list(ordered.items())[:k]
            ]
        return [items[identifier] for identifier in (rankings[0] or rankings[1])[:k]]

    def chunk(self, repo: Repository, commit: str, identifier: str) -> dict | None:
        with self.db.transaction() as connection:
            row = connection.execute(
                f"SELECT {_COLUMNS} FROM chunks c WHERE {_SCOPE} AND c.id = %s",
                (*self._key(repo, commit), identifier),
            ).fetchone()
        return self._cite(repo, commit, row) if row else None

    def path(
        self, repo: Repository, commit: str, path: str, limit: int = 128
    ) -> list[dict]:
        with self.db.transaction() as connection:
            rows = connection.execute(
                f"SELECT {_COLUMNS} FROM chunks c WHERE {_SCOPE} AND c.path = %s ORDER BY c.start_line LIMIT %s",
                (*self._key(repo, commit), path, limit),
            ).fetchall()
        return [self._cite(repo, commit, row) for row in rows]

    def _cite(self, repo: Repository, commit: str, row: dict) -> dict:
        return row | {"repository": repo.id, "commit": commit, "profile": self.profile}


def chunk_id(path: str, line: int, checksum: str) -> str:
    return sha256(json.dumps([path, line, checksum]).encode()).hexdigest()
