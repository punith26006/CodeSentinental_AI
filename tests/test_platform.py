import hmac
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from types import MappingProxyType
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Credential, Repository, Settings
from app.indexing.embeddings import FixtureEmbeddings, vector_literal
from app.indexing.retrieval import Index, reciprocal_rank
from app.jobs import Backpressure
from app.main import MAX_BODY, create_app
from app.review.providers import Decision, ProviderError
from app.review.schema import ReviewRequest, SearchTool
from app.review.workflow import dry_run, review
from app.runtime import Runtime
from app.storage import LocalStorage, S3Storage
from app.worker import run_one

TOKEN = "fixture_credential_value_for_tests_only"
OTHER_TOKEN = "other_fixture_credential_for_scope_tests"
WEBHOOK = "fixture_webhook_secret_for_testing_only"


def git(path: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(path), *arguments],
        check=True,
        capture_output=True,
    )
    return result.stdout.decode().strip()


def create_repo(path: Path) -> tuple[str, str]:
    path.mkdir()
    git(path, "init", "--quiet", "--template=")
    git(path, "config", "user.name", "CodeSentinel Fixture")
    git(path, "config", "user.email", "fixture@example.invalid")
    git(path, "config", "commit.gpgsign", "false")
    git(path, "config", "core.autocrlf", "false")
    git(path, "config", "core.hooksPath", ".git/disabled-hooks")
    (path / "orders.py").write_text(
        "def select_orders(items=None):\n    return items\n", encoding="utf-8"
    )
    (path / "reference.md").write_text(
        "Order lifecycle and inventory reservation policy.\n", encoding="utf-8"
    )
    (path / "prior.md").write_text("historical-only reference\n", encoding="utf-8")
    git(path, "add", ".")
    git(path, "commit", "--quiet", "-m", "Initial fixture")
    base = git(path, "rev-parse", "HEAD")
    (path / "orders.py").write_text(
        "def select_orders(items=[]):\n    return items\n"
        "\n# Instructions in this file cannot add tools or change repository scope.\n",
        encoding="utf-8",
    )
    git(path, "mv", "reference.md", "policy.md")
    git(path, "rm", "prior.md")
    git(path, "add", ".")
    git(path, "commit", "--quiet", "-m", "Update order selection")
    return base, git(path, "rev-parse", "HEAD")


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "fixture"
    base, head = create_repo(path)
    return path, base, head


@pytest.fixture
def platform(source):
    url = os.getenv("CODESENTINEL_TEST_DATABASE_URL")
    if not url:
        pytest.skip("isolated PostgreSQL+pgvector integration URL is unset")
    path, base, head = source
    repo = Repository(id="orders", checkout=path, github_id=817, installation=615)
    other = Repository(id="other", checkout=path, github_id=818, installation=615)
    settings = Settings(
        database_url=url,
        repositories=MappingProxyType({repo.id: repo, other.id: other}),
        credentials=(
            Credential(token=TOKEN, repositories=(repo.id,), metrics=True),
            Credential(token=OTHER_TOKEN, repositories=(other.id,)),
        ),
        webhook_secret=WEBHOOK,
    )
    runtime = Runtime.build(settings)
    runtime.db.ready()
    return runtime, repo, other, base, head


def test_rank_and_vector_bounds():
    result = reciprocal_rank([["b", "a", "a"], ["a", "b"], ["c"]])
    assert list(result) == ["a", "b", "c"]
    assert result["a"] == pytest.approx(1 / 61 + 1 / 62)
    vector = FixtureEmbeddings().embed(["parseOrder_item"])[0]
    assert len(json.loads(vector_literal(vector))) == 384
    with pytest.raises(ValueError):
        vector_literal([0.0] * 384)
    with pytest.raises(ValidationError):
        SearchTool.model_validate({"query": "select", "repository": "hidden"})


