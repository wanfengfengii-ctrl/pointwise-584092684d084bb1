import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass, replace

from play.choice import InvalidChoice, resolve_choice
from play.emission import make_emission
from play.install import load_installed_bundle
from play.journal import append_emission
from release.bundles import FrozenBundle


@dataclass(frozen=True)
class Session:
    id: str
    release_id: str
    stop_index: int
    phase: str
    offset: int

    @property
    def status(self) -> str:
        if self.phase == 'done':
            return 'completed'
        if self.phase == 'waiting':
            return 'waiting'
        if self.stop_index == self.offset == 0 and self.phase in ('linear', 'opening'):
            return 'ready'
        return 'playing'

    def document(self) -> dict:
        return {'session': self.id, 'release_id': self.release_id, 'status': self.status,
                'stop_index': self.stop_index, 'phase': self.phase, 'offset': self.offset}


@contextmanager
def session_transaction(db: sqlite3.Connection, *, write: bool):
    with db:
        db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        yield


def create_session_table(db: sqlite3.Connection) -> None:
    db.execute('''CREATE TABLE IF NOT EXISTS sessions (
        id TEXT PRIMARY KEY, release_id TEXT NOT NULL REFERENCES installed(release_id),
        stop_index INTEGER NOT NULL CHECK (stop_index >= 0),
        phase TEXT NOT NULL CHECK (phase IN ('opening', 'waiting', 'short', 'long', 'body', 'linear', 'done')),
        offset INTEGER NOT NULL CHECK (offset >= 0)
    )''')


def get_session(db: sqlite3.Connection, session_id: str) -> Session:
    row = db.execute('SELECT id, release_id, stop_index, phase, offset FROM sessions WHERE id = ?', (session_id,)).fetchone()
    if row is None:
        raise KeyError(f'unknown session {session_id}')
    return Session(*row)


def start_session(db: sqlite3.Connection, session_id: str, release_id: str) -> Session:
    if not isinstance(session_id, str) or not 1 <= len(session_id) <= 80:
        raise ValueError('session id must be nonempty text of at most 80 characters')
    bundle = load_installed_bundle(db, release_id)
    if db.execute('SELECT 1 FROM sessions WHERE id = ?', (session_id,)).fetchone() is not None:
        raise ValueError(f'session {session_id} already exists')
    phase = 'linear' if bundle.version == 1 else 'opening'
    db.execute('INSERT INTO sessions VALUES (?, ?, 0, ?, 0)', (session_id, release_id, phase))
    return Session(session_id, release_id, 0, phase, 0)


def _store_progress(db: sqlite3.Connection, session: Session) -> None:
    db.execute('UPDATE sessions SET stop_index = ?, phase = ?, offset = ? WHERE id = ?',
               (session.stop_index, session.phase, session.offset, session.id))


def _next_stop(session: Session, bundle: FrozenBundle) -> Session:
    stop_index = session.stop_index + 1
    phase = 'opening' if stop_index < len(bundle.stops) else 'done'
    return replace(session, stop_index=stop_index, phase=phase, offset=0)


def _after_block(session: Session, bundle: FrozenBundle, stop: dict) -> Session:
    if session.phase == 'linear':
        return replace(session, phase='done', offset=0)
    if session.phase == 'body':
        return _next_stop(session, bundle)
    if session.phase == 'opening' and stop['choices']:
        return replace(session, phase='waiting', offset=0)
    if stop['body']:
        return replace(session, phase='body', offset=0)
    return _next_stop(session, bundle)


def advance_session(db: sqlite3.Connection, session_id: str) -> dict:
    session = get_session(db, session_id)
    if session.phase == 'done':
        return {'status': 'completed', 'session': session.document()}
    bundle = load_installed_bundle(db, session.release_id)
    stop = {} if bundle.version == 1 else bundle.stops[session.stop_index]
    if session.phase == 'waiting':
        return {'status': 'waiting', 'session': session.document(), 'stop': stop['id'], 'options': sorted(stop['choices'])}
    if session.phase == 'linear':
        parts = bundle.linear
    elif session.phase in ('opening', 'body'):
        parts = stop[session.phase]
    else:
        parts = stop['choices'][session.phase]
    emission = make_emission(parts[session.offset])
    following = replace(session, offset=session.offset + 1)
    if following.offset == len(parts):
        following = _after_block(session, bundle, stop)
    row = append_emission(db, session.id, emission)
    _store_progress(db, following)
    return {'status': 'played', 'session': following.document(), 'emission': row}


def choose_in_session(db: sqlite3.Connection, session_id: str, selection: str) -> Session:
    session = get_session(db, session_id)
    if session.phase != 'waiting':
        raise InvalidChoice('session is not waiting for a choice')
    bundle = load_installed_bundle(db, session.release_id)
    stop = bundle.stops[session.stop_index]
    choice = resolve_choice(stop['choices'], selection)
    following = replace(session, phase=choice, offset=0)
    _store_progress(db, following)
    return following
