"""SQLite storage for API keys and usage. Keys are stored only as SHA-256 hashes."""
import hashlib
import secrets
import sqlite3
import time

from .config import DATA_DIR

DB_PATH = DATA_DIR / "snapie-whisper.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS keys (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    prefix      TEXT NOT NULL,
    hash        TEXT NOT NULL UNIQUE,
    created_at  INTEGER NOT NULL,
    revoked_at  INTEGER
);
CREATE TABLE IF NOT EXISTS usage (
    id                  INTEGER PRIMARY KEY,
    key_id              INTEGER NOT NULL REFERENCES keys(id),
    ts                  INTEGER NOT NULL,
    audio_seconds       REAL NOT NULL,
    processing_seconds  REAL NOT NULL,
    model               TEXT NOT NULL,
    language            TEXT
);
CREATE INDEX IF NOT EXISTS usage_key_ts ON usage(key_id, ts);
"""


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    return conn


def hash_key(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def create_key(name: str) -> tuple[int, str]:
    raw = "sk_" + secrets.token_urlsafe(32)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO keys (name, prefix, hash, created_at) VALUES (?, ?, ?, ?)",
            (name, raw[:10], hash_key(raw), int(time.time())),
        )
    return cur.lastrowid, raw


def find_key(raw: str):
    with connect() as conn:
        return conn.execute("SELECT * FROM keys WHERE hash = ?", (hash_key(raw),)).fetchone()


def get_key(key_id: int):
    with connect() as conn:
        return conn.execute("SELECT * FROM keys WHERE id = ?", (key_id,)).fetchone()


def list_keys():
    with connect() as conn:
        return conn.execute("SELECT * FROM keys ORDER BY id").fetchall()


def revoke_key(key_id: int) -> bool:
    with connect() as conn:
        cur = conn.execute(
            "UPDATE keys SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL",
            (int(time.time()), key_id),
        )
    return cur.rowcount == 1


def record_usage(key_id: int, audio_s: float, proc_s: float, model: str, language: str | None):
    with connect() as conn:
        conn.execute(
            "INSERT INTO usage (key_id, ts, audio_seconds, processing_seconds, model, language)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (key_id, int(time.time()), audio_s, proc_s, model, language),
        )


def usage_summary(since_ts: int):
    with connect() as conn:
        return conn.execute(
            """SELECT k.id, k.name, COUNT(u.id) AS requests,
                      COALESCE(SUM(u.audio_seconds), 0) AS audio_seconds,
                      COALESCE(SUM(CASE WHEN u.model NOT LIKE 'groq:%' THEN u.processing_seconds END), 0)
                          AS processing_seconds,
                      COALESCE(SUM(CASE WHEN u.model LIKE 'groq:%' THEN u.audio_seconds END), 0)
                          AS groq_seconds
               FROM keys k LEFT JOIN usage u ON u.key_id = k.id AND u.ts >= ?
               GROUP BY k.id ORDER BY audio_seconds DESC""",
            (since_ts,),
        ).fetchall()
