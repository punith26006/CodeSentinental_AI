"""Run evidence tools and validate head-line citations before producing a report."""

import json
import re
from dataclasses import dataclass, field
from hashlib import sha256
from html import escape
from io import StringIO
from pathlib import PurePosixPath
from time import monotonic
from uuid import UUID

from pydantic import ValidationError

from app.config import Repository
from app.indexing.retrieval import Index
from app.indexing.snapshot import _SECRET

from .diff import Diff, Ranges, changed
from .providers import TOOLS, Provider, ProviderError, ProviderInput, usage_dict
from .schema import (
    ChunkTool,
    PathTool,
    ProposedFinding,
    ReviewRequest,
    SearchTool,
    SubmitFindings,
)
from .static import analyze, excerpt


@dataclass
class Evidence:
    index: Index
    repo: Repository
    head: str
    locations: dict[str, Ranges]
    static: dict[str, list[ProposedFinding]]
    allowed: dict[str, dict] = field(default_factory=dict)
    available: dict[str, tuple[int, int]] = field(default_factory=dict)

    def expose(self, chunk: dict, line: int | None = None) -> dict:
        # Send only the cited slice and remember which lines the model actually saw.
        start = line or chunk["start_line"]
        lines = list(StringIO(chunk["content"], newline=""))
        offset = start - chunk["start_line"]
        end = min(offset + 4, len(lines))
        content = "".join(lines[offset:end])
        while len(content.encode()) > 440 and end > offset + 1:
            end -= 1
            content = "".join(lines[offset:end])
        if len(content.encode()) > 440:
            return {"error": "line too large for model evidence"}
        identifier = chunk["id"]
        self.allowed[identifier] = chunk
        self.available[identifier] = (start, chunk["start_line"] + end - 1)
        return {
            "id": identifier,
            "path": chunk["path"],
            "lines": self.available[identifier],
            "text": content,
        }

    def call(self, name: str, args) -> dict:
        if isinstance(args, SearchTool):
            if _SECRET.search(args.query):
                return {"error": "search query rejected"}
            try:
                rows = self.index.search(self.repo, self.head, args.query, args.k)
            except ValueError:
                return {"error": "invalid search"}
            return {"chunks": [self.expose(row) for row in rows[:2]]}
        if isinstance(args, ChunkTool):
            chunk = self.index.chunk(self.repo, self.head, args.chunk_id)
            return self.expose(chunk) if chunk else {"error": "chunk unavailable"}
        if isinstance(args, PathTool) and args.path in self.locations:
            if name == "inspect_diff":
                rows = self.index.path(self.repo, self.head, args.path)
                excerpts = []
                for start, _ in self.locations[args.path][:2]:
                    for row in rows:
                        if row["start_line"] <= start <= row["end_line"]:
                            excerpts.append(self.expose(row, start))
                            break
                return {
                    "path": args.path,
                    "changed": self.locations[args.path][:8],
                    "chunks": excerpts,
                }
            if name == "static_findings":
                return {
                    "findings": [
                        {
                            "line": item.line,
                            "title": item.title,
                            "evidence": item.evidence,
                        }
                        for item in self.static.get(args.path, [])[:3]
                    ]
                }
        return {"error": "tool input is outside the review scope"}

    def validate(self, finding: ProposedFinding, source: str) -> dict | None:
        if not changed(self.locations.get(finding.path, ()), finding.line):
            return None
        citations = []
        anchored = False
        for identifier in dict.fromkeys(finding.evidence):
            row = self.allowed.get(identifier)
            if (
                not row
                or row["repository"] != self.repo.id
                or row["commit"] != self.head
                or row["profile"] != self.index.profile
                or sha256(row["content"].encode()).hexdigest() != row["checksum"]
            ):
                return None
            start, end = (row["start_line"], row["end_line"])
            if source == "model":
                if identifier not in self.available:
                    return None
                start, end = self.available[identifier]
            if row["path"] == finding.path and start <= finding.line <= end:
                anchored = True
            citations.append(
                {
                    "chunk_id": identifier,
                    "repository": self.repo.id,
                    "commit": self.head,
                    "profile": row["profile"],
                    "path": row["path"],
                    "start_line": start,
                    "end_line": end,
                    "sha256": row["checksum"],
                    "excerpt": excerpt(
                        row,
                        finding.line
                        if row["path"] == finding.path and start <= finding.line <= end
                        else start,
                    ),
                }
            )
        description = (finding.title, finding.explanation, finding.improvement)
        if not anchored or any(_SECRET.search(value) for value in description):
            return None
        identifier = sha256(
            json.dumps(
                [
                    self.repo.scope,
                    self.head,
                    finding.path,
                    finding.line,
                    finding.category,
                    finding.title.casefold(),
                ]
            ).encode()
        ).hexdigest()
        return {
            "id": identifier,
            "category": finding.category,
            "severity": finding.severity,
            "source": source,
            "path": finding.path,
            "line": finding.line,
            "title": finding.title,
            "explanation": finding.explanation,
            "improvement": finding.improvement,
            "citations": citations,
        }


def _markdown(value: str) -> str:
    return re.sub(
        r"([\\`*_{}\[\]()!#|~:.@-])", r"\\\1", escape(" ".join(value.split()))
    )


