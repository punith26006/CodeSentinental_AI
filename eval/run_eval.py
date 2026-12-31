"""Evaluate the local pipeline on original Git fixtures using PostgreSQL."""

import argparse
import csv
import json
import math
import os
import platform
import statistics
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from types import MappingProxyType

from fastapi.testclient import TestClient

from app.config import Credential, Repository, Settings
from app.main import create_app
from app.runtime import Runtime
from app.worker import run_one
from scripts.fixtures import cases, seed


def _match(item, label):
    return (
        item["path"] == label["path"]
        and item["end_line"] >= label["start"]
        and item["start_line"] <= label["end"]
    )


def _rank(rows, labels, cutoff):
    hits = {
        index
        for item in rows[:cutoff]
        for index, label in enumerate(labels)
        if _match(item, label)
    }
    return len(hits) / len(labels) if labels else None


def _weighted_average(values):
    valid = [value for value in values if value is not None]
    return statistics.mean(valid) if valid else None


def _latency(values):
    if not values:
        return None
    return {
        "samples": len(values),
        "p50_ms": round(statistics.median(values), 2),
        "p95_ms": round(sorted(values)[math.ceil(0.95 * len(values)) - 1], 2),
    }


def _ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def _evaluate(runtime, repo, base, head):
    rows = []
    initial = runtime.index.publish(repo, base)
    incremental = runtime.index.publish(repo, head)
    headers = {
        "Authorization": "Bearer "
        + runtime.settings.credentials[0].token.get_secret_value()
    }
    with TestClient(create_app(runtime)) as client:
        for sample in cases():
            for mode in ("lexical", "vector", "hybrid"):
                start = perf_counter()
                response = client.post(
                    "/v1/repositories/eval/search",
                    headers=headers,
                    json={
                        "commit": head,
                        "query": sample["query"],
                        "k": 5,
                        "mode": mode,
                    },
                )
                elapsed = (perf_counter() - start) * 1000
                candidates = response.json()["results"] if response.is_success else []
                labels = sample["relevant"]
                rr = (
                    next(
                        (
                            1 / n
                            for n, hit in enumerate(candidates, start=1)
                            if any(_match(hit, label) for label in labels)
                        ),
                        0,
                    )
                    if labels
                    else None
                )
                rows.append(
                    {
                        "case": sample["id"],
                        "split": sample["split"],
                        "mode": mode,
                        "status": response.status_code,
                        "latency_ms": round(elapsed, 3),
                        "recall1": _rank(candidates, labels, 1),
                        "recall3": _rank(candidates, labels, 3),
                        "recall5": _rank(candidates, labels, 5),
                        "reciprocal_rank": rr,
                        "ranked": [
                            {
                                key: hit[key]
                                for key in ("id", "path", "start_line", "end_line")
                            }
                            for hit in candidates
                        ],
                    }
                )
        job_rows = []
        for number in range(1, 6):
            start = perf_counter()
            payload = {"base": base, "head": head, "pull_request": number}
            response = client.post(
                "/v1/repositories/eval/reviews", headers=headers, json=payload
            )
            response.raise_for_status()
            job = response.json()["job_id"]
            duplicate = client.post(
                "/v1/repositories/eval/reviews", headers=headers, json=payload
            )
            assert duplicate.json()["job_id"] == job
            assert run_one(runtime)
            status = client.get(f"/v1/reviews/{job}", headers=headers)
            status.raise_for_status()
            record = status.json()
            if record["state"] != "succeeded":
                raise RuntimeError(
                    f"fixture review ended in {record['state']} with {record['failure']}"
                )
            elapsed = (perf_counter() - start) * 1000
            result = record["result"]
            if number == 1:
                report = result
            queue_ms = datetime.fromisoformat(
                record["started_at"]
            ) - datetime.fromisoformat(record["created_at"])
            job_rows.append(
                {
                    "sample": number,
                    "elapsed_ms": round(elapsed, 3),
                    "queue_ms": round(queue_ms.total_seconds() * 1000, 3),
                    "stage_ms": result["timing_ms"],
                    "findings": len(result["findings"]),
                    "usage": result["usage"],
                }
            )

    finding_rows = []
    for sample in cases():
        remaining = [(item["line"], item["category"]) for item in sample["findings"]]
        expected = len(remaining)
        predictions = [
            finding
            for finding in report["findings"]
            if finding["path"] == sample["path"]
        ]
        matched = 0
        verified = 0
        for item in predictions:
            pair = (item["line"], item["category"])
            if pair in remaining:
                remaining.remove(pair)
                matched += 1
            if any(
                citation["path"] == item["path"]
                and citation["commit"] == head
                and citation["start_line"] <= item["line"] <= citation["end_line"]
                and runtime.index.chunk(repo, head, citation["chunk_id"]) is not None
                for citation in item["citations"]
            ):
                verified += 1
        finding_rows.append(
            {
                "case": sample["id"],
                "split": sample["split"],
                "expected": expected,
                "predicted": len(predictions),
                "tp": matched,
                "fp": len(predictions) - matched,
                "fn": len(remaining),
                "valid_citations": verified,
                "prediction_details": predictions,
            }
        )
    return rows, finding_rows, asdict(initial), asdict(incremental), report, job_rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url-env", default="CODESENTINEL_TEST_DATABASE_URL")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--model-path", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="codesentinel-eval-") as temporary:
        checkout = Path(temporary) / "fixture"
        base, head = seed(checkout)
        repo = Repository(id="eval", checkout=checkout)
        config = Settings(
            database_url=os.environ[args.database_url_env],
            repositories=MappingProxyType({"eval": repo}),
            credentials=(
                Credential(
                    token="eval-fixture-token-not-for-deployment-000",
                    repositories=("eval",),
                ),
            ),
            embedding_mode="minilm" if args.model_path else "fixture",
            embedding_path=args.model_path,
        )
        runtime = Runtime.build(config)
        with runtime.db.transaction() as connection:
            postgres = connection.execute("SHOW server_version").fetchone()[
                "server_version"
            ]
            vector = connection.execute(
                "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
            ).fetchone()
        rows, findings, initial, incremental, report, job_rows = _evaluate(
            runtime, repo, base, head
        )
    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "environment": {
            "os": platform.platform(),
            "python": platform.python_version(),
            "postgres": postgres,
            "pgvector": vector["extversion"],
        },
        "config": {
            "embedding": runtime.index.profile,
            "provider": report["provider"],
            "rrf_constant": 60,
            "limit": 5,
            "warm": True,
            "base": base,
            "head": head,
        },
        "retrieval": {},
        "findings": {},
        "initial": initial,
        "incremental": incremental,
        "job_latency": _latency([row["elapsed_ms"] for row in job_rows]),
        "job_rows": job_rows,
        "queue_latency": _latency([row["queue_ms"] for row in job_rows]),
        "test_suggestions": report["test_suggestions"],
        "rejected_findings": report["rejected"],
        "usage": report["usage"],
        "retrieval_rows": rows,
        "finding_rows": findings,
    }
    for split in ("dev", "held_out"):
        result["retrieval"][split] = {}
        for mode in ("lexical", "vector", "hybrid"):
            subset = [
                row for row in rows if row["split"] == split and row["mode"] == mode
            ]
            result["retrieval"][split][mode] = {
                "n": len(subset),
                "failures": sum(row["status"] != 200 for row in subset),
                "latency": _latency([row["latency_ms"] for row in subset]),
            } | {
                name: _weighted_average([row[name] for row in subset])
                for name in ("recall1", "recall3", "recall5", "reciprocal_rank")
            }
        sample_rows = [row for row in findings if row["split"] == split]
        totals = {
            field: sum(row[field] for row in sample_rows)
            for field in ("tp", "fp", "fn", "valid_citations")
        }
        clean = [row for row in sample_rows if not row["expected"]]
        result["findings"][split] = totals | {
            "n": len(sample_rows),
            "precision": _ratio(totals["tp"], totals["tp"] + totals["fp"]),
            "recall": _ratio(totals["tp"], totals["tp"] + totals["fn"]),
            "clean_false_positive_rate": _ratio(
                sum(bool(row["predicted"]) for row in clean), len(clean)
            ),
        }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    with args.out.with_suffix(".csv").open("w", newline="", encoding="utf-8") as output:
        columns = [
            "case",
            "split",
            "mode",
            "status",
            "latency_ms",
            "recall1",
            "recall3",
            "recall5",
            "reciprocal_rank",
        ]
        writer = csv.DictWriter(output, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    print(
        json.dumps(
            {
                key: result[key]
                for key in (
                    "config",
                    "retrieval",
                    "findings",
                    "initial",
                    "incremental",
                    "usage",
                )
            }
        )
    )
    if any(row["status"] != 200 for row in rows):
        raise SystemExit("evaluation recorded failed retrieval requests")


if __name__ == "__main__":
    main()
