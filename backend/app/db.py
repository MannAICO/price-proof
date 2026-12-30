"""The PostgreSQL database with pgvector (Neon on the live site)."""
from __future__ import annotations

from . import config

_ready = False


def on() -> bool:
    return bool(config.DATABASE_URL)


def connect():
    import psycopg
    global _ready
    c = psycopg.connect(config.DATABASE_URL, connect_timeout=10, autocommit=True)
    if not _ready:
        c.execute("CREATE EXTENSION IF NOT EXISTS vector")
        _ready = True
    return c
