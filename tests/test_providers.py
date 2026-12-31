import json
from dataclasses import replace
from pathlib import Path
from time import monotonic
from types import MappingProxyType, SimpleNamespace
from uuid import uuid4

import httpx
import pytest

from app.config import Repository, Settings
from app.github import GitHubApp, StalePullRequest
from app.jobs import Claim
from app.review.providers import (
    GeminiProvider,
    ProviderError,
    ProviderInput,
    ProviderUnavailable,
)
from app.review.schema import ReviewRequest


def config(repo):
    return Settings(
        "postgresql://fixture.invalid/test", MappingProxyType({repo.id: repo}), ()
    )


def test_github_read_only_scoped_token_and_stale_check(tmp_path, monkeypatch):
    jwt = pytest.importorskip("jwt")
    repo = Repository(
        id="fixture",
        checkout=Path(tmp_path),
        github_id=25,
        installation=42,
        github_name="fixture/fixture",
    )
    private_file = tmp_path / "synthetic-fixture.pem"
    private_file.write_text("synthetic placeholder used by the signing test double")
    settings = replace(
        config(repo), github_app_id="12345", github_private_key_file=private_file
    )
    monkeypatch.setattr(
        jwt, "encode", lambda *_args, **_kwargs: "fixture-signed-app-token"
    )
    base, head = "a" * 40, "b" * 40
    metadata = {
        "number": 17,
        "state": "open",
        "base": {"sha": base, "repo": {"id": 25}},
        "head": {"sha": head, "repo": {"id": 25}},
    }
    verbs = []

    def respond(request):
        assert request.url.host == "api.github.com"
        verbs.append(request.method)
        if request.url.path.endswith("/access_tokens"):
            assert json.loads(request.content) == {
                "repository_ids": [25],
                "permissions": {"contents": "read", "pull_requests": "read"},
            }
            return httpx.Response(
                201,
                json={
                    "token": "installation_fixture_token_only",
                    "permissions": {
                        "contents": "read",
                        "pull_requests": "read",
                        "metadata": "read",
                    },
                },
            )
        assert request.url.path == "/repos/fixture/fixture/pulls/17"
        return httpx.Response(200, json=metadata)

    with GitHubApp(settings, repo, transport=httpx.MockTransport(respond)) as app:
        pinned = ReviewRequest(base=base, head=head, pull_request=17)
        app.verify_current(pinned)
        metadata["head"]["sha"] = "c" * 40
        with pytest.raises(StalePullRequest):
            app.verify_current(pinned)
    assert verbs == ["POST", "GET", "POST", "GET"]


@pytest.mark.parametrize("model", ["fixture-model", "gemini-3.5-flash-lite"])
def test_gemini_sdk_request_uses_tools_and_reserves_before_call(
    tmp_path, monkeypatch, model
):
    genai = pytest.importorskip("google.genai")
    repo = Repository(id="synthetic", checkout=Path(tmp_path), allow_live_model=True)
    settings = replace(
        config(repo),
        live_model=True,
        live_authorization="synthetic-adapter-fixture",
        gemini_model=model,
        gemini_key="fixture-key",
    )
    claim = Claim(uuid4(), repo.scope, "review", {}, 1, uuid4())
    events = []
    reservation = uuid4()

    class Ledger:
        def reserve(self, active, tokens):
            events.append(("reserve", active.id))
            assert 0 < tokens <= 8192
            return reservation

        def reconcile(self, scope, identifier, tokens):
            assert (scope, identifier, tokens) == (repo.scope, reservation, 26)
            events.append(("reconcile", tokens))

    class Models:
        unavailable = False

        def generate_content(self, *, model, contents, config):
            assert model == settings.gemini_model and json.loads(contents)["step"] == 0
            assert config.automatic_function_calling.disable is True
            assert config.tool_config.function_calling_config.mode == "ANY"
            if model.startswith("gemini-3.5-flash-lite"):
                assert config.thinking_config.thinking_level == "MINIMAL"
            else:
                assert config.thinking_config.thinking_budget == 0
            events.append(("call", model))
            if self.unavailable:
                raise httpx.ReadTimeout("fixture timeout")
            return SimpleNamespace(
                function_calls=[
                    SimpleNamespace(name="search_context", args={"query": "orders"})
                ],
                usage_metadata=SimpleNamespace(
                    prompt_token_count=20,
                    candidates_token_count=6,
                    total_token_count=26,
                ),
            )

    models = Models()
    monkeypatch.setattr(
        genai,
        "Client",
        lambda **_: SimpleNamespace(models=models, close=lambda: None),
    )
    provider = GeminiProvider(settings, repo, claim, Ledger())
    decision = provider.decide(
        ProviderInput(0, None, "orders", [], {}, monotonic() + 30)
    )
    assert decision.tool == "search_context" and decision.usage.total == 26
    assert [name for name, _ in events] == ["reserve", "call", "reconcile"]
    models.unavailable = True
    with pytest.raises(ProviderUnavailable):
        provider.decide(ProviderInput(0, None, "orders", [], {}, monotonic() + 30))
    assert [name for name, _ in events[-2:]] == ["reserve", "call"]
    with pytest.raises(ProviderError, match="insufficient time"):
        provider.decide(ProviderInput(0, None, "orders", [], {}, monotonic() + 2))
    assert len(events) == 5
    provider.close()
