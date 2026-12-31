"""Read bounded Git object data without checking out or running source."""

import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, fields, replace
from hashlib import sha256
from pathlib import Path, PurePosixPath
from tempfile import TemporaryFile
from time import monotonic

from .chunking import Chunk, LineTooLong, TooManyChunks, chunk_source

_SUFFIXES = frozenset(
    {".py", ".pyi", ".js", ".jsx", ".ts", ".tsx", ".go", ".rs", ".java", ".md"}
)
_IGNORED_DIRECTORIES = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "__pycache__",
        "build",
        "dist",
        "node_modules",
        "vendor",
    }
)
_CREDENTIAL_NAMES = frozenset(
    {"credentials", "id_dsa", "id_ecdsa", "id_ed25519", "id_rsa", "secrets"}
)
_NON_TEXT = re.compile(rb"[\x00-\x08\x0b\x0e-\x1f]")
_SECRET = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"
    r"|\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
    r"|(?:AKIA|ASIA)[A-Z0-9]{16}|sk-(?:proj-)?[A-Za-z0-9_-]{20,})\b"
    r"|(?im:\b(?:api[_-]?key|access[_-]?token|password|secret)\s*[:=]\s*[\"'][^\"'\r\n]{8,}[\"'])"
)
PARSER_VERSION = "1"


class SnapshotError(ValueError):
    """The request cannot produce a complete, bounded snapshot."""


@dataclass(frozen=True)
class Limits:
    max_paths: int = 10_000
    max_files: int = 1_000
    max_depth: int = 20
    max_tree_bytes: int = 2 * 1024 * 1024
    max_file_bytes: int = 256 * 1024
    max_source_bytes: int = 16 * 1024 * 1024
    max_chunks: int = 5_000
    max_chunk_lines: int = 120
    max_chunk_bytes: int = 16 * 1024
    timeout_seconds: int = 30

    def __post_init__(self) -> None:
        for field in fields(self):
            value = getattr(self, field.name)
            if type(value) is not int or value <= 0:
                raise ValueError(f"{field.name} must be a positive integer")


@dataclass(frozen=True)
class SourceFile:
    path: str
    object_id: str
    sha256: str
    size_bytes: int


@dataclass(frozen=True)
class SkippedFile:
    path: str | None
    reason: str


@dataclass(frozen=True)
class Snapshot:
    commit: str
    parser_version: str
    files: tuple[SourceFile, ...]
    chunks: tuple[Chunk, ...]
    skipped: tuple[SkippedFile, ...]
    reused_files: int = 0


@dataclass(frozen=True)
class _Blob:
    path: str
    object_id: str
    size: int


@dataclass(frozen=True)
class CachedSource:
    """Previously validated source from the same repository and parser profile."""

    file: SourceFile
    chunks: tuple[Chunk, ...]


def source_parser(path: str) -> str:
    return (
        "python"
        if PurePosixPath(path).suffix.casefold() in {".py", ".pyi"}
        else "lines"
    )


