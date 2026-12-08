import sqlite3

from play.install import load_installed_bundle
from play.journal import read_emissions
from play.session import get_session
from record.archive import load_archive, store_archive
from record.provenance import build_provenance_list


class SessionNotCompleted(ValueError):
    pass


def close_session(db: sqlite3.Connection, session_id: str) -> dict:
    try:
        return load_archive(db, session_id).document
    except KeyError:
        pass
    session = get_session(db, session_id)
    if session.status != 'completed':
        raise SessionNotCompleted(f'session {session_id} has not completed')
    emissions = read_emissions(db, session_id)
    bundle = load_installed_bundle(db, session.release_id)
    provenance = build_provenance_list(bundle, emissions)
    return store_archive(db, {
        'version': 2, 'session': session.id, 'release_id': session.release_id,
        'emissions': emissions, 'provenance': provenance,
    }).document
