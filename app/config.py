"""Trusted deployment configuration and repository identity."""

import json
import os
import re
from dataclasses import dataclass, field
from functools import cached_property
from hashlib import sha256
from pathlib import Path
from types import MappingProxyType
from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    StringConstraints,
    ValidationError,
    model_validator,
)

Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{0,62}$")]
Commit = Annotated[
    str,
    StringConstraints(
        pattern=r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$", min_length=40, max_length=64
    ),
]
GitHubName = Annotated[
    str,
    StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}$"),
]


class Repository(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Slug
    checkout: Path
    github_id: int | None = Field(default=None, gt=0)
    installation: int | None = Field(default=None, gt=0)
    github_name: GitHubName | None = None
    allow_live_model: bool = False

    @model_validator(mode="after")
    def validate_source(self):
        if not self.checkout.is_absolute():
            raise ValueError("repository checkout must be an absolute path")
        if (self.github_id is None) != (self.installation is None):
            raise ValueError(
                "GitHub repository and installation IDs must be provided together"
            )
        if self.github_name and (
            self.github_id is None or self.github_name.split("/")[1] in {".", ".."}
        ):
            raise ValueError(
                "GitHub name requires a valid GitHub repository and installation"
            )
        return self

    @cached_property
    def scope(self) -> str:
        identity = json.dumps(
            [self.id, str(self.checkout), self.installation, self.github_id]
        )
        return sha256(identity.encode()).hexdigest()


class Credential(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    token: SecretStr
    repositories: tuple[Slug, ...] = Field(min_length=1, max_length=100)
    metrics: bool = False


class _RuntimeConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    repositories: tuple[Repository, ...] = Field(min_length=1, max_length=100)
    credentials: tuple[Credential, ...] = Field(min_length=1, max_length=100)


def _flag(name: str) -> bool:
    value = os.getenv(name, "false").casefold()
    if value not in {"true", "false"}:
        raise ValueError(f"{name} must be true or false")
    return value == "true"


@dataclass(frozen=True)
class Settings:
    database_url: str = field(repr=False)
    repositories: MappingProxyType
    credentials: tuple[Credential, ...]
    embedding_mode: str = "fixture"
    embedding_path: Path | None = None
    webhook_secret: str = field(default="", repr=False)
    live_model: bool = False
    live_authorization: str = ""
    gemini_model: str = ""
    gemini_key: str = field(default="", repr=False)
    storage_root: Path | None = None
    github_app_id: str = ""
    github_private_key_file: Path | None = None
    github_live_fetch: bool = False
    environment: str = "local"

    @classmethod
    def from_env(cls):
        url = os.getenv("DATABASE_URL", "")
        config = os.getenv("CODESENTINEL_CONFIG", "")
        if not url or not config:
            raise ValueError("DATABASE_URL and CODESENTINEL_CONFIG are required")
        try:
            runtime = _RuntimeConfig.model_validate_json(Path(config).read_bytes())
        except (OSError, ValidationError) as exc:
            raise ValueError("invalid runtime configuration file") from exc
        repositories = {repo.id: repo for repo in runtime.repositories}
        github_pairs = {
            (repo.installation, repo.github_id)
            for repo in runtime.repositories
            if repo.github_id
        }
        if len(repositories) != len(runtime.repositories) or len(github_pairs) != sum(
            repo.github_id is not None for repo in runtime.repositories
        ):
            raise ValueError("repository identities must be unique")
        tokens = [entry.token.get_secret_value() for entry in runtime.credentials]
        if len(set(tokens)) != len(tokens) or any(
            not re.fullmatch(r"[A-Za-z0-9_-]{32,256}", token) for token in tokens
        ):
            raise ValueError(
                "credentials must be distinct URL-safe tokens of at least 32 characters"
            )
        if any(
            set(credential.repositories) - repositories.keys()
            for credential in runtime.credentials
        ):
            raise ValueError("credential refers to an unknown repository")
        mode = os.getenv("EMBEDDING_MODE", "fixture")
        model_dir = os.getenv("EMBEDDING_PATH")
        if mode not in {"fixture", "minilm"} or (mode == "minilm" and not model_dir):
            raise ValueError(
                "EMBEDDING_MODE must be fixture or minilm with EMBEDDING_PATH"
            )
        environment = os.getenv("CODESENTINEL_ENV", "local")
        if environment not in {"local", "production"}:
            raise ValueError("invalid CODESENTINEL_ENV")
        webhook_secret = os.getenv("GITHUB_WEBHOOK_SECRET", "")
        if webhook_secret and len(webhook_secret) < 32:
            raise ValueError("webhook secret must have at least 32 characters")
        if environment == "production":
            if "sslmode=verify-full" not in url.split("?", 1)[-1].split("&"):
                raise ValueError("production database requires sslmode=verify-full")
            if any(
                token.startswith("CHANGE_ME") for token in tokens
            ) or webhook_secret.startswith("CHANGE_ME"):
                raise ValueError(
                    "replace development placeholders before production startup"
                )
        if _flag("GITHUB_POST_ENABLED"):
            raise ValueError("this release supports GitHub review dry-run only")
        storage = os.getenv("STORAGE_ROOT")
        github_key = os.getenv("GITHUB_PRIVATE_KEY_FILE")
        return cls(
            database_url=url,
            repositories=MappingProxyType(repositories),
            credentials=runtime.credentials,
            embedding_mode=mode,
            embedding_path=Path(model_dir) if model_dir else None,
            webhook_secret=webhook_secret,
            live_model=_flag("ENABLE_LIVE_LLM"),
            live_authorization=os.getenv("GEMINI_AUTHORIZATION_ID", ""),
            gemini_model=os.getenv("GEMINI_MODEL", ""),
            gemini_key=os.getenv("GEMINI_API_KEY", ""),
            storage_root=Path(storage) if storage else None,
            github_app_id=os.getenv("GITHUB_APP_ID", ""),
            github_private_key_file=Path(github_key) if github_key else None,
            github_live_fetch=_flag("GITHUB_LIVE_FETCH"),
            environment=environment,
        )
