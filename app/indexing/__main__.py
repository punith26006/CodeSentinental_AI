"""Print a bounded, commit-pinned snapshot as JSON."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from .snapshot import SnapshotError, ingest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "repository", type=Path, help="root of an authorized local Git checkout"
    )
    parser.add_argument("commit", help="full immutable commit object ID")
    args = parser.parse_args()
    try:
        snapshot = ingest(args.repository, args.commit)
    except SnapshotError as exc:
        parser.exit(1, f"indexing failed: {exc}\n")
    print(json.dumps(asdict(snapshot), indent=2))


if __name__ == "__main__":
    main()
