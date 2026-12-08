import sqlite3
from dataclasses import dataclass

from media.frames import count_frames


@dataclass(frozen=True)
class Recording:
    id: str
    pcm: bytes
    frames: int
    usable: bool

    def metadata(self) -> dict:
        return {'id': self.id, 'frames': self.frames, 'usable': self.usable}


def require_media_id(value: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 80 or '/' in value:
        raise ValueError('media id must be nonempty text without slashes, at most 80 characters')
    return value


def create_recording_table(db: sqlite3.Connection) -> None:
    db.execute('''CREATE TABLE IF NOT EXISTS recordings (
        id TEXT PRIMARY KEY, pcm BLOB NOT NULL,
        frames INTEGER NOT NULL CHECK (frames > 0),
        usable INTEGER NOT NULL CHECK (usable IN (0, 1))
    )''')


def _find_recording(db: sqlite3.Connection, recording_id: str) -> Recording | None:
    row = db.execute(
        'SELECT id, pcm, frames, usable FROM recordings WHERE id = ?', (recording_id,)
    ).fetchone()
    if row is None:
        return None
    return Recording(row[0], row[1], row[2], bool(row[3]))


def register_recording(db: sqlite3.Connection, recording_id: str, pcm: bytes,
                       usable: bool = True, *, keep_existing: bool = False) -> Recording:
    require_media_id(recording_id)
    existing = _find_recording(db, recording_id)
    if existing is not None and keep_existing:
        return existing
    frames = count_frames(pcm)
    if frames == 0 or type(usable) is not bool:
        raise ValueError('recording requires at least one frame and a boolean usable flag')
    candidate = Recording(recording_id, pcm, frames, usable)
    if existing is not None:
        if existing != candidate:
            raise ValueError(f'conflicting recording id {recording_id}')
        return existing
    db.execute('INSERT INTO recordings VALUES (?, ?, ?, ?)', (recording_id, pcm, frames, usable))
    return candidate


def get_recording(db: sqlite3.Connection, recording_id: str) -> Recording:
    recording = _find_recording(db, require_media_id(recording_id))
    if recording is None:
        raise KeyError(f'unknown recording {recording_id}')
    return recording
