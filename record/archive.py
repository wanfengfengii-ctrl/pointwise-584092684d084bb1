import json
import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class ArchivedSession:
    id: str
    document: dict


def create_archive_table(db: sqlite3.Connection) -> None:
    db.execute('''CREATE TABLE IF NOT EXISTS archives (
        session TEXT PRIMARY KEY, payload TEXT NOT NULL
    )''')


def _find_archive(db: sqlite3.Connection, session_id: str) -> ArchivedSession | None:
    row = db.execute('SELECT payload FROM archives WHERE session = ?', (session_id,)).fetchone()
    if row is None:
        return None
    return ArchivedSession(session_id, json.loads(row[0]))


def store_archive(db: sqlite3.Connection, payload: dict) -> ArchivedSession:
    session_id = payload.get('session')
    if not isinstance(session_id, str) or not session_id or payload.get('version') not in (1, 2):
        raise ValueError('invalid archive envelope')
    archive = _find_archive(db, session_id)
    if archive is not None:
        return archive
    db.execute('INSERT INTO archives VALUES (?, ?)', (session_id, json.dumps(payload, sort_keys=True)))
    return ArchivedSession(session_id, payload)


def load_archive(db: sqlite3.Connection, session_id: str) -> ArchivedSession:
    archive = _find_archive(db, session_id)
    if archive is None:
        raise KeyError(session_id)
    return archive
