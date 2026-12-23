"""Past conversations and the user's lists, in one SQLite file on this computer.

Conversations are kept so "what did we say about the boiler?" has an answer in a
later session. They are deleted after KEEP_DAYS, or at once from the Memory panel.
"""
from __future__ import annotations

import re
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

DB = Path(__file__).resolve().parent / "chase.db"
KEEP_DAYS = 90
_STAMP = "%Y-%m-%d %H:%M:%S"


def _open():
    db = sqlite3.connect(DB, timeout=5)
    db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS said USING fts5("
               "at UNINDEXED, who UNINDEXED, text, tokenize='porter unicode61')")
    db.execute("CREATE TABLE IF NOT EXISTS items (id INTEGER PRIMARY KEY, list TEXT, text TEXT)")
    return closing(db)


# ── Conversations ─────────────────────────────────────────────────────────────

def log_turn(who: str, text: str) -> None:
    """Never raises: failing to keep a transcript must not end a conversation."""
    try:
        now = datetime.now()
        with _open() as db, db:
            db.execute("INSERT INTO said VALUES (?, ?, ?)", (now.strftime(_STAMP), who, text))
            db.execute("DELETE FROM said WHERE at < ?",
                       ((now - timedelta(days=KEEP_DAYS)).strftime(_STAMP),))
    except sqlite3.Error as e:
        print(f"[Memory] Conversation not saved: {e}")


def search_conversations(query: str = "", date: str = "", limit: int = 6) -> str:
    """Matching lines, each with the line after it (usually the answer)."""
    words = re.findall(r"\w+", query or "")
    date  = date if re.fullmatch(r"\d{4}-\d\d-\d\d", date or "") else ""
    if not words and not date:
        return ""
    # The last two minutes are the conversation the question itself is part of.
    where, args = "at < ? AND at LIKE ?", [
        (datetime.now() - timedelta(minutes=2)).strftime(_STAMP), f"{date}%"]
    with _open() as db:
        if words:
            hits = db.execute(
                f"SELECT rowid FROM said WHERE said MATCH ? AND {where} ORDER BY rank LIMIT ?",
                [" OR ".join(f'"{w}"' for w in words), *args, limit]).fetchall()
            ids = sorted({i for (r,) in hits for i in (r, r + 1)})
        else:
            ids = [r for (r,) in db.execute(
                f"SELECT rowid FROM said WHERE {where} ORDER BY rowid LIMIT 40", args)]
        rows = [db.execute("SELECT at, who, text FROM said WHERE rowid = ?", (i,)).fetchone()
                for i in ids]
    return "\n".join(f"[{r[0][:16]}] {r[1]}: {r[2][:300]}" for r in rows if r)


def count_conversations() -> int:
    with _open() as db:
        return db.execute("SELECT count(*) FROM said").fetchone()[0]


def clear_conversations() -> None:
    """VACUUM, so the words are gone from the file and not just from the index."""
    with _open() as db:
        with db:
            db.execute("DROP TABLE said")
        db.execute("VACUUM")


# ── Lists ─────────────────────────────────────────────────────────────────────

def add_items(name: str, texts: list[str]) -> list[int]:
    with _open() as db, db:
        return [db.execute("INSERT INTO items (list, text) VALUES (?, ?)", (name, t)).lastrowid
                for t in texts]


def get_items(name: str = "") -> list[tuple[int, str, str]]:
    with _open() as db:
        return db.execute("SELECT id, list, text FROM items WHERE ? IN ('', list) ORDER BY list, id",
                          (name,)).fetchall()


def remove_items(ids: list[int]) -> None:
    with _open() as db, db:
        db.executemany("DELETE FROM items WHERE id = ?", [(i,) for i in ids])


def restore_items(rows: list[tuple[int, str, str]]) -> None:
    with _open() as db, db:
        db.executemany("INSERT OR IGNORE INTO items VALUES (?, ?, ?)", rows)
