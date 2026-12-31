"""Durable PostgreSQL jobs with transactional claims and lease fencing."""

import json
from dataclasses import dataclass
from hashlib import sha256
from typing import Literal
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from .db import Database

_MAX_ATTEMPTS = 3
_LEASE_SECONDS = 45
_ACTIVE = ("queued", "running", "retry_wait")
_VIEW = "id, kind, state, attempt, created_at, started_at, finished_at, failure, result"
JobKind = Literal["index", "review"]


class Backpressure(ValueError):
    """A rate or queue limit was reached."""


class DeliveryConflict(ValueError):
    """A delivery identifier was reused with different content."""


@dataclass(frozen=True)
class Claim:
    id: UUID
    scope: str
    kind: JobKind
    payload: dict
    attempt: int
    lease: UUID


class Queue:
    def __init__(self, db: Database, pipeline: str):
        self.db = db
        self.pipeline = pipeline

    def enqueue(
        self,
        scope: str,
        kind: JobKind,
        payload: dict,
        *,
        delivery: UUID | None = None,
        checksum: str | None = None,
    ) -> UUID:
        if (delivery is None) != (checksum is None):
            raise ValueError("delivery ID and checksum must be provided together")
        logical = sha256(
            json.dumps([kind, self.pipeline, payload], sort_keys=True).encode()
        ).hexdigest()
        with self.db.transaction() as connection:
            connection.execute("SELECT pg_advisory_xact_lock(894821324)")
            if delivery:
                previous = connection.execute(
                    "SELECT scope, job_id, payload_checksum FROM deliveries WHERE id = %s",
                    (delivery,),
                ).fetchone()
                if previous:
                    if (
                        previous["scope"] != scope
                        or previous["payload_checksum"] != checksum
                    ):
                        raise DeliveryConflict("delivery conflict")
                    return previous["job_id"]
            existing = connection.execute(
                "SELECT id FROM jobs WHERE scope = %s AND logical_key = %s",
                (scope, logical),
            ).fetchone()
            if existing:
                job = existing["id"]
            else:
                counts = connection.execute(
                    """
                    SELECT count(*) FILTER (WHERE state = ANY(%s)) AS active,
                           count(*) FILTER (WHERE scope = %s AND state = ANY(%s)) AS repo_active,
                           count(*) FILTER (WHERE created_at >= now() - interval '1 hour') AS recent,
                           count(*) FILTER (WHERE scope = %s AND created_at >= now() - interval '1 hour') AS repo_recent
                    FROM jobs WHERE state = ANY(%s) OR created_at >= now() - interval '1 hour'
                    """,
                    (list(_ACTIVE), scope, list(_ACTIVE), scope, list(_ACTIVE)),
                ).fetchone()
                if counts["active"] >= 128 or counts["repo_active"] >= 24:
                    raise Backpressure("queue capacity reached")
                if counts["recent"] >= 240 or counts["repo_recent"] >= 120:
                    raise Backpressure("hourly job limit reached")
                job = uuid4()
                connection.execute(
                    "INSERT INTO jobs (id, scope, logical_key, kind, payload) VALUES (%s, %s, %s, %s, %s)",
                    (job, scope, logical, kind, Jsonb(payload)),
                )
            if delivery:
                count = connection.execute(
                    "SELECT count(*) AS n FROM deliveries WHERE scope = %s AND job_id = %s",
                    (scope, job),
                ).fetchone()["n"]
                if count >= 100:
                    raise Backpressure("delivery limit for this job reached")
                connection.execute(
                    "INSERT INTO deliveries (id, scope, job_id, payload_checksum) VALUES (%s, %s, %s, %s)",
                    (delivery, scope, job, checksum),
                )
            return job

    def claim(self, scopes: list[str]) -> Claim | None:
        with self.db.transaction() as connection:
            connection.execute(
                """
                UPDATE jobs SET state = 'failed', finished_at = now(), failure = 'lease_exhausted',
                                lease = NULL, lease_until = NULL
                WHERE id IN (
                    SELECT id FROM jobs
                    WHERE state = 'running' AND lease_until <= now() AND attempt >= %s
                    FOR UPDATE SKIP LOCKED
                )
                """,
                (_MAX_ATTEMPTS,),
            )
            row = connection.execute(
                """
                WITH next_job AS (
                    SELECT id FROM jobs
                    WHERE scope = ANY(%s) AND attempt < %s AND (
                        (state IN ('queued', 'retry_wait') AND next_at <= now())
                        OR (state = 'running' AND lease_until <= now())
                    )
                    ORDER BY next_at, created_at, id
                    FOR UPDATE SKIP LOCKED LIMIT 1
                )
                UPDATE jobs SET state = 'running', attempt = attempt + 1, lease = %s,
                                lease_until = now() + make_interval(secs => %s),
                                started_at = COALESCE(started_at, now()), failure = NULL
                FROM next_job WHERE jobs.id = next_job.id
                RETURNING jobs.id, scope, kind, payload, attempt, lease
                """,
                (scopes, _MAX_ATTEMPTS, uuid4(), _LEASE_SECONDS),
            ).fetchone()
        return Claim(**row) if row else None

    def heartbeat(self, claim: Claim) -> bool:
        with self.db.transaction() as connection:
            cursor = connection.execute(
                """
                UPDATE jobs SET lease_until = now() + make_interval(secs => %s)
                WHERE id = %s AND scope = %s AND state = 'running' AND lease = %s AND lease_until > now()
                """,
                (_LEASE_SECONDS, claim.id, claim.scope, claim.lease),
            )
            return cursor.rowcount == 1

    def finish(self, claim: Claim, report: dict) -> bool:
        with self.db.transaction() as connection:
            cursor = connection.execute(
                """
                UPDATE jobs SET state = 'succeeded', result = %s, finished_at = now(),
                                lease = NULL, lease_until = NULL
                WHERE id = %s AND scope = %s AND state = 'running' AND lease = %s AND lease_until > now()
                """,
                (Jsonb(report), claim.id, claim.scope, claim.lease),
            )
            return cursor.rowcount == 1

    def fail(self, claim: Claim, code: str, *, retryable: bool) -> bool:
        retry = retryable and claim.attempt < _MAX_ATTEMPTS
        with self.db.transaction() as connection:
            cursor = connection.execute(
                """
                UPDATE jobs SET state = %s, failure = %s, next_at = now() + make_interval(secs => %s),
                                finished_at = CASE WHEN %s THEN NULL ELSE now() END,
                                lease = NULL, lease_until = NULL
                WHERE id = %s AND scope = %s AND state = 'running' AND lease = %s AND lease_until > now()
                """,
                (
                    "retry_wait" if retry else "failed",
                    code,
                    2**claim.attempt,
                    retry,
                    claim.id,
                    claim.scope,
                    claim.lease,
                ),
            )
            return cursor.rowcount == 1

    def get(self, authorized_scopes: list[str], job_id: UUID) -> dict | None:
        with self.db.transaction() as connection:
            return connection.execute(
                f"SELECT {_VIEW}, scope FROM jobs WHERE scope = ANY(%s) AND id = %s",
                (authorized_scopes, job_id),
            ).fetchone()

    def history(self, scope: str, limit: int, before: UUID | None) -> list[dict]:
        with self.db.transaction() as connection:
            return connection.execute(
                f"""
                SELECT {_VIEW} FROM jobs
                WHERE scope = %s AND kind = 'review' AND (
                    %s::uuid IS NULL OR (created_at, id) < (
                        SELECT created_at, id FROM jobs WHERE scope = %s AND kind = 'review' AND id = %s
                    )
                )
                ORDER BY created_at DESC, id DESC LIMIT %s
                """,
                (scope, before, scope, before, limit),
            ).fetchall()
