"""Exercise the separate API and worker with the seeded original Git fixture."""

import argparse
import hmac
import json
import re
from hashlib import sha256
from pathlib import Path
from time import monotonic, sleep
from urllib.parse import urlsplit
from uuid import uuid4

import httpx


def _validate_origin(url: str, production_revision: str | None) -> None:
    parts = urlsplit(url)
    if (
        parts.scheme not in {"http", "https"}
        or not parts.hostname
        or parts.username is not None
        or parts.password is not None
        or parts.query
        or parts.fragment
        or parts.path not in {"", "/"}
    ):
        raise ValueError(
            "smoke URL must be an origin without user info, path, or query"
        )
    loopback = parts.hostname in {"127.0.0.1", "::1", "localhost"}
    if production_revision is not None:
        if not re.fullmatch(r"[0-9a-f]{40}", production_revision):
            raise ValueError(
                "production smoke requires the full expected release commit"
            )
        if loopback or parts.scheme != "https":
            raise ValueError("production smoke requires a non-loopback HTTPS origin")
    elif not loopback:
        raise ValueError("use production mode for a non-loopback smoke target")


def _wait(client, job, expected="succeeded"):
    deadline = monotonic() + 90
    while monotonic() < deadline:
        response = client.get(f"/v1/reviews/{job}")
        response.raise_for_status()
        state = response.json()
        if state["state"] in {"succeeded", "failed"}:
            assert state["state"] == expected, state
            return state["result"]
        sleep(0.4)
    raise RuntimeError("fixture job did not finish")


def _signed_fixture_replay(client, config, job):
    event = {
        "action": "opened",
        "number": 7,
        "repository": {"id": 701},
        "installation": {"id": 801},
        "pull_request": {
            "number": 7,
            "base": {"sha": config["base"], "repo": {"id": 701}},
            "head": {"sha": config["head"], "repo": {"id": 701}},
        },
    }
    wire = json.dumps(event).encode()
    signature = (
        "sha256="
        + hmac.new(config["webhook_secret"].encode(), wire, sha256).hexdigest()
    )
    headers = {
        "X-GitHub-Event": "pull_request",
        "X-GitHub-Delivery": str(uuid4()),
        "X-Hub-Signature-256": signature,
    }
    for _ in range(2):
        delivery = client.post("/v1/github/webhooks", headers=headers, content=wire)
        delivery.raise_for_status()
        assert delivery.json()["job_id"] == job
    tampered = client.post("/v1/github/webhooks", headers=headers, content=wire + b"\n")
    assert tampered.status_code == 403
    return tampered.status_code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path(".local/demo.json"))
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--production-revision",
        help="full expected source commit for a public HTTPS deployment",
    )
    args = parser.parse_args()
    if not __debug__:
        parser.error("the smoke test must run with assertions enabled")
    config = json.loads(args.manifest.read_text(encoding="utf-8"))
    try:
        _validate_origin(config["url"], args.production_revision)
    except ValueError as exc:
        parser.error(str(exc))
    start = monotonic()
    with httpx.Client(
        base_url=config["url"],
        headers={"Authorization": f"Bearer {config['api_token']}"},
        timeout=10,
        trust_env=False,
    ) as client:
        assert client.get("/health/live").is_success
        ready = client.get("/health/ready")
        ready.raise_for_status()
        revision = ready.json().get("source_revision")
        if args.production_revision:
            assert revision == args.production_revision, (
                "deployment source revision mismatch"
            )
        submission = client.post(
            "/v1/repositories/demo/index", json={"commit": config["base"]}
        )
        submission.raise_for_status()
        baseline = _wait(client, submission.json()["job_id"])
        submission = client.post(
            "/v1/repositories/demo/index", json={"commit": config["head"]}
        )
        submission.raise_for_status()
        indexed = _wait(client, submission.json()["job_id"])
        search = client.post(
            "/v1/repositories/demo/search",
            json={"commit": config["head"], "query": "order batch items", "k": 3},
        )
        search.raise_for_status()
        matches = search.json()["results"]
        assert any(
            item["path"] == "examples/orders.py" and item["commit"] == config["head"]
            for item in matches
        )
        payload = {"base": config["base"], "head": config["head"]}
        if not args.production_revision:
            payload["pull_request"] = 7
        first = client.post("/v1/repositories/demo/reviews", json=payload)
        second = client.post("/v1/repositories/demo/reviews", json=payload)
        first.raise_for_status()
        second.raise_for_status()
        job = first.json()["job_id"]
        assert second.json()["job_id"] == job
        tampered_status = (
            None
            if args.production_revision
            else _signed_fixture_replay(client, config, job)
        )
        report = _wait(client, job)
        assert report["provider"] == "offline-fixture"
        assert report["findings"] and report["github_dry_run"]["comments"]
        assert (
            client.get("/v1/repositories/demo/reviews").json()["items"][0]["id"] == job
        )
        metrics = client.get("/metrics")
        if args.production_revision:
            assert metrics.status_code == 404, "production metrics endpoint is exposed"
        else:
            assert metrics.is_success
        forbidden = client.get(f"/v1/reviews/{job}", headers={"Authorization": ""})
        assert forbidden.status_code == 401
        invalid = client.post("/v1/repositories/demo/index", json={"commit": "HEAD"})
        assert invalid.status_code == 422
    observation = {
        "state": "succeeded",
        "target": "production_https" if args.production_revision else "local_fixture",
        "source_revision": revision,
        "base": config["base"],
        "head": config["head"],
        "job_id": job,
        "provider": report["provider"],
        "baseline": baseline["stats"],
        "indexed": indexed["stats"],
        "retrieved": [
            {key: row[key] for key in ("path", "start_line", "end_line", "commit")}
            for row in matches
        ],
        "inline_preview_count": len(report["github_dry_run"]["comments"]),
        "first_finding": report["findings"][0],
        "duplicates_same_job": True,
        "signed_fixture_replay_same_job": True if tampered_status else None,
        "tampered_signature_status": tampered_status,
        "unauthorized_status": forbidden.status_code,
        "invalid_status": invalid.status_code,
        "elapsed_ms": round((monotonic() - start) * 1000),
    }
    formatted = json.dumps(observation, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(formatted, encoding="utf-8")
    print(formatted)


if __name__ == "__main__":
    main()
