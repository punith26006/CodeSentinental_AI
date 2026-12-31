import os

from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool


def run():
    database_url = os.environ["DATABASE_URL"]
    if not database_url.startswith(("postgresql://", "postgres://")):
        raise ValueError("use a PostgreSQL URI for migrations")
    url = database_url.split("://", 1)[1]
    engine = create_engine("postgresql+psycopg://" + url, poolclass=NullPool)
    with engine.connect() as connection:
        # Serialize migration runners before Alembic reads its version table.
        connection.exec_driver_sql("SELECT pg_advisory_lock(894821323)")
        connection.commit()
        context.configure(connection=connection, transactional_ddl=True)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    raise RuntimeError("migrations require a PostgreSQL connection")
run()
