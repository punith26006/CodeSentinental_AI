"""Download the public pinned MiniLM checkpoint without sending repository data."""

from pathlib import Path

from huggingface_hub import snapshot_download

from app.indexing.embeddings import MINILM_MODEL, MINILM_REVISION


def main():
    path = Path(".models") / "snapshots" / MINILM_REVISION
    location = snapshot_download(
        MINILM_MODEL,
        revision=MINILM_REVISION,
        local_dir=path,
        allow_patterns=["*.json", "*.txt", "model.safetensors"],
    )
    if not (path / "model.safetensors").is_file():
        raise SystemExit("the pinned snapshot did not provide safetensors weights")
    print(location)


if __name__ == "__main__":
    main()
