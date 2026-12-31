"""Process configured repositories without exposing a network listener."""

import argparse
import json
import logging
import signal
from dataclasses import asdict
from threading import Event, Thread

import psycopg

from .config import Settings
from .github import GitHubApp, GitHubUnavailable, StalePullRequest
from .indexing.snapshot import SnapshotError
from .jobs import Backpressure, Claim
from .review.providers import (
    FixtureProvider,
    GeminiProvider,
    ProviderError,
    ProviderUnavailable,
)
from .review.schema import IndexRequest, ReviewRequest
from .review.workflow import review
from .runtime import Runtime
from .storage import LocalStorage

_LOG = logging.getLogger("codesentinel.worker")


def _record(event: str, claim: Claim | None = None, **fields) -> None:
    if claim:
        fields = fields | {
            "job_id": str(claim.id),
            "kind": claim.kind,
            "attempt": claim.attempt,
        }
    _LOG.info("%s", json.dumps({"event": event} | fields, separators=(",", ":")))


def _heartbeat(runtime: Runtime, claim: Claim, stopped: Event) -> None:
    while not stopped.wait(10):
        try:
            if not runtime.queue.heartbeat(claim):
                _record("lease_lost", claim)
                return
        except psycopg.Error:
            _record("heartbeat_unavailable", claim)


def run_one(runtime: Runtime) -> bool:
    settings = runtime.settings
    repositories = {repo.scope: repo for repo in settings.repositories.values()}
    claim = runtime.queue.claim(list(repositories))
    if claim is None:
        return False
    repo = repositories[claim.scope]
    stopped = Event()
    heartbeat = Thread(target=_heartbeat, args=(runtime, claim, stopped), daemon=True)
    heartbeat.start()
    _record("claimed", claim)
    try:
        if claim.kind == "index":
            request = IndexRequest.model_validate(claim.payload)
            result = {
                "commit": request.commit,
                "repository": repo.id,
                "profile": runtime.index.profile,
                "stats": asdict(runtime.index.publish(repo, request.commit)),
            }
        else:
            request = ReviewRequest.model_validate(claim.payload)
            if settings.github_live_fetch and request.pull_request is not None:
                with GitHubApp(settings, repo) as github:
                    github.verify_current(request)
            if settings.live_model and repo.allow_live_model:
                provider = GeminiProvider(settings, repo, claim, runtime.usage)
                try:
                    result = review(runtime.index, provider, repo, claim.id, request)
                finally:
                    provider.close()
            else:
                result = review(
                    runtime.index, FixtureProvider(), repo, claim.id, request
                )
            if settings.storage_root:
                archive = LocalStorage(settings.storage_root)
                result["artifact_id"] = archive.put(
                    repo.scope, json.dumps(result, sort_keys=True).encode()
                )
        finished = runtime.queue.finish(claim, result)
        _record("finished" if finished else "lease_lost", claim)
    except (
        ProviderUnavailable,
        GitHubUnavailable,
        psycopg.OperationalError,
        psycopg.errors.QueryCanceled,
    ):
        runtime.queue.fail(claim, "dependency_unavailable", retryable=True)
        _record("dependency_unavailable", claim)
    except Backpressure:
        runtime.queue.fail(claim, "usage_limit", retryable=False)
        _record("usage_limit", claim)
    except StalePullRequest:
        runtime.queue.fail(claim, "stale_pull_request", retryable=False)
        _record("stale_pull_request", claim)
    except SnapshotError:
        runtime.queue.fail(claim, "snapshot_invalid", retryable=False)
        _record("snapshot_invalid", claim)
    except (ProviderError, ValueError, ImportError, OSError):
        runtime.queue.fail(claim, "processing_rejected", retryable=False)
        _record("processing_rejected", claim)
    except Exception as exc:
        runtime.queue.fail(claim, "internal_error", retryable=False)
        _record("internal_error", claim, error_type=type(exc).__name__)
    finally:
        stopped.set()
        heartbeat.join(timeout=6)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--once", action="store_true", help="process one available job and exit"
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    runtime = Runtime.build(Settings.from_env())
    if args.once:
        run_one(runtime)
        return
    stop = Event()
    for hook in (signal.SIGINT, signal.SIGTERM):
        signal.signal(hook, lambda *_: stop.set())
    while not stop.is_set():
        try:
            if not run_one(runtime):
                stop.wait(0.7)
        except psycopg.Error:
            _record("database_unavailable")
            stop.wait(3)


if __name__ == "__main__":
    main()
