"""Shared services for the API, CLI, and worker."""

from dataclasses import dataclass

from .config import Settings
from .db import Database
from .indexing.embeddings import FixtureEmbeddings, MiniLMEmbeddings
from .indexing.retrieval import Index
from .jobs import Queue
from .usage import UsageLedger


@dataclass(frozen=True)
class Runtime:
    settings: Settings
    db: Database
    index: Index
    queue: Queue
    usage: UsageLedger

    @classmethod
    def build(cls, settings: Settings):
        db = Database(settings.database_url)
        if settings.embedding_mode == "minilm":
            if settings.embedding_path is None:
                raise ValueError("local model directory is required")
            embedder = MiniLMEmbeddings(settings.embedding_path)
        else:
            embedder = FixtureEmbeddings()
        index = Index(db, embedder)
        mode = settings.gemini_model if settings.live_model else "offline"
        return cls(
            settings,
            db,
            index,
            Queue(db, f"{index.profile}/review-v1/{mode}"),
            UsageLedger(db),
        )