class _GitObjects:
    def __init__(self, repository: Path, timeout_seconds: int) -> None:
        self.git_dir = repository / ".git"
        if not (self.git_dir.is_dir() or self.git_dir.is_file()):
            raise SnapshotError("select the root of a local Git checkout")
        git_name = "git.exe" if os.name == "nt" else "git"
        for directory in os.get_exec_path():
            path = Path(directory)
            if not path.is_absolute():
                continue
            executable = (path / git_name).resolve()
            if (
                not executable.is_relative_to(repository)
                and executable.is_file()
                and os.access(executable, os.X_OK)
            ):
                self.executable = executable
                break
        else:
            raise SnapshotError(
                "Git was not found on an absolute PATH outside the selected checkout"
            )
        self.deadline = monotonic() + timeout_seconds
        self.env = {
            key: value
            for key, value in os.environ.items()
            if not key.upper().startswith("GIT_")
        }
        self.env.update(
            GIT_ALLOW_PROTOCOL="",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_CONFIG_NOSYSTEM="1",
            GIT_NO_LAZY_FETCH="1",
            GIT_NO_REPLACE_OBJECTS="1",
            GIT_OPTIONAL_LOCKS="0",
            GIT_TERMINAL_PROMPT="0",
        )

    def read(self, *args: str, limit: int, requests: bytes = b"") -> bytes:
        if monotonic() >= self.deadline:
            raise SnapshotError("Git snapshot read timed out")
        # A file for stdin and a bounded reader for stdout prevent pipe deadlocks.
        try:
            with (
                TemporaryFile() as input_file,
                ThreadPoolExecutor(max_workers=1) as pool,
            ):
                input_file.write(requests)
                input_file.seek(0)
                with subprocess.Popen(
                    [str(self.executable), f"--git-dir={self.git_dir}", *args],
                    cwd=self.executable.parent,
                    stdin=input_file,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    env=self.env,
                ) as process:
                    assert process.stdout is not None
                    output = pool.submit(process.stdout.read, limit + 1)
                    try:
                        data = output.result(
                            timeout=max(0, self.deadline - monotonic())
                        )
                        if len(data) > limit:
                            raise SnapshotError("Git object output limit exceeded")
                        if process.wait(timeout=max(0, self.deadline - monotonic())):
                            raise SnapshotError(f"Git could not complete {args[0]}")
                        return data
                    except (TimeoutError, subprocess.TimeoutExpired) as exc:
                        raise SnapshotError("Git snapshot read timed out") from exc
                    finally:
                        if process.poll() is None:
                            process.kill()
        except OSError as exc:
            raise SnapshotError(f"could not run Git {args[0]}") from exc


def _path(raw_path: bytes, max_depth: int) -> str | None:
    try:
        path = raw_path.decode("utf-8")
    except UnicodeDecodeError:
        return None

    parts = path.split("/")
    if len(parts) > max_depth or any(
        part in {"", ".", ".."} or part.endswith((" ", ".")) for part in parts
    ):
        return None
    if any(character in path for character in '\\:<>|"*?') or not path.isprintable():
        return None
    return path


def _select_blobs(tree: bytes, limits: Limits) -> tuple[list[_Blob], list[SkippedFile]]:
    if tree and not tree.endswith(b"\0"):
        raise SnapshotError("invalid Git tree output")
    records = tree[:-1].split(b"\0") if tree else []
    if len(records) > limits.max_paths:
        raise SnapshotError("snapshot path limit exceeded")

    selected: list[_Blob] = []
    skipped: list[SkippedFile] = []
    seen: set[str] = set()
    total_size = 0
    for record in records:
        metadata, separator, raw_path = record.partition(b"\t")
        attributes = metadata.split()
        if not separator or len(attributes) != 4:
            raise SnapshotError("invalid Git tree entry")
        mode, kind, object_id, size = attributes
        path = _path(raw_path, limits.max_depth)
        if path is None:
            skipped.append(SkippedFile(None, "unsupported_path"))
            continue
        if path in seen:
            raise SnapshotError("duplicate path in Git tree")
        seen.add(path)

        parts = path.casefold().split("/")
        name = PurePosixPath(parts[-1])
        if mode not in (b"100644", b"100755") or kind != b"blob":
            skipped.append(SkippedFile(path, "not_regular_file"))
        elif _IGNORED_DIRECTORIES.intersection(parts[:-1]):
            skipped.append(SkippedFile(path, "ignored_directory"))
        elif (
            name.name == ".env"
            or name.name.startswith(".env.")
            or name.stem in _CREDENTIAL_NAMES
        ):
            skipped.append(SkippedFile(path, "credential_file"))
        elif name.suffix not in _SUFFIXES:
            skipped.append(SkippedFile(path, "unsupported_file_type"))
        elif not size.isdigit() or not re.fullmatch(
            rb"(?:[0-9a-f]{40}|[0-9a-f]{64})", object_id
        ):
            raise SnapshotError("invalid Git blob metadata")
        elif int(size) > limits.max_file_bytes:
            skipped.append(SkippedFile(path, "file_byte_limit"))
        else:
            total_size += int(size)
            if (
                len(selected) == limits.max_files
                or total_size > limits.max_source_bytes
            ):
                raise SnapshotError("snapshot source limit exceeded")
            selected.append(_Blob(path, object_id.decode("ascii"), int(size)))
    return selected, skipped


