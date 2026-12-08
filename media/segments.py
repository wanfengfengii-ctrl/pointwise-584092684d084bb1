import sqlite3
from dataclasses import dataclass

from media.audio import encode_pcm, slice_audio
from media.catalog import get_recording, require_media_id
from media.eligibility import require_usable_recording
from media.frames import FrameSpan, validate_span


@dataclass(frozen=True)
class AudioSegment:
    recording: str
    span: FrameSpan
    pcm: bytes

    def document(self) -> dict:
        return {
            'frames': self.span.frames,
            'pcm': encode_pcm(self.pcm),
            'source': {'recording': self.recording, 'start': self.span.start, 'end': self.span.end},
        }


def create_segment_table(db: sqlite3.Connection) -> None:
    db.execute('''CREATE TABLE IF NOT EXISTS segments (
        id TEXT PRIMARY KEY, recording TEXT NOT NULL REFERENCES recordings(id),
        start INTEGER NOT NULL, end INTEGER NOT NULL,
        CHECK (0 <= start AND start < end)
    )''')


def read_source(db: sqlite3.Connection, recording_id: str, start: int, end: int) -> AudioSegment:
    recording = require_usable_recording(get_recording(db, recording_id))
    span = validate_span(start, end, recording.frames)
    return AudioSegment(recording.id, span, slice_audio(recording.pcm, span))


def register_segment(db: sqlite3.Connection, segment_id: str, recording_id: str,
                     start: int, end: int, *, keep_existing: bool = False) -> AudioSegment:
    require_media_id(segment_id)
    existing = _segment_spec(db, segment_id)
    if existing is not None and keep_existing:
        return read_source(db, *existing)
    segment = read_source(db, recording_id, start, end)
    if existing is None:
        db.execute('INSERT INTO segments VALUES (?, ?, ?, ?)', (segment_id, recording_id, start, end))
    elif existing != (recording_id, start, end):
        raise ValueError(f'conflicting segment id {segment_id}')
    return segment


def _segment_spec(db: sqlite3.Connection, segment_id: str) -> tuple | None:
    return db.execute(
        'SELECT recording, start, end FROM segments WHERE id = ?', (segment_id,)
    ).fetchone()


def read_segment(db: sqlite3.Connection, segment_id: str) -> AudioSegment:
    spec = _segment_spec(db, require_media_id(segment_id))
    if spec is None:
        raise KeyError(f'unknown segment {segment_id}')
    return read_source(db, *spec)
