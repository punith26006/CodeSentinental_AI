"""PostgreSQL transaction boundary used by web and worker processes."""

from contextlib import contextmanager

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row


class Database:
    def __init__(self, url: str):
        self.parameters = conninfo_to_dict(url)

    @contextmanager
    def transaction(self):
        with psycopg.connect(
            **(
                self.parameters
                | {
                    "connect_timeout": 5,
                    "options": "-c statement_timeout=15000 -c idle_in_transaction_session_timeout=120000",
                }
            ),
            row_factory=dict_row,
        ) as connection:
            yield connection

    def ready(self):
        with self.transaction() as connection:
            connection.execute("SELECT scope FROM snapshots LIMIT 0")
            connection.execute("SELECT id FROM jobs LIMIT 0")
            connection.execute("SELECT '[1]'::vector")
