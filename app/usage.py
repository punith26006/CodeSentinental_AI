"""Persist conservative provider reservations before each paid-capable call."""

from uuid import UUID, uuid4

from app.db import Database
from app.jobs import Backpressure, Claim

MAX_REQUEST_TOKENS = 8_192


class UsageLedger:
    def __init__(self, db: Database):
        self.db = db

    def reserve(self, claim: Claim, tokens: int) -> UUID:
        if not 0 < tokens <= MAX_REQUEST_TOKENS:
            raise Backpressure("request token budget exceeded")
        with self.db.transaction() as connection:
            connection.execute("SELECT pg_advisory_xact_lock(894821325)")
            lease = connection.execute(
                """
                SELECT 1 FROM jobs
                WHERE id = %s AND scope = %s AND lease = %s AND state = 'running' AND lease_until > now()
                """,
                (claim.id, claim.scope, claim.lease),
            ).fetchone()
            if not lease:
                raise Backpressure("worker lease is unavailable")
            usage = connection.execute(
                """
                SELECT count(*) AS requests, coalesce(sum(coalesce(actual_tokens, reserved_tokens)), 0) AS tokens,
                       count(*) FILTER (WHERE scope = %s) AS repo_requests,
                       coalesce(sum(coalesce(actual_tokens, reserved_tokens)) FILTER (WHERE scope = %s), 0)
                           AS repo_tokens,
                       count(*) FILTER (WHERE job_id = %s) AS job_requests
                FROM usage_reservations
                WHERE created_at >= now() - interval '1 hour' OR job_id = %s
                """,
                (claim.scope, claim.scope, claim.id, claim.id),
            ).fetchone()
            if (
                usage["requests"] >= 24
                or usage["repo_requests"] >= 12
                or usage["job_requests"] >= 4
                or usage["tokens"] + tokens > 80_000
                or usage["repo_tokens"] + tokens > 32_768
            ):
                raise Backpressure("provider usage window exhausted")
            identifier = uuid4()
            connection.execute(
                "INSERT INTO usage_reservations (id, scope, job_id, reserved_tokens) VALUES (%s, %s, %s, %s)",
                (identifier, claim.scope, claim.id, tokens),
            )
            return identifier

    def reconcile(self, scope: str, identifier: UUID, actual: int | None) -> None:
        if actual is not None and actual >= 0:
            with self.db.transaction() as connection:
                connection.execute(
                    "UPDATE usage_reservations SET actual_tokens = %s WHERE scope = %s AND id = %s",
                    (actual, scope, identifier),
                )
