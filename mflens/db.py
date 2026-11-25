"""Postgres access + simple forward-only migrations (mflens/migrations/NNN_*.sql)."""
from __future__ import annotations
from contextlib import contextmanager
from pathlib import Path
import psycopg
from psycopg.rows import dict_row
from . import config

MIGRATIONS = Path(__file__).parent / "migrations"


def connect(autocommit: bool = False) -> psycopg.Connection:
    return psycopg.connect(config.database_url(), autocommit=autocommit, row_factory=dict_row)


@contextmanager
def tx():
    with connect() as conn:
        with conn.transaction():
            yield conn


def migrate() -> list[str]:
    applied = []
    with connect(autocommit=True) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS schema_migration (version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())")
        done = {r["version"] for r in conn.execute("SELECT version FROM schema_migration")}
        for f in sorted(MIGRATIONS.glob("*.sql")):
            if f.stem in done:
                continue
            with conn.transaction():
                conn.execute(f.read_text())
                conn.execute("INSERT INTO schema_migration(version) VALUES (%s)", (f.stem,))
            applied.append(f.stem)
    return applied