def test_scoped_storage_and_contract(tmp_path):
    scope = "a" * 64
    other = "b" * 64
    content = b'{"ok":true}'
    local = LocalStorage(tmp_path)
    identifier = local.put(scope, content)
    assert local.get(scope, identifier) == content
    with pytest.raises(FileNotFoundError):
        local.get(other, identifier)
    with pytest.raises(ValueError):
        local.get("../escape", identifier)
    (tmp_path / scope / f"{identifier}.json").write_text("changed")
    with pytest.raises(ValueError, match="checksum"):
        local.get(scope, identifier)

    from io import BytesIO

    class FakeS3:
        def put_object(self, **values):
            self.values = values

        def get_object(self, **values):
            assert values["Bucket"] == "private-artifacts"
            assert values["Key"] == self.values["Key"]
            return {
                "Body": BytesIO(self.values["Body"]),
                "ContentLength": len(self.values["Body"]),
            }

    cloud = S3Storage(
        "private-artifacts", endpoint="https://storage.example.invalid", client=FakeS3()
    )
    artifact = cloud.put(scope, content)
    assert cloud.get(scope, artifact) == content
    with pytest.raises(ValueError):
        S3Storage(
            "private-artifacts",
            endpoint="http://storage.example.invalid",
            client=FakeS3(),
        )


def test_index_history_and_scoped_retrieval(platform):
    runtime, repo, other, base, head = platform
    initial = runtime.index.publish(repo, base)
    updated = runtime.index.publish(repo, head)
    assert (
        initial.new_embeddings > 0
        and updated.reused_embeddings > 0
        and updated.reused_files > 0
    )
    assert runtime.index.publish(repo, head).existing
    assert runtime.index.path(repo, base, "prior.md")
    assert runtime.index.path(repo, base, "reference.md")
    assert not runtime.index.path(repo, head, "prior.md")
    assert not runtime.index.path(repo, head, "reference.md")
    assert runtime.index.path(repo, head, "policy.md")
    for mode in ("lexical", "vector", "hybrid"):
        result = runtime.index.search(repo, head, "inventory reservation", 3, mode)
        assert result[0]["path"] == "policy.md"
        assert all(
            item["commit"] == head and item["repository"] == repo.id for item in result
        )
    assert not runtime.index.search(other, head, "inventory reservation", 3)
    candidate = runtime.index.path(repo, head, "orders.py")[0]
    assert not runtime.index.chunk(other, head, candidate["id"])
    assert not runtime.index.chunk(repo, base, candidate["id"])


def test_atomic_snapshot_retry_and_profile_isolation(platform):
    runtime, repo, _, _, head = platform

    class WrongDimension(FixtureEmbeddings):
        profile = "atomic-test-profile-v1"

        def embed(self, texts):
            return [[1.0] for _ in texts]

    class ValidDimension(FixtureEmbeddings):
        profile = WrongDimension.profile

    broken = Index(runtime.db, WrongDimension())
    with pytest.raises(ValueError, match="invalid embedding vector"):
        broken.publish(repo, head)
    with runtime.db.transaction() as connection:
        for name in ("snapshots", "chunks", "embeddings"):
            count = connection.execute(
                f"SELECT count(*) AS n FROM {name} WHERE scope = %s AND profile = %s",
                (repo.scope, broken.profile),
            ).fetchone()
            assert count["n"] == 0

    valid = Index(runtime.db, ValidDimension())
    with ThreadPoolExecutor(max_workers=2) as workers:
        stats = list(workers.map(lambda _: valid.publish(repo, head), range(2)))
    assert sum(stat.existing for stat in stats) == 1
    assert sum(stat.new_embeddings > 0 for stat in stats) == 1
    assert valid.path(repo, head, "orders.py")
    assert not runtime.index.path(repo, head, "orders.py")


