import json
import sqlite3

from play.emission import Emission


def create_journal_table(db: sqlite3.Connection) -> None:
    db.execute('''CREATE TABLE IF NOT EXISTS journal (
        session TEXT NOT NULL REFERENCES sessions(id), seq INTEGER NOT NULL,
        position TEXT NOT NULL, frames INTEGER NOT NULL CHECK (frames > 0),
        pcm TEXT NOT NULL, source TEXT NOT NULL,
        PRIMARY KEY (session, seq), UNIQUE (session, position)
    )''')


def append_emission(db: sqlite3.Connection, session_id: str, emission: Emission) -> dict:
    seq = db.execute('SELECT COALESCE(MAX(seq), 0) + 1 FROM journal WHERE session = ?', (session_id,)).fetchone()[0]
    db.execute('INSERT INTO journal VALUES (?, ?, ?, ?, ?, ?)',
               (session_id, seq, emission.position, emission.frames, emission.pcm, json.dumps(emission.source, sort_keys=True)))
    return {'seq': seq, **emission.document()}


def read_emissions(db: sqlite3.Connection, session_id: str) -> list[dict]:
    rows = db.execute('''SELECT seq, position, frames, pcm, source FROM journal
        WHERE session = ? ORDER BY seq''', (session_id,))
    return [{'seq': seq, 'position': position, 'frames': frames, 'pcm': pcm, 'source': json.loads(source)}
            for seq, position, frames, pcm, source in rows]