def _read_blobs(git: _GitObjects, blobs: list[_Blob]) -> bytes:
    if not blobs:
        return b""
    return git.read(
        "cat-file",
        "--batch",
        limit=sum(
            len(blob.object_id) + len(str(blob.size)) + blob.size + 8 for blob in blobs
        ),
        requests="".join(f"{blob.object_id}\n" for blob in blobs).encode("ascii"),
    )


def ingest(
    repository: Path,
    commit: str,
    *,
    limits: Limits = Limits(),
    cached: dict[tuple[str, str], CachedSource] | None = None,
) -> Snapshot:
    """Ingest a full commit ID from a local checkout explicitly selected by the caller."""
    if not re.fullmatch(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})", commit):
        raise SnapshotError("a full Git commit ID is required")
    commit = commit.lower()
    git = _GitObjects(repository.resolve(), limits.timeout_seconds)
    object_format = git.read("rev-parse", "--show-object-format", limit=16).strip()
    expected_length = {b"sha1": 40, b"sha256": 64}.get(object_format)
    if len(commit) != expected_length:
        raise SnapshotError(
            "commit ID length does not match the repository object format"
        )
    if git.read("cat-file", "-t", commit, limit=16) != b"commit\n":
        raise SnapshotError("the Git object must be a commit")

    tree = git.read(
        "ls-tree", "-r", "-l", "-z", "--full-tree", commit, limit=limits.max_tree_bytes
    )
    blobs, skipped = _select_blobs(tree, limits)
    if limits != Limits():
        cached = None

    def previous(blob: _Blob) -> CachedSource | None:
        item = (
            cached.get((blob.object_id, source_parser(blob.path))) if cached else None
        )
        return item if item and item.file.size_bytes == blob.size else None

    data = _read_blobs(git, [blob for blob in blobs if previous(blob) is None])
    offset = 0
    files: list[SourceFile] = []
    chunks: list[Chunk] = []
    reused_files = 0
    for blob in blobs:
        old = previous(blob)
        if old is not None:
            if len(chunks) + len(old.chunks) > limits.max_chunks:
                raise SnapshotError("snapshot chunk limit exceeded")
            files.append(replace(old.file, path=blob.path))
            chunks.extend(
                replace(chunk, path=blob.path, commit=commit) for chunk in old.chunks
            )
            reused_files += 1
            continue
        header = f"{blob.object_id} blob {blob.size}\n".encode("ascii")
        start = offset + len(header)
        end = start + blob.size
        if not data.startswith(header, offset) or data[end : end + 1] != b"\n":
            raise SnapshotError("Git blob output did not match the commit tree")
        content = data[start:end]
        offset = end + 1
        if _NON_TEXT.search(content):
            skipped.append(SkippedFile(blob.path, "binary_file"))
            continue
        if content.startswith(b"version https://git-lfs.github.com/spec/v1\n"):
            skipped.append(SkippedFile(blob.path, "lfs_pointer"))
            continue
        try:
            source = content.decode("utf-8")
        except UnicodeDecodeError:
            skipped.append(SkippedFile(blob.path, "unsupported_encoding"))
            continue
        if _SECRET.search(source):
            skipped.append(SkippedFile(blob.path, "suspected_secret"))
            continue
        try:
            file_chunks = chunk_source(
                blob.path,
                commit,
                source,
                python=source_parser(blob.path) == "python",
                max_lines=limits.max_chunk_lines,
                max_bytes=limits.max_chunk_bytes,
                max_chunks=limits.max_chunks - len(chunks),
            )
        except LineTooLong:
            skipped.append(SkippedFile(blob.path, "line_byte_limit"))
            continue
        except TooManyChunks as exc:
            raise SnapshotError(str(exc)) from exc

        chunks.extend(file_chunks)
        files.append(
            SourceFile(
                blob.path, blob.object_id, sha256(content).hexdigest(), len(content)
            )
        )
    if offset != len(data):
        raise SnapshotError("unexpected trailing Git blob output")

    return Snapshot(
        commit,
        PARSER_VERSION,
        tuple(files),
        tuple(chunks),
        tuple(skipped),
        reused_files,
    )
