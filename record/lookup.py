import sqlite3

from record.archive import load_archive


class UnknownArchivedSession(KeyError):
    pass


def lookup_session(db: sqlite3.Connection, session_id: str) -> dict:
    try:
        archive = load_archive(db, session_id)
    except KeyError as exc:
        raise UnknownArchivedSession(f'no archived session {session_id}') from exc
    return archive.document
