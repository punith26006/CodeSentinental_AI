"""Fixed defensive checks for Python. Reviewed code is parsed as data."""

import ast
from io import StringIO
from pathlib import PurePosixPath

from .diff import Ranges, changed
from .schema import ProposedFinding


def _source(chunks: list[dict]) -> str:
    parts: list[str] = []
    next_line = 1
    for chunk in chunks:
        parts.append("\n" * (chunk["start_line"] - next_line))
        parts.append(chunk["content"])
        next_line = chunk["end_line"] + 1
    return "".join(parts).removeprefix("\ufeff")


def _mutable(expression: ast.expr | None) -> bool:
    return isinstance(expression, (ast.List, ast.Dict, ast.Set)) or (
        isinstance(expression, ast.Call)
        and isinstance(expression.func, ast.Name)
        and expression.func.id in {"list", "dict", "set"}
        and not expression.args
        and not expression.keywords
    )


def analyze(path: str, chunks: list[dict], ranges: Ranges) -> list[ProposedFinding]:
    if PurePosixPath(path).suffix.casefold() not in {".py", ".pyi"}:
        return []
    try:
        tree = ast.parse(_source(chunks))
    except (SyntaxError, RecursionError):
        return []
    findings: list[ProposedFinding] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for default in (*node.args.defaults, *node.args.kw_defaults):
                if default is not None and _mutable(default):
                    _add(
                        findings,
                        path,
                        chunks,
                        ranges,
                        default.lineno,
                        "bug",
                        "Mutable default argument",
                        "The same mutable default object is shared across calls.",
                        "Use None as the default and initialize a fresh value inside the function.",
                    )
        elif (
            isinstance(node, ast.ExceptHandler)
            and (
                node.type is None
                or isinstance(node.type, ast.Name)
                and node.type.id in {"Exception", "BaseException"}
            )
            and len(node.body) == 1
            and isinstance(node.body[0], ast.Pass)
        ):
            _add(
                findings,
                path,
                chunks,
                ranges,
                node.body[0].lineno,
                "reliability",
                "Broad exception silently ignored",
                "This handler suppresses unrelated failures and makes them difficult to diagnose.",
                "Catch the expected exception and handle it explicitly.",
            )
        elif isinstance(node, ast.Dict):
            seen: set[str] = set()
            for key in node.keys:
                if isinstance(key, ast.Constant) and isinstance(key.value, str):
                    if key.value in seen:
                        _add(
                            findings,
                            path,
                            chunks,
                            ranges,
                            key.lineno,
                            "bug",
                            "Duplicate dictionary key",
                            "This literal replaces the previous value for the same key.",
                            "Keep one entry for the key or give the second entry a distinct key.",
                        )
                    seen.add(key.value)
        elif (
            isinstance(node, ast.Assert)
            and isinstance(node.test, ast.Call)
            and (
                isinstance(node.test.func, ast.Name)
                and node.test.func.id
                in {"validate_input", "authorize_request", "is_authorized"}
            )
        ):
            _add(
                findings,
                path,
                chunks,
                ranges,
                node.lineno,
                "security",
                "Runtime validation depends on assert",
                "Python can omit assertion statements in optimized mode.",
                "Perform the validation in an explicit conditional and reject a failed check.",
            )
    return sorted(findings, key=lambda item: (item.line, item.title))[:12]


def _add(
    findings, path, chunks, ranges, line, category, title, explanation, improvement
):
    if changed(ranges, line):
        for chunk in chunks:
            if chunk["start_line"] <= line <= chunk["end_line"]:
                findings.append(
                    ProposedFinding(
                        category=category,
                        severity="medium",
                        path=path,
                        line=line,
                        title=title,
                        explanation=explanation,
                        improvement=improvement,
                        evidence=[chunk["id"]],
                    )
                )
                return


def excerpt(chunk: dict, line: int, max_chars: int = 320) -> str:
    lines = list(StringIO(chunk["content"], newline=""))
    return lines[line - chunk["start_line"]].rstrip("\r\n")[:max_chars]
