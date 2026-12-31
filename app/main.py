"""Versioned HTTP API. All source lookups derive scope from an authenticated credential."""

import asyncio
import hmac
import os
import re
from threading import Lock
from time import monotonic
from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse

from .config import Credential, Settings, Slug
from .github import InvalidDelivery, signed_pull_request
from .jobs import Backpressure, DeliveryConflict
from .review.schema import IndexRequest, ReviewRequest, SearchRequest
from .runtime import Runtime

MAX_BODY = 128 * 1024


class BodyLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in {
            "POST",
            "PUT",
            "PATCH",
            "DELETE",
        }:
            await self.app(scope, receive, send)
            return
        body = bytearray()
        try:
            async with asyncio.timeout(10):
                more = True
                while more:
                    packet = await receive()
                    if packet["type"] == "http.disconnect":
                        return
                    body.extend(packet.get("body", b""))
                    if len(body) > MAX_BODY:
                        await JSONResponse({"detail": "request body too large"}, 413)(
                            scope, receive, send
                        )
                        return
                    more = packet.get("more_body", False)
        except TimeoutError:
            await JSONResponse({"detail": "request body timeout"}, 408)(
                scope, receive, send
            )
            return
        buffered = True

        async def read():
            nonlocal buffered
            if buffered:
                buffered = False
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, read, send)