def dry_run(head: str, findings: list[dict]) -> dict:
    # GitHub receives only grounded head-side annotations in this preview.
    comments = [
        {
            "path": item["path"],
            "line": item["line"],
            "side": "RIGHT",
            "body": f"**{_markdown(item['title'])}**\n\n{_markdown(item['explanation'])}\n\n"
            f"{_markdown(item['improvement'])}",
        }
        for item in findings
        if item["category"] != "test_suggestion"
    ]
    return {
        "commit_id": head,
        "event": "COMMENT",
        "body": f"CodeSentinel AI review with {len(comments)} grounded inline recommendations.",
        "comments": comments[:20],
    }


def review(
    index: Index,
    provider: Provider,
    repo: Repository,
    job_id: UUID,
    request: ReviewRequest,
) -> dict:
    started = monotonic()
    deadline = started + 110
    diff = Diff(repo.checkout, request.base, request.head)
    paths, skipped = diff.paths()
    index.publish(repo, request.head)
    indexed = monotonic()
    locations: dict[str, Ranges] = {}
    static: dict[str, list[ProposedFinding]] = {}
    evidence = Evidence(index, repo, request.head, locations, static)
    seed: list[dict] = []
    queries: list[str] = []
    for path in paths:
        rows = index.path(repo, request.head, path, limit=129)
        if not rows or len(rows) == 129:
            skipped += 1
            continue
        ranges = diff.ranges(path)
        if not ranges:
            continue
        locations[path] = ranges
        static[path] = analyze(path, rows, ranges)
        by_id = {row["id"]: row for row in rows}
        for finding in static[path]:
            for identifier in finding.evidence:
                evidence.allowed[identifier] = by_id[identifier]
        if len(seed) < 2:
            start = ranges[0][0]
            row = next(
                (row for row in rows if row["start_line"] <= start <= row["end_line"]),
                None,
            )
            if row:
                seed.append(evidence.expose(row, start))
                queries.append(
                    f"{PurePosixPath(path).stem} {row['symbol'] or ''}".replace(
                        "_", " "
                    )
                )
    inspected = monotonic()

    findings = {}
    rejected = 0
    for items in static.values():
        for finding in items:
            accepted = evidence.validate(finding, "static")
            if accepted:
                findings[accepted["id"]] = accepted
            else:
                rejected += 1

    trace = []
    usage = []
    recent: dict = {}
    submitted: SubmitFindings | None = None
    for step in range(4):
        if monotonic() >= deadline:
            raise ProviderError("review deadline exceeded")
        decision_at = monotonic()
        decision = provider.decide(
            ProviderInput(
                step,
                next(iter(locations), None),
                " ".join(queries)[:256],
                seed,
                recent,
                deadline,
            )
        )
        schema = TOOLS.get(decision.tool)
        if (
            schema is None
            or len(json.dumps(decision.arguments, ensure_ascii=False).encode()) > 16_384
        ):
            raise ProviderError("invalid review tool selection")
        try:
            arguments = schema.model_validate(decision.arguments)
        except ValidationError as exc:
            raise ProviderError("invalid review tool arguments") from exc
        usage.append(decision.usage)
        if isinstance(arguments, SubmitFindings):
            submitted = arguments
        elif step < 3:
            recent = evidence.call(decision.tool, arguments)
        trace.append(
            {
                "step": step + 1,
                "tool": decision.tool,
                "elapsed_ms": round((monotonic() - decision_at) * 1000),
            }
        )
        if submitted is not None:
            break
    if submitted is None:
        raise ProviderError("review tool budget exhausted")
    for finding in submitted.findings:
        accepted = evidence.validate(finding, "model")
        if accepted:
            findings.setdefault(accepted["id"], accepted)
        else:
            rejected += 1
    ordered = sorted(
        findings.values(), key=lambda item: (item["path"], item["line"], item["id"])
    )[:30]
    test_suggestions = [
        {
            "name": f"test_{re.sub(r'[^a-z0-9]+', '_', item['title'].lower()).strip('_')}",
            "scenario": item["improvement"],
            "expected": "Verify the corrected behavior and its failure case.",
            "finding_id": item["id"],
        }
        for item in ordered
        if item["source"] == "static"
    ][:5]
    return {
        "job_id": str(job_id),
        "repository": repo.id,
        "base": request.base,
        "head": request.head,
        "merge_base": diff.base,
        "pull_request": request.pull_request,
        "provider": provider.name,
        "analysis_status": "completed",
        "summary": f"{len(ordered)} recommendations with validated citations.",
        "findings": ordered,
        "test_suggestions": test_suggestions,
        "rejected": rejected,
        "skipped_paths": skipped,
        "usage": usage_dict(provider, usage),
        "trace": trace,
        "timing_ms": {
            "index": round((indexed - started) * 1000),
            "inspect": round((inspected - indexed) * 1000),
            "total": round((monotonic() - started) * 1000),
        },
        "limitations": [
            "Citations were checked against the indexed head. Finding correctness still requires review.",
            "Inline payload is a dry-run preview using the local Git comparison.",
        ],
        "github_dry_run": dry_run(request.head, ordered),
    }