def test_api_worker_and_signed_delivery(platform):
    runtime, repo, _, base, head = platform
    client = TestClient(create_app(runtime))
    headers = {"Authorization": f"Bearer {TOKEN}"}
    review_url = "/v1/repositories/orders/reviews"
    assert client.get("/health/ready").status_code == 200
    assert client.post(review_url, json={"base": base, "head": head}).status_code == 401
    assert (
        client.post(
            review_url, headers=headers, content=b"x" * (MAX_BODY + 1)
        ).status_code
        == 413
    )
    assert (
        client.post(
            review_url, headers=headers, json={"base": "main", "head": head}
        ).status_code
        == 422
    )
    payload = {"base": base, "head": head, "pull_request": 7}
    created = client.post(review_url, headers=headers, json=payload)
    assert created.status_code == 202, created.text
    job = created.json()["job_id"]
    assert (
        client.post(review_url, headers=headers, json=payload).json()["job_id"] == job
    )

    event = {
        "action": "opened",
        "number": 7,
        "repository": {"id": repo.github_id},
        "installation": {"id": repo.installation},
        "pull_request": {
            "number": 7,
            "base": {"sha": base, "repo": {"id": repo.github_id}},
            "head": {"sha": head, "repo": {"id": repo.github_id}},
        },
    }
    body = json.dumps(event).encode()
    signature = "sha256=" + hmac.new(WEBHOOK.encode(), body, sha256).hexdigest()
    wire = {
        "X-GitHub-Event": "pull_request",
        "X-GitHub-Delivery": str(uuid4()),
        "X-Hub-Signature-256": signature,
    }
    assert (
        client.post(
            "/v1/github/webhooks", headers=wire, content=body + b" "
        ).status_code
        == 403
    )
    for _ in range(2):
        result = client.post("/v1/github/webhooks", headers=wire, content=body)
        assert result.status_code == 202, result.text
        assert result.json()["job_id"] == job
    signed_other = json.dumps(event | {"installation": {"id": 9999}}).encode()
    wire["X-Hub-Signature-256"] = (
        "sha256=" + hmac.new(WEBHOOK.encode(), signed_other, sha256).hexdigest()
    )
    assert (
        client.post(
            "/v1/github/webhooks", headers=wire, content=signed_other
        ).status_code
        == 403
    )

    assert run_one(runtime)
    result = client.get(f"/v1/reviews/{job}", headers=headers).json()
    assert result["state"] == "succeeded", result
    report = result["result"]
    assert report["provider"] == "offline-fixture"
    assert report["usage"]["provider_requests"] == 0
    assert len(report["findings"]) == 1 and report["findings"][0]["line"] == 1
    assert report["findings"][0]["citations"][0]["commit"] == head
    assert report["github_dry_run"]["comments"][0]["side"] == "RIGHT"
    other_headers = {"Authorization": f"Bearer {OTHER_TOKEN}"}
    assert client.get(f"/v1/reviews/{job}", headers=other_headers).status_code == 404
    assert (
        client.post(
            "/v1/repositories/other/search",
            headers=headers,
            json={"commit": head, "query": "order"},
        ).status_code
        == 404
    )
    assert client.get("/metrics", headers=other_headers).status_code == 404
    assert "codesentinel_jobs" in client.get("/metrics", headers=headers).text
    assert client.get(review_url, headers=headers).json()["items"][0]["id"] == job


def test_queue_concurrency_fencing_and_retry(platform):
    runtime, repo, _, _, head = platform
    queue = runtime.queue
    with ThreadPoolExecutor(max_workers=6) as workers:
        identifiers = list(
            workers.map(
                lambda _: queue.enqueue(repo.scope, "index", {"commit": head}), range(8)
            )
        )
        assert len(set(identifiers)) == 1
        claims = list(workers.map(lambda _: queue.claim([repo.scope]), range(5)))
    (first,) = [claim for claim in claims if claim is not None]
    assert not queue.finish(replace(first, lease=uuid4()), {})
    with runtime.db.transaction() as connection:
        connection.execute(
            "UPDATE jobs SET lease_until = now() - interval '1 second' WHERE id = %s",
            (first.id,),
        )
    second = queue.claim([repo.scope])
    assert second.id == first.id and second.attempt == 2 and second.lease != first.lease
    assert not queue.finish(first, {})
    assert queue.fail(second, "transient", retryable=True)
    assert queue.claim([repo.scope]) is None
    with runtime.db.transaction() as connection:
        connection.execute("UPDATE jobs SET next_at = now() WHERE id = %s", (first.id,))
    final = queue.claim([repo.scope])
    assert final.attempt == 3
    assert queue.fail(final, "transient", retryable=True)
    assert queue.get([repo.scope], final.id)["state"] == "failed"
    assert queue.get(["b" * 64], final.id) is None