def create_app(runtime: Runtime | None = None):
    runtime = runtime or Runtime.build(Settings.from_env())
    settings = runtime.settings
    expose_docs = settings.environment == "local"
    app = FastAPI(
        title="CodeSentinel AI",
        version="0.1.0",
        docs_url="/docs" if expose_docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if expose_docs else None,
    )
    app.add_middleware(BodyLimit)
    lock = Lock()
    calls: dict[bytes, tuple[int, int]] = {}
    search_count = 0
    search_seconds = 0.0

    @app.exception_handler(RequestValidationError)
    async def invalid(_request, _error):
        return JSONResponse({"detail": "invalid request"}, 422)

    @app.exception_handler(psycopg.Error)
    async def database_unavailable(_request, _error):
        return JSONResponse({"detail": "database temporarily unavailable"}, 503)

    @app.exception_handler(Backpressure)
    async def backpressure(_request, _error):
        return JSONResponse(
            {"detail": "request limit reached"}, 429, headers={"Retry-After": "60"}
        )

    def authenticate(authorization: Annotated[str, Header()] = "") -> Credential:
        scheme, _, token = authorization.partition(" ")
        if (
            scheme.lower() != "bearer"
            or not 32 <= len(token) <= 256
            or not token.isascii()
        ):
            raise HTTPException(
                401, "authentication required", headers={"WWW-Authenticate": "Bearer"}
            )
        supplied = token.encode()
        principal = None
        for credential in settings.credentials:
            secret = credential.token.get_secret_value().encode()
            if hmac.compare_digest(supplied, secret):
                principal = credential
        if principal is None:
            raise HTTPException(
                401, "authentication required", headers={"WWW-Authenticate": "Bearer"}
            )
        minute = int(monotonic() // 60)
        with lock:
            window, count = calls.get(supplied, (minute, 0))
            count = count if window == minute else 0
            if count >= 120:
                raise Backpressure("API credential rate limit")
            calls[supplied] = (minute, count + 1)
        return principal

    def authorized(repository_id: str, credential: Credential):
        if (
            repository_id not in credential.repositories
            or repository_id not in settings.repositories
        ):
            raise HTTPException(404, "repository unavailable")
        return settings.repositories[repository_id]

    @app.get("/health/live")
    def live():
        return {"status": "live"}

    @app.get("/health/ready")
    def ready():
        runtime.db.ready()
        result = {"status": "ready", "embedding_profile": runtime.index.profile}
        revision = os.getenv("CODESENTINEL_SOURCE_REVISION", "")
        if re.fullmatch(r"[a-f0-9]{40}", revision):
            result["source_revision"] = revision
        return result

    @app.post("/v1/repositories/{repository_id}/index", status_code=202)
    def submit_index(
        repository_id: Slug, body: IndexRequest, credential=Depends(authenticate)
    ):
        repo = authorized(repository_id, credential)
        job = runtime.queue.enqueue(repo.scope, "index", body.model_dump())
        return {"job_id": job}

    @app.post("/v1/repositories/{repository_id}/reviews", status_code=202)
    def submit_review(
        repository_id: Slug, body: ReviewRequest, credential=Depends(authenticate)
    ):
        repo = authorized(repository_id, credential)
        job = runtime.queue.enqueue(repo.scope, "review", body.model_dump())
        return {"job_id": job}

    @app.get("/v1/reviews/{job_id}")
    def review_status(job_id: UUID, credential=Depends(authenticate)):
        mapping = {
            settings.repositories[key].scope: key for key in credential.repositories
        }
        job = runtime.queue.get(list(mapping), job_id)
        if job is None:
            raise HTTPException(404, "job unavailable")
        scope = job.pop("scope")
        return job | {"repository": mapping[scope]}

    @app.get("/v1/repositories/{repository_id}/reviews")
    def history(
        repository_id: Slug,
        limit: Annotated[int, Query(ge=1, le=50)] = 20,
        before: UUID | None = None,
        credential=Depends(authenticate),
    ):
        repo = authorized(repository_id, credential)
        rows = runtime.queue.history(repo.scope, limit + 1, before)
        items = [
            {
                key: item[key]
                for key in ("id", "state", "created_at", "finished_at", "failure")
            }
            for item in rows[:limit]
        ]
        return {
            "items": items,
            "next_before": items[-1]["id"] if len(rows) > limit else None,
        }

    @app.post("/v1/repositories/{repository_id}/search")
    def search(
        repository_id: Slug, body: SearchRequest, credential=Depends(authenticate)
    ):
        nonlocal search_count, search_seconds
        repo = authorized(repository_id, credential)
        started = monotonic()
        try:
            rows = runtime.index.search(
                repo, body.commit, body.query, body.k, body.mode
            )
        except ValueError as exc:
            raise HTTPException(422, "invalid search") from exc
        with lock:
            search_count += 1
            search_seconds += monotonic() - started
        return {
            "commit": body.commit,
            "mode": body.mode,
            "profile": runtime.index.profile,
            "results": rows,
        }

    @app.post("/v1/github/webhooks", status_code=202)
    async def webhook(request: Request):
        from starlette.concurrency import run_in_threadpool

        try:
            verified = signed_pull_request(
                settings,
                await request.body(),
                request.headers.get("x-hub-signature-256", ""),
                request.headers.get("x-github-event", ""),
                request.headers.get("x-github-delivery", ""),
            )
        except InvalidDelivery as exc:
            raise HTTPException(403, "webhook rejected") from exc
        if verified is None:
            return Response(status_code=204)
        repo, review_request, delivery, checksum = verified
        try:
            job = await run_in_threadpool(
                runtime.queue.enqueue,
                repo.scope,
                "review",
                review_request.model_dump(),
                delivery=delivery,
                checksum=checksum,
            )
        except DeliveryConflict as exc:
            raise HTTPException(409, "delivery conflict") from exc
        return {"job_id": job}

    @app.get("/metrics", response_class=PlainTextResponse)
    def metrics(credential=Depends(authenticate)):
        if not credential.metrics:
            raise HTTPException(404, "metrics unavailable")
        with runtime.db.transaction() as connection:
            rows = connection.execute(
                "SELECT state, count(*) AS count FROM jobs GROUP BY state"
            ).fetchall()
            aggregate = connection.execute("""
                SELECT coalesce(extract(epoch FROM max(now() - created_at)
                           FILTER (WHERE state IN ('queued', 'retry_wait'))), 0) AS age,
                       count(*) FILTER (WHERE attempt > 1) AS retries,
                       coalesce(sum(extract(epoch FROM finished_at - started_at))
                           FILTER (WHERE finished_at IS NOT NULL), 0) AS duration
                FROM jobs
            """).fetchone()
            usage = connection.execute("""
                SELECT count(*) AS requests, coalesce(sum(actual_tokens), 0) AS tokens,
                       count(*) FILTER (WHERE actual_tokens IS NULL) AS unknown
                FROM usage_reservations
            """).fetchone()
        with lock:
            lines = [
                f'codesentinel_jobs{{state="{row["state"]}"}} {row["count"]}'
                for row in rows
            ] + [
                f"codesentinel_oldest_queued_seconds {aggregate['age']}",
                f"codesentinel_jobs_retried {aggregate['retries']}",
                f"codesentinel_job_duration_seconds_sum {aggregate['duration']}",
                f"codesentinel_provider_requests {usage['requests']}",
                f"codesentinel_provider_observed_tokens {usage['tokens']}",
                f"codesentinel_provider_unknown_usage {usage['unknown']}",
                f"codesentinel_search_requests_total {search_count}",
                f"codesentinel_search_duration_seconds_sum {search_seconds:.6f}",
            ]
        return PlainTextResponse(
            "\n".join(lines) + "\n", media_type="text/plain; version=0.0.4"
        )

    return app
