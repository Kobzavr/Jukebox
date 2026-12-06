from contextlib import asynccontextmanager
from typing import AsyncIterator

import aiosqlite

from .config import DB_PATH


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS queue_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    track_id TEXT NOT NULL,
    url TEXT NOT NULL,
    title TEXT NOT NULL,
    artist TEXT NOT NULL,
    duration_sec INTEGER NOT NULL DEFAULT 0,
    thumbnail_url TEXT NOT NULL DEFAULT '',
    requested_by_device_id TEXT NOT NULL DEFAULT '',
    requested_by_name TEXT NOT NULL DEFAULT 'Гость',
    status TEXT NOT NULL DEFAULT 'queued',
    position INTEGER NOT NULL,
    votes_count INTEGER NOT NULL DEFAULT 0,
    file_path TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_queue_status_pos ON queue_items(status, position, id);
CREATE INDEX IF NOT EXISTS idx_queue_source_track ON queue_items(source, track_id);

CREATE TABLE IF NOT EXISTS votes (
    queue_item_id INTEGER NOT NULL,
    device_id TEXT NOT NULL,
    PRIMARY KEY (queue_item_id, device_id),
    FOREIGN KEY (queue_item_id) REFERENCES queue_items(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS play_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    track_id TEXT NOT NULL,
    url TEXT NOT NULL,
    title TEXT NOT NULL,
    artist TEXT NOT NULL,
    duration_sec INTEGER NOT NULL DEFAULT 0,
    thumbnail_url TEXT NOT NULL DEFAULT '',
    requested_by_device_id TEXT NOT NULL DEFAULT '',
    requested_by_name TEXT NOT NULL DEFAULT 'Гость',
    played_at TEXT NOT NULL,
    auto_dj INTEGER NOT NULL DEFAULT 0
);
"""


async def _configure_connection(conn: aiosqlite.Connection) -> None:
    conn.row_factory = aiosqlite.Row
    await conn.execute("PRAGMA journal_mode=WAL;")
    await conn.execute("PRAGMA synchronous=NORMAL;")
    await conn.execute("PRAGMA foreign_keys=ON;")
    await conn.execute("PRAGMA busy_timeout=5000;")


@asynccontextmanager
async def get_db() -> AsyncIterator[aiosqlite.Connection]:
    conn = await aiosqlite.connect(DB_PATH)
    try:
        await _configure_connection(conn)
        yield conn
    finally:
        await conn.close()


async def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    async with get_db() as db:
        await db.executescript(SCHEMA_SQL)
        await db.commit()


async def get_setting(key: str, default: str | None = None) -> str | None:
    async with get_db() as db:
        async with db.execute("SELECT value FROM settings WHERE key = ?", (key,)) as cursor:
            row = await cursor.fetchone()
            return row["value"] if row else default


async def set_setting(key: str, value: str) -> None:
    async with get_db() as db:
        await db.execute(
            """
            INSERT INTO settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (key, value),
        )
        await db.commit()


async def get_all_settings() -> dict[str, str]:
    async with get_db() as db:
        async with db.execute("SELECT key, value FROM settings") as cursor:
            rows = await cursor.fetchall()
            return {row["key"]: row["value"] for row in rows}
