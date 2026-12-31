"""Run one bounded Gemini review against a single original held-out fixture."""

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import MappingProxyType

from app.config import Repository, Settings
from app.runtime import Runtime
from app.worker import run_one
from scripts.fixtures import cases, seed

LIVE_CASES = ("empty_set", "clean_build", "division_zero")


def _score(expected: list[dict], findings: list[dict]) -> dict:
    remaining = {(item["path"], item["line"], item["category"]) for item in expected}
    correct = 0
    for finding in findings:
        identity = (finding["path"], finding["line"], finding["category"])
        if identity in remaining:
            remaining.remove(identity)
            correct += 1
    return {
        "true_positives": correct,
        "false_positives": len(findings) - correct,
        "false_negatives": len(remaining),
        "precision": correct / len(findings) if findings else None,
        "recall": correct / len(expected) if expected else None,
    }


def run_sample(
    sample: dict,
    checkout: Path,
    *,
    database_url: str,
    model: str,
    key: str,
    authorization: str,
) -> dict:
    base, head = seed(checkout, [sample])
    repo = Repository(id="gemini-eval", checkout=checkout, allow_live_model=True)
    runtime = Runtime.build(
        Settings(
            database_url=database_url,
            repositories=MappingProxyType({repo.id: repo}),
            credentials=(),
            live_model=True,
            live_authorization=authorization,
            gemini_model=model,
            gemini_key=key,
        )
    )
    runtime.db.ready()
    job_id = runtime.queue.enqueue(
        repo.scope, "review", {"base": base, "head": head, "pull_request": None}
    )
    if not run_one(runtime):
        raise RuntimeError("evaluation job was not claimed")
    job = runtime.queue.get([repo.scope], job_id)
    with runtime.db.transaction() as connection:
        reservations = connection.execute(
            """
            SELECT reserved_tokens, actual_tokens FROM usage_reservations
            WHERE job_id = %s AND scope = %s ORDER BY created_at
            """,
            (job_id, repo.scope),
        ).fetchall()
    result = job["result"] or {}
    reviewed = (
        job["state"] == "succeeded" and result.get("provider") == f"gemini/{model}"
    )
    findings = result.get("findings", [])
    trace = result.get("trace", [])
    return {
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "case": sample["id"],
        "split": "held_out",
        "model": model,
        "base": base,
        "head": head,
        "job_id": str(job_id),
        "state": job["state"],
        "failure": job["failure"],
        "provider_report": reviewed,
        "reservations": reservations,
        "usage": result.get("usage"),
        "trace": trace,
        "read_tools_selected": [
            item["tool"] for item in trace if item["tool"] != "submit_findings"
        ],
        "combined_score": _score(sample["findings"], findings) if reviewed else None,
        "model_findings_score": _score(
            sample["findings"], [item for item in findings if item["source"] == "model"]
        )
        if reviewed
        else None,
        "findings": findings,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=LIVE_CASES, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    expected = (
        "CODESENTINEL_TEST_DATABASE_URL",
        "GEMINI_MODEL",
        "GEMINI_API_KEY",
        "GEMINI_AUTHORIZATION_ID",
    )
    missing = [name for name in expected if not os.getenv(name, "").strip()]
    if os.getenv("ENABLE_LIVE_LLM", "").casefold() != "true":
        missing.insert(0, "ENABLE_LIVE_LLM=true")
    if missing:
        parser.error("live evaluation requires " + ", ".join(missing))
    sample = next(
        item
        for item in cases()
        if item["id"] == args.case and item["split"] == "held_out"
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    # Reserve a new evidence path before making provider requests.
    with args.output.open("x", encoding="utf-8") as evidence:
        with TemporaryDirectory(prefix="codesentinel-gemini-") as checkout:
            result = run_sample(
                sample,
                Path(checkout) / "fixture",
                database_url=os.environ["CODESENTINEL_TEST_DATABASE_URL"],
                model=os.environ["GEMINI_MODEL"],
                key=os.environ["GEMINI_API_KEY"],
                authorization=os.environ["GEMINI_AUTHORIZATION_ID"],
            )
        json.dump(result, evidence, indent=2)
        evidence.write("\n")
    print(
        json.dumps(
            {
                "case": result["case"],
                "state": result["state"],
                "provider_report": result["provider_report"],
                "read_tools_selected": result["read_tools_selected"],
                "evidence": str(args.output),
            }
        )
    )
    if not result["provider_report"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
