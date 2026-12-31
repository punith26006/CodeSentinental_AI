"""Content-addressed report storage scoped to an authorized repository."""

import os
import re
import tempfile
from hashlib import sha256
from pathlib import Path
from typing import Protocol
from urllib.parse import urlsplit

MAX_ARTIFACT_BYTES = 512 * 1024
_HEX = re.compile(r"[0-9a-f]{64}")


class Storage(Protocol):
    def put(self, scope: str, content: bytes) -> str: ...
    def get(self, scope: str, identifier: str) -> bytes: ...


def _object_key(scope: str, identifier: str) -> str:
    if not _HEX.fullmatch(scope) or not _HEX.fullmatch(identifier):
        raise ValueError("invalid artifact scope or identifier")
    return f"{scope}/{identifier}.json"


def _check(identifier: str, content: bytes) -> bytes:
    if len(content) > MAX_ARTIFACT_BYTES or sha256(content).hexdigest() != identifier:
        raise ValueError("artifact size or checksum mismatch")
    return content


class LocalStorage:
    def __init__(self, root: Path):
        self.root = root.resolve()

    def _path(self, scope: str, identifier: str) -> Path:
        path = self.root / _object_key(scope, identifier)
        if (
            path.parent.is_symlink()
            or path.is_symlink()
            or not path.resolve().is_relative_to(self.root)
        ):
            raise ValueError("artifact path escapes private storage")
        return path

    def put(self, scope: str, content: bytes) -> str:
        identifier = sha256(content).hexdigest()
        _check(identifier, content)
        path = self._path(scope, identifier)
        path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            dir=path.parent, prefix=".artifact-", delete=False
        ) as output:
            temp = Path(output.name)
            try:
                output.write(content)
                output.flush()
                os.fsync(output.fileno())
                output.close()
                temp.replace(path)
            finally:
                temp.unlink(missing_ok=True)
        return identifier

    def get(self, scope: str, identifier: str) -> bytes:
        with self._path(scope, identifier).open("rb") as file:
            return _check(identifier, file.read(MAX_ARTIFACT_BYTES + 1))


class S3Storage:
    def __init__(self, bucket: str, *, endpoint: str | None = None, client=None):
        if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", bucket):
            raise ValueError("invalid artifact bucket")
        if endpoint:
            parsed = urlsplit(endpoint)
            if (
                parsed.scheme != "https"
                or not parsed.hostname
                or parsed.username
                or parsed.query
                or parsed.fragment
            ):
                raise ValueError(
                    "artifact endpoint must be a private, approved HTTPS endpoint"
                )
        if client is None:
            import boto3
            from botocore.config import Config

            client = boto3.client(
                "s3",
                endpoint_url=endpoint,
                config=Config(
                    connect_timeout=4, read_timeout=8, retries={"total_max_attempts": 1}
                ),
            )
        self.client = client
        self.bucket = bucket

    def put(self, scope: str, content: bytes) -> str:
        identifier = sha256(content).hexdigest()
        _check(identifier, content)
        self.client.put_object(
            Bucket=self.bucket,
            Key=_object_key(scope, identifier),
            Body=content,
            ContentType="application/json",
            Metadata={"sha256": identifier},
        )
        return identifier

    def get(self, scope: str, identifier: str) -> bytes:
        result = self.client.get_object(
            Bucket=self.bucket, Key=_object_key(scope, identifier)
        )
        with result["Body"] as body:
            if result.get("ContentLength", MAX_ARTIFACT_BYTES + 1) > MAX_ARTIFACT_BYTES:
                raise ValueError("artifact exceeds byte limit")
            return _check(identifier, body.read(MAX_ARTIFACT_BYTES + 1))
