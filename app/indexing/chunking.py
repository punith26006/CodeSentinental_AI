"""Divide source into bounded, non-overlapping spans of original lines."""

import ast
from dataclasses import dataclass
from hashlib import sha256
from io import StringIO


class LineTooLong(ValueError):
    """A source line cannot fit in a chunk without losing its citation."""


class TooManyChunks(ValueError):
    """The source would exceed the remaining snapshot chunk budget."""


@dataclass(frozen=True)
class Chunk:
    path: str
    commit: str
    start_line: int
    end_line: int
    symbol: str | None
    parser: str
    sha256: str
    text: str


def _python_owners(source: str, line_count: int) -> list[str | None] | None:
    try:
        tree = ast.parse(source.removeprefix("\ufeff"))
    except (SyntaxError, RecursionError):
        return None

    owners: list[str | None] = [None] * line_count
    pending: list[tuple[ast.AST, str | None]] = [(tree, None)]
    while pending:
        node, symbol = pending.pop()
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            symbol = f"{symbol}.{node.name}" if symbol else node.name
            start = min(
                [node.lineno, *(decorator.lineno for decorator in node.decorator_list)]
            )
            end = node.end_lineno or node.lineno
            owners[start - 1 : end] = [symbol] * (end - start + 1)
        pending.extend(
            (child, symbol) for child in reversed(list(ast.iter_child_nodes(node)))
        )
    return owners


def chunk_source(
    path: str,
    commit: str,
    source: str,
    *,
    python: bool,
    max_lines: int,
    max_bytes: int,
    max_chunks: int,
) -> list[Chunk]:
    if max_lines < 1 or max_bytes < 1 or max_chunks < 0:
        raise ValueError("invalid chunk limits")
    lines = list(StringIO(source, newline=""))
    line_sizes = [len(line.encode("utf-8")) for line in lines]
    if any(size > max_bytes for size in line_sizes):
        raise LineTooLong("line exceeds chunk byte limit")

    owners = _python_owners(source, len(lines)) if python else None
    parser = "python-ast" if owners is not None else "lines"
    if owners is None:
        owners = [None] * len(lines)

    chunks: list[Chunk] = []
    start = 0
    while start < len(lines):
        symbol = owners[start]
        end = start
        size = 0
        while (
            end < len(lines)
            and end - start < max_lines
            and owners[end] == symbol
            and size + line_sizes[end] <= max_bytes
        ):
            size += line_sizes[end]
            end += 1
        content = "".join(lines[start:end])
        if content.strip():
            if len(chunks) == max_chunks:
                raise TooManyChunks("snapshot chunk limit exceeded")
            chunks.append(
                Chunk(
                    path=path,
                    commit=commit,
                    start_line=start + 1,
                    end_line=end,
                    symbol=symbol,
                    parser=parser,
                    sha256=sha256(content.encode("utf-8")).hexdigest(),
                    text=content,
                )
            )
        start = end
    return chunks
