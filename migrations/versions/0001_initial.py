"""Initialize commit-scoped retrieval, queue, and usage ledger."""

from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("""
        CREATE TABLE snapshots (
            scope text NOT NULL,
            commit_id text NOT NULL,
            profile text NOT NULL,
            checksum text NOT NULL,
            files jsonb NOT NULL,
            skipped jsonb NOT NULL,
            stats jsonb NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (scope, commit_id, profile)
        )
    """)
    op.execute("""
        CREATE TABLE embeddings (
            scope text NOT NULL,
            profile text NOT NULL,
            checksum text NOT NULL,
            value vector(384) NOT NULL,
            PRIMARY KEY (scope, profile, checksum)
        )
    """)
    op.execute("""
        CREATE TABLE chunks (
            scope text NOT NULL,
            commit_id text NOT NULL,
            profile text NOT NULL,
            id text NOT NULL,
            path text NOT NULL,
            start_line integer NOT NULL CHECK (start_line > 0),
            end_line integer NOT NULL CHECK (end_line >= start_line),
            symbol text,
            parser text NOT NULL,
            checksum text NOT NULL,
            content text NOT NULL,
            lexical tsvector NOT NULL,
            PRIMARY KEY (scope, commit_id, profile, id),
            FOREIGN KEY (scope, commit_id, profile)
                REFERENCES snapshots(scope, commit_id, profile) ON DELETE CASCADE,
            FOREIGN KEY (scope, profile, checksum)
                REFERENCES embeddings(scope, profile, checksum)
        )
    """)
    op.execute("CREATE INDEX chunks_lexical ON chunks USING gin (lexical)")
    op.execute(
        "CREATE INDEX chunks_file ON chunks (scope, commit_id, profile, path, start_line)"
    )
    op.execute("""
        CREATE TABLE jobs (
            id uuid PRIMARY KEY,
            scope text NOT NULL,
            logical_key text NOT NULL,
            kind text NOT NULL CHECK (kind IN ('index', 'review')),
            payload jsonb NOT NULL,
            state text NOT NULL DEFAULT 'queued'
                CHECK (state IN ('queued', 'running', 'retry_wait', 'succeeded', 'failed')),
            attempt integer NOT NULL DEFAULT 0 CHECK (attempt >= 0),
            next_at timestamptz NOT NULL DEFAULT now(),
            lease uuid,
            lease_until timestamptz,
            created_at timestamptz NOT NULL DEFAULT now(),
            started_at timestamptz,
            finished_at timestamptz,
            failure text,
            result jsonb,
            UNIQUE (scope, logical_key),
            UNIQUE (scope, id)
        )
    """)
    op.execute("""
        CREATE INDEX jobs_claim ON jobs (next_at, created_at)
            WHERE state IN ('queued', 'retry_wait', 'running')
    """)
    op.execute("CREATE INDEX jobs_history ON jobs (scope, created_at DESC, id DESC)")
    op.execute("""
        CREATE TABLE deliveries (
            id uuid PRIMARY KEY,
            scope text NOT NULL,
            job_id uuid NOT NULL,
            payload_checksum text NOT NULL,
            FOREIGN KEY (scope, job_id) REFERENCES jobs(scope, id) ON DELETE CASCADE
        )
    """)
    op.execute("""
        CREATE TABLE usage_reservations (
            id uuid PRIMARY KEY,
            scope text NOT NULL,
            job_id uuid NOT NULL,
            reserved_tokens integer NOT NULL CHECK (reserved_tokens > 0),
            actual_tokens integer CHECK (actual_tokens >= 0),
            created_at timestamptz NOT NULL DEFAULT now(),
            FOREIGN KEY (scope, job_id) REFERENCES jobs(scope, id) ON DELETE CASCADE
        )
    """)
    op.execute("CREATE INDEX usage_window ON usage_reservations(created_at)")


def downgrade():
    for table in (
        "usage_reservations",
        "deliveries",
        "jobs",
        "chunks",
        "embeddings",
        "snapshots",
    ):
        op.drop_table(table)