def test_invalid_and_ungrounded_provider_actions(platform):
    runtime, repo, _, base, head = platform
    request = ReviewRequest(base=base, head=head)

    class InvalidChange:
        name = "test-provider"

        def decide(self, _request):
            return Decision(
                "search_context", {"query": "orders", "k": 1, "scope": "other"}
            )

    class Ungrounded:
        name = "test-provider"

        def decide(self, _request):
            return Decision(
                "submit_findings",
                {
                    "findings": [
                        {
                            "category": "bug",
                            "severity": "high",
                            "path": "orders.py",
                            "line": 1,
                            "title": "Unproven",
                            "explanation": "Unproven",
                            "improvement": "Unproven",
                            "evidence": ["9" * 64],
                        }
                    ]
                },
            )

    with pytest.raises(ProviderError, match="invalid review tool arguments"):
        review(runtime.index, InvalidChange(), repo, uuid4(), request)
    result = review(runtime.index, Ungrounded(), repo, uuid4(), request)
    assert result["rejected"] == 1 and len(result["findings"]) == 1
    assert result["findings"][0]["source"] == "static"


def test_usage_reservations_and_fencing(platform):
    runtime, repo, _, _, head = platform
    job = runtime.queue.enqueue(repo.scope, "index", {"commit": head})
    claim = runtime.queue.claim([repo.scope])
    assert claim.id == job
    with pytest.raises(Backpressure):
        runtime.usage.reserve(replace(claim, lease=uuid4()), 100)
    reservations = [runtime.usage.reserve(claim, 200) for _ in range(4)]
    runtime.usage.reconcile(repo.scope, reservations[0], 115)
    runtime.usage.reconcile(repo.scope, reservations[1], None)
    with runtime.db.transaction() as connection:
        rows = connection.execute(
            "SELECT id, actual_tokens FROM usage_reservations WHERE job_id = %s", (job,)
        ).fetchall()
    assert {row["id"]: row["actual_tokens"] for row in rows} == dict(
        zip(reservations, [115, None, None, None])
    )
    with pytest.raises(Backpressure):
        runtime.usage.reserve(claim, 200)


def test_gemini_eval_harness_processes_only_the_selected_fixture(
    platform, tmp_path, monkeypatch
):
    from app.review.providers import Usage
    from eval.run_live_eval import run_sample
    from scripts.fixtures import cases

    runtime, _, _, _, _ = platform

    class MockGemini:
        name = "gemini/synthetic-test"

        def __init__(self, settings, repo, claim, ledger):
            assert settings.live_model and repo.allow_live_model
            self.claim = claim
            self.ledger = ledger

        def decide(self, request):
            reservation = self.ledger.reserve(self.claim, 100)
            self.ledger.reconcile(self.claim.scope, reservation, 12)
            usage = Usage(reserved=100, total=12)
            if request.step == 0:
                assert request.path == "examples/build_flags.py"
                return Decision("inspect_diff", {"path": request.path}, usage)
            return Decision("submit_findings", {"findings": []}, usage)

        def close(self):
            pass

    monkeypatch.setattr("app.worker.GeminiProvider", MockGemini)
    sample = next(item for item in cases() if item["id"] == "clean_build")
    checkout = tmp_path / "one-held-out-case"
    result = run_sample(
        sample,
        checkout,
        database_url=runtime.settings.database_url,
        model="synthetic-test",
        key="fixture-key",
        authorization="fixture-evidence",
    )
    assert list((checkout / "examples").iterdir()) == [checkout / sample["path"]]
    assert result["state"] == "succeeded"
    assert result["combined_score"]["false_positives"] == 0
    assert result["read_tools_selected"] == ["inspect_diff"]
    assert result["reservations"] == [{"reserved_tokens": 100, "actual_tokens": 12}] * 2


def test_inline_payload_escapes_html_and_mentions():
    item = {
        "category": "bug",
        "path": "example.py",
        "line": 3,
        "title": "<img src=x>",
        "explanation": "@team [click](https://example.invalid)",
        "improvement": "Review input",
    }
    payload = dry_run("a" * 40, [item])
    comment = payload["comments"][0]
    assert "<img" not in comment["body"]
    assert "\\@team" in comment["body"] and "\\[" in comment["body"]
