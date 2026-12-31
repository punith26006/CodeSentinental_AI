"""Resolve a PR comparison to bounded head-side changed line ranges."""

import re
from pathlib import Path

from app.indexing.snapshot import SnapshotError, _GitObjects, _path

_RANGE = re.compile(
    rb"^@@ -[0-9]+(?:,[0-9]+)? \+([0-9]+)(?:,([0-9]+))? @@", re.MULTILINE
)
_SHA = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
Ranges = tuple[tuple[int, int], ...]


class Diff:
    def __init__(self, checkout: Path, base: str, head: str):
        if not _SHA.fullmatch(base) or not _SHA.fullmatch(head):
            raise SnapshotError("diff requires full commit IDs")
        self.git = _GitObjects(checkout.resolve(), timeout_seconds=45)
        kind = self.git.read("rev-parse", "--show-object-format", limit=16).strip()
        if any(
            len(commit) != {b"sha1": 40, b"sha256": 64}.get(kind)
            for commit in (base, head)
        ):
            raise SnapshotError("invalid commit length")
        for commit in (base, head):
            if self.git.read("cat-file", "-t", commit, limit=16) != b"commit\n":
                raise SnapshotError("diff requires commit objects")
        bases = (
            self.git.read("merge-base", "--all", base, head, limit=512)
            .decode("ascii")
            .splitlines()
        )
        if len(bases) != 1 or not _SHA.fullmatch(bases[0]):
            raise SnapshotError("review requires a unique merge base")
        self.base = bases[0]
        self.head = head

    def paths(self) -> tuple[list[str], int]:
        output = self.git.read(
            "diff",
            "--name-only",
            "-z",
            "--no-renames",
            "--no-ext-diff",
            "--no-textconv",
            "--diff-filter=AM",
            self.base,
            self.head,
            "--",
            limit=64 * 1024,
        )
        raw_paths = output.split(b"\0")[:-1]
        if len(raw_paths) > 80:
            raise SnapshotError("review changed-file limit exceeded")
        paths = [path for raw in raw_paths if (path := _path(raw, 20)) is not None]
        return paths, len(raw_paths) - len(paths)

    def ranges(self, path: str) -> Ranges:
        if _path(path.encode(), 20) != path:
            raise SnapshotError("invalid diff path")
        patch = self.git.read(
            "--literal-pathspecs",
            "diff",
            "--no-color",
            "--no-renames",
            "--no-ext-diff",
            "--no-textconv",
            "--text",
            "--unified=0",
            "--inter-hunk-context=0",
            "--diff-algorithm=myers",
            self.base,
            self.head,
            "--",
            path,
            limit=512 * 1024,
        )
        return tuple(
            (int(first), int(first) + int(count or b"1") - 1)
            for first, count in _RANGE.findall(patch)
            if count != b"0"
        )


def changed(ranges: Ranges, line: int) -> bool:
    return any(start <= line <= end for start, end in ranges)
