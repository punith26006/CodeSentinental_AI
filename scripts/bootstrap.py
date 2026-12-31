"""Prepare a private local Compose config and seed the original fixture."""

import json
from pathlib import Path
from secrets import token_urlsafe

from .fixtures import seed


def main():
    root = Path(".local").resolve()
    manifest = root / "demo.json"
    if manifest.exists():
        print("Local fixture and Compose configuration already exist.")
        return
    if root.exists():
        raise SystemExit(
            ".local already exists without a demo manifest. Select a clean workspace."
        )
    root.mkdir(mode=0o700)
    fixture = root / "fixture"
    base, head = seed(fixture)
    token = token_urlsafe(40)
    webhook = token_urlsafe(40)
    owner = token_urlsafe(32)
    app_password = token_urlsafe(32)
    config = {
        "repositories": [
            {
                "id": "demo",
                "checkout": "/fixture",
                "github_id": 701,
                "installation": 801,
            }
        ],
        "credentials": [{"token": token, "repositories": ["demo"], "metrics": True}],
    }
    (root / "runtime.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    config["repositories"][0]["checkout"] = str(fixture)
    (root / "runtime-native.json").write_text(
        json.dumps(config, indent=2), encoding="utf-8"
    )
    (root / "compose.env").write_text(
        f"POSTGRES_PASSWORD={owner}\nAPP_DB_PASSWORD={app_password}\nGITHUB_WEBHOOK_SECRET={webhook}\n"
        "CODESENTINEL_HTTP_PORT=18765\n",
        encoding="utf-8",
    )
    manifest.write_text(
        json.dumps(
            {
                "base": base,
                "head": head,
                "webhook_secret": webhook,
                "api_token": token,
                "url": "http://127.0.0.1:18765",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Seeded the local fixture at {head}.")


if __name__ == "__main__":
    main()
