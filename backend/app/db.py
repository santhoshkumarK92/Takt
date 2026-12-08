"""Neon Postgres access (psycopg 3 + pool). All SQL uses schema-qualified names (kernel.*),
so it works on both Neon's direct and pooled (PgBouncer) endpoints."""
from __future__ import annotations

from contextlib import contextmanager
from typing import Any

import pandas as pd

from .config import settings

_pool = None


def pool():
    global _pool
    if _pool is None:
        if not settings.database_url:
            raise RuntimeError("DATABASE_URL is not set. Copy backend/.env.example to backend/.env and paste your Neon URL.")
        from psycopg_pool import ConnectionPool
        # Neon closes idle connections: validate on checkout, recycle often, keep TCP alive.
        _pool = ConnectionPool(settings.database_url, min_size=1, max_size=6, open=True, timeout=30,
                               kwargs={"autocommit": True, "keepalives": 1, "keepalives_idle": 30,
                                       "keepalives_interval": 10, "keepalives_count": 3},
                               check=ConnectionPool.check_connection, max_idle=120, max_lifetime=600)
    return _pool


@contextmanager
def conn():
    with pool().connection() as c:
        yield c


def query_df(sql: str, params: Any = None) -> pd.DataFrame:
    with conn() as c, c.cursor() as cur:
        cur.execute(sql, params)
        cols = [d.name for d in cur.description] if cur.description else []
        rows = cur.fetchall() if cur.description else []
    return pd.DataFrame(rows, columns=cols)


def execute(sql: str, params: Any = None) -> int:
    with conn() as c, c.cursor() as cur:
        cur.execute(sql, params)
        return cur.rowcount


def fetch_one(sql: str, params: Any = None):
    with conn() as c, c.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchone()


def query_readonly(sql: str, limit_ms: int = 8000) -> pd.DataFrame:
    """Used by Ask KERNEL AI text-to-SQL: read-only transaction + statement timeout."""
    with conn() as c:
        c.autocommit = False
        try:
            with c.cursor() as cur:
                cur.execute("SET TRANSACTION READ ONLY")
                cur.execute(f"SET LOCAL statement_timeout = {int(limit_ms)}")
                cur.execute(sql)
                cols = [d.name for d in cur.description] if cur.description else []
                rows = cur.fetchall() if cur.description else []
        finally:
            c.rollback()
            c.autocommit = True
    return pd.DataFrame(rows, columns=cols)
