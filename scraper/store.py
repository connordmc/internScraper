"""SQLite-backed memory of seen listings — the daemon's diffing engine."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path

from .models import Listing

_SCHEMA = """
CREATE TABLE IF NOT EXISTS listings (
    fingerprint  TEXT PRIMARY KEY,
    company      TEXT NOT NULL,
    title        TEXT NOT NULL,
    apply_url    TEXT NOT NULL,
    location     TEXT DEFAULT '',
    posted_date  TEXT DEFAULT '',
    source_name  TEXT NOT NULL,
    first_seen   TEXT NOT NULL,
    last_seen    TEXT NOT NULL,
    active       INTEGER NOT NULL DEFAULT 1,
    raw_snippet  TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS runs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    source_name TEXT NOT NULL,
    ts          TEXT NOT NULL,
    n_seen      INTEGER NOT NULL DEFAULT 0,
    n_new       INTEGER NOT NULL DEFAULT 0,
    error       TEXT DEFAULT ''
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(_SCHEMA)
        self._migrate()
        self.conn.commit()

    def _migrate(self) -> None:
        # Add columns introduced after a DB was first created.
        cols = {r["name"] for r in self.conn.execute("PRAGMA table_info(listings)")}
        if "raw_snippet" not in cols:
            self.conn.execute("ALTER TABLE listings ADD COLUMN raw_snippet TEXT DEFAULT ''")

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def upsert(self, listings: Iterable[Listing]) -> list[Listing]:
        """Insert/update listings. Return the ones not seen before."""
        now = _now()
        new: list[Listing] = []
        cur = self.conn.cursor()
        for l in listings:
            row = cur.execute(
                "SELECT fingerprint FROM listings WHERE fingerprint = ?",
                (l.fingerprint,),
            ).fetchone()
            if row is None:
                l.first_seen = now
                l.last_seen = now
                cur.execute(
                    """INSERT INTO listings
                       (fingerprint, company, title, apply_url, location,
                        posted_date, source_name, first_seen, last_seen, active,
                        raw_snippet)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)""",
                    (l.fingerprint, l.company, l.title, l.apply_url, l.location,
                     l.posted_date, l.source_name, now, now, l.raw_snippet),
                )
                new.append(l)
            else:
                cur.execute(
                    "UPDATE listings SET last_seen = ?, active = 1 WHERE fingerprint = ?",
                    (now, l.fingerprint),
                )
        self.conn.commit()
        return new

    def mark_missing(self, source_name: str, present_fingerprints: Iterable[str]) -> int:
        """Deactivate active listings from a source that were not seen this cycle."""
        present = set(present_fingerprints)
        cur = self.conn.cursor()
        rows = cur.execute(
            "SELECT fingerprint FROM listings WHERE source_name = ? AND active = 1",
            (source_name,),
        ).fetchall()
        gone = [r["fingerprint"] for r in rows if r["fingerprint"] not in present]
        for fp in gone:
            cur.execute("UPDATE listings SET active = 0 WHERE fingerprint = ?", (fp,))
        self.conn.commit()
        return len(gone)

    def record_run(self, source_name: str, n_seen: int, n_new: int, error: str = "") -> None:
        self.conn.execute(
            "INSERT INTO runs (source_name, ts, n_seen, n_new, error) VALUES (?, ?, ?, ?, ?)",
            (source_name, _now(), n_seen, n_new, error),
        )
        self.conn.commit()

    def all_active(self) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM listings WHERE active = 1 ORDER BY company COLLATE NOCASE, title"
        ).fetchall()
        return [dict(r) for r in rows]

    def all_listings(self) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM listings ORDER BY company COLLATE NOCASE, title"
        ).fetchall()
        return [dict(r) for r in rows]

    def latest_errors(self) -> list[dict]:
        """Most recent run row per source, for the HTML footer."""
        rows = self.conn.execute(
            """SELECT r.source_name, r.ts, r.n_seen, r.n_new, r.error
               FROM runs r
               JOIN (SELECT source_name, MAX(id) AS mid FROM runs GROUP BY source_name) last
                 ON r.id = last.mid
               ORDER BY r.source_name"""
        ).fetchall()
        return [dict(r) for r in rows]
