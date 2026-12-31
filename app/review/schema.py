"""Typed API and model inputs."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.config import Commit

Category = Literal["bug", "security", "reliability", "test_suggestion"]
Severity = Literal["low", "medium", "high"]
Identifier = Annotated[
    str, StringConstraints(pattern=r"^[0-9a-f]{64}$", min_length=64, max_length=64)
]
PathText = Annotated[str, StringConstraints(min_length=1, max_length=512)]
QueryText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=512)
]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class IndexRequest(StrictModel):
    commit: Commit


class ReviewRequest(StrictModel):
    base: Commit
    head: Commit
    pull_request: int | None = Field(default=None, gt=0, le=2147483647)

    @model_validator(mode="after")
    def different_commits(self):
        if self.base == self.head or len(self.base) != len(self.head):
            raise ValueError(
                "base and head must be distinct commits of the same object format"
            )
        return self


class SearchRequest(IndexRequest):
    query: QueryText
    k: int = Field(default=5, ge=1, le=20)
    mode: Literal["lexical", "vector", "hybrid"] = "hybrid"


class SearchTool(StrictModel):
    query: QueryText
    k: int = Field(default=2, ge=1, le=3)


class ChunkTool(StrictModel):
    chunk_id: Identifier


class PathTool(StrictModel):
    path: PathText


class ProposedFinding(StrictModel):
    category: Category
    severity: Severity
    path: PathText
    line: int = Field(ge=1, le=262144)
    title: str = Field(min_length=1, max_length=100)
    explanation: str = Field(min_length=1, max_length=400)
    improvement: str = Field(min_length=1, max_length=400)
    evidence: list[Identifier] = Field(min_length=1, max_length=4)


class SubmitFindings(StrictModel):
    findings: list[ProposedFinding] = Field(max_length=10)
