"""GitHub delivery verification and opt-in, read-only App authentication."""

import hmac
import json
import re
from hashlib import sha256
from time import time
from typing import Annotated
from uuid import UUID

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .config import Commit, Repository, Settings
from .review.schema import ReviewRequest

_POSITIVE = Annotated[int, Field(gt=0)]
_VERSION = "2026-03-10"


class InvalidDelivery(ValueError):
    """A webhook is malformed, unauthenticated, or outside authorized scope."""


class GitHubUnavailable(ValueError):
    """GitHub verification could not complete."""


class StalePullRequest(ValueError):
    """The current GitHub pull request differs from the pinned request."""


class _Identity(BaseModel):
    model_config = ConfigDict(strict=True)
    id: _POSITIVE


class _Commit(BaseModel):
    model_config = ConfigDict(strict=True)
    sha: Commit
    repo: _Identity


class _PullRequest(BaseModel):
    model_config = ConfigDict(strict=True)
    number: _POSITIVE
    base: _Commit
    head: _Commit


class _Event(BaseModel):
    model_config = ConfigDict(strict=True)
    action: str
    number: _POSITIVE
    repository: _Identity
    installation: _Identity
    pull_request: _PullRequest


def signed_pull_request(
    settings: Settings, body: bytes, signature: str, event_name: str, delivery: str
) -> tuple[Repository, ReviewRequest, UUID, str] | None:
    if not settings.webhook_secret or not re.fullmatch(
        r"sha256=[a-f0-9]{64}", signature
    ):
        raise InvalidDelivery("invalid webhook signature")
    expected = (
        "sha256=" + hmac.new(settings.webhook_secret.encode(), body, sha256).hexdigest()
    )
    if not hmac.compare_digest(expected, signature):
        raise InvalidDelivery("invalid webhook signature")
    if event_name != "pull_request":
        return None
    try:
        identifier = UUID(delivery)
        if str(identifier) != delivery.lower():
            raise ValueError("noncanonical delivery ID")
        value = json.loads(body)
        if not isinstance(value, dict):
            raise ValueError("invalid event object")
        action = value.get("action")
        if type(action) is not str:
            raise ValueError("invalid event action")
        if action not in {"opened", "reopened", "synchronize"}:
            return None
        event = _Event.model_validate(value)
        pull = event.pull_request
        request = ReviewRequest(
            base=pull.base.sha, head=pull.head.sha, pull_request=event.number
        )
    except (ValidationError, ValueError, UnicodeError, RecursionError) as exc:
        raise InvalidDelivery("malformed webhook") from exc
    repo = next(
        (
            repo
            for repo in settings.repositories.values()
            if (repo.github_id, repo.installation)
            == (event.repository.id, event.installation.id)
        ),
        None,
    )
    if (
        repo is None
        or pull.number != event.number
        or pull.base.repo.id != event.repository.id
        or pull.head.repo.id != event.repository.id
    ):
        raise InvalidDelivery("repository or pull request is outside the webhook scope")
    return repo, request, identifier, sha256(body).hexdigest()


class GitHubApp:
    def __init__(self, settings: Settings, repo: Repository, *, transport=None):
        self.repo = repo
        self.app_id = settings.github_app_id
        self.key_file = settings.github_private_key_file
        if not (
            repo.github_name
            and repo.github_id
            and repo.installation
            and self.app_id.isdigit()
            and self.key_file
        ):
            raise ValueError("GitHub App and repository configuration are required")
        self.client = httpx.Client(
            base_url="https://api.github.com",
            follow_redirects=False,
            timeout=6.0,
            trust_env=False,
            headers={
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": _VERSION,
                "User-Agent": "CodeSentinel-AI",
            },
            transport=transport,
        )

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.client.close()

    def _json(self, method: str, path: str, token: str, *, data=None) -> dict:
        response = bytearray()
        try:
            with self.client.stream(
                method, path, headers={"Authorization": f"Bearer {token}"}, json=data
            ) as stream:
                if stream.status_code in {408, 429, 500, 502, 503, 504}:
                    raise GitHubUnavailable("GitHub temporarily unavailable")
                if not 200 <= stream.status_code < 300:
                    raise ValueError(
                        "GitHub did not authorize or locate the requested resource"
                    )
                for chunk in stream.iter_bytes(chunk_size=8192):
                    response.extend(chunk)
                    if len(response) > 256 * 1024:
                        raise ValueError("GitHub response exceeded its byte limit")
        except httpx.TransportError as exc:
            raise GitHubUnavailable("GitHub transport unavailable") from exc
        value = json.loads(response)
        if not isinstance(value, dict):
            raise ValueError("invalid GitHub response")
        return value

    def _installation_token(self) -> str:
        import jwt

        now = int(time())
        assert self.key_file is not None
        with self.key_file.open("rb") as key:
            pem = key.read(16_385)
        if not pem or len(pem) > 16_384:
            raise ValueError("invalid GitHub App key file")
        signed = jwt.encode(
            {"iat": now - 30, "exp": now + 300, "iss": self.app_id},
            pem,
            algorithm="RS256",
        )
        result = self._json(
            "POST",
            f"/app/installations/{self.repo.installation}/access_tokens",
            signed,
            data={
                "repository_ids": [self.repo.github_id],
                "permissions": {"contents": "read", "pull_requests": "read"},
            },
        )
        token = result.get("token")
        permissions = result.get("permissions")
        if (
            not isinstance(token, str)
            or not re.fullmatch(r"[A-Za-z0-9_.-]{20,4096}", token)
            or not isinstance(permissions, dict)
            or permissions.get("pull_requests") != "read"
            or permissions.get("contents") != "read"
            or any(level != "read" for level in permissions.values())
        ):
            raise ValueError("GitHub returned an unexpected installation token")
        return token

    def verify_current(self, request: ReviewRequest) -> None:
        if request.pull_request is None:
            raise StalePullRequest(
                "pull request identity is required for GitHub verification"
            )
        value = self._json(
            "GET",
            f"/repos/{self.repo.github_name}/pulls/{request.pull_request}",
            self._installation_token(),
        )
        pull = _PullRequest.model_validate(value)
        if (
            pull.base.sha != request.base
            or pull.head.sha != request.head
            or pull.number != request.pull_request
            or pull.base.repo.id != self.repo.github_id
            or pull.head.repo.id != self.repo.github_id
            or value.get("state") != "open"
        ):
            raise StalePullRequest("GitHub pull request changed or is outside scope")
