"""Small DB-API adapter for the fixed, parameterized ClipDuo statements."""

from psycopg import connect
from psycopg.rows import dict_row


class Postgres:
    def __init__(self, url):
        self.conn = connect(
            url, autocommit=True, row_factory=dict_row, connect_timeout=10, prepare_threshold=None
        )

    def executescript(self, schema):
        with self.conn.transaction():
            for sql in schema.split(";"):
                if not sql.strip() or sql.strip().startswith("PRAGMA"):
                    continue
                sql = (
                    sql.replace("id INTEGER PRIMARY KEY,", "id BIGSERIAL PRIMARY KEY,")
                    if "uid INTEGER PRIMARY KEY" not in sql
                    else sql
                )
                self.conn.execute(sql.replace("INTEGER", "BIGINT"))

    def execute(self, sql, params=()):
        return self.conn.execute(sql.replace("?", "%s"), params)

    def executemany(self, sql, params):
        with self.conn.cursor() as cur:
            cur.executemany(sql.replace("?", "%s"), params)

    def __enter__(self):
        self.tx = self.conn.transaction()
        return self.tx.__enter__()

    def __exit__(self, *exc):
        return self.tx.__exit__(*exc)

    def close(self):
        self.conn.close()
