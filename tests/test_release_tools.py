import sys

import pytest

from eval.run_live_eval import _score, main
from scripts.smoke import _validate_origin


def test_release_smoke_scopes_credentials_to_expected_transport():
    revision = "a" * 40
    _validate_origin("http://127.0.0.1:18765", None)
    _validate_origin("https://codesentinel.example.com", revision)
    for origin, expected in (
        ("http://codesentinel.example.com", revision),
        ("https://127.0.0.1", revision),
        ("https://codesentinel.example.com", None),
        ("https://user@codesentinel.example.com", revision),
        ("https://codesentinel.example.com/path", revision),
        ("https://codesentinel.example.com", "abc123"),
    ):
        with pytest.raises(ValueError):
            _validate_origin(origin, expected)


def test_live_evaluation_fails_before_network_without_credentials(
    tmp_path, monkeypatch
):
    for name in (
        "ENABLE_LIVE_LLM",
        "CODESENTINEL_TEST_DATABASE_URL",
        "GEMINI_MODEL",
        "GEMINI_API_KEY",
        "GEMINI_AUTHORIZATION_ID",
    ):
        monkeypatch.delenv(name, raising=False)
    output = tmp_path / "live.json"
    monkeypatch.setattr(
        sys,
        "argv",
        ["eval.run_live_eval", "--case", "empty_set", "--output", str(output)],
    )
    with pytest.raises(SystemExit, match="2"):
        main()
    assert not output.exists()


def test_live_evaluation_uses_one_to_one_label_matching():
    finding = {"path": "fixture.py", "line": 7, "category": "bug"}
    assert _score([finding], [finding, finding]) == {
        "true_positives": 1,
        "false_positives": 1,
        "false_negatives": 0,
        "precision": 0.5,
        "recall": 1.0,
    }
    assert _score([], [])["precision"] is None
