"""Create an original disposable repository for demos and evaluations."""

import json
import os
import subprocess
from pathlib import Path

DATASET = (
    Path(__file__).resolve().parents[1] / "eval" / "datasets" / "review_cases.json"
)


def _git(path: Path, *args: str) -> str:
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith("GIT_")
    } | {
        "GIT_AUTHOR_DATE": "2026-01-02T00:00:00+00:00",
        "GIT_COMMITTER_DATE": "2026-01-02T00:00:00+00:00",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
    }
    return (
        subprocess.run(
            ["git", "-C", str(path), *args],
            env=environment,
            check=True,
            capture_output=True,
        )
        .stdout.decode("utf-8")
        .strip()
    )


def cases() -> list[dict]:
    return json.loads(DATASET.read_text(encoding="utf-8"))


def seed(path: Path, examples: list[dict] | None = None) -> tuple[str, str]:
    path.mkdir(parents=True)
    _git(path, "init", "--quiet", "--template=", "--object-format=sha1")
    for key, value in {
        "user.name": "CodeSentinel Fixture",
        "user.email": "fixture@example.invalid",
        "core.autocrlf": "false",
        "commit.gpgsign": "false",
        "core.hooksPath": ".git/unused-fixture-hooks",
    }.items():
        _git(path, "config", key, value)
    examples = examples if examples is not None else cases()
    for item in examples:
        file = path / item["path"]
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(item["before"].encode("utf-8"))
    (path / "reference.md").write_bytes(b"CodeSentinel original synthetic fixture.\n")
    _git(path, "add", "--all")
    _git(path, "commit", "--quiet", "-m", "Original fixture baseline")
    base = _git(path, "rev-parse", "HEAD")
    for item in examples:
        (path / item["path"]).write_bytes(item["after"].encode("utf-8"))
    _git(path, "add", "--all")
    _git(path, "commit", "--quiet", "-m", "Original fixture changes")
    return base, _git(path, "rev-parse", "HEAD")
