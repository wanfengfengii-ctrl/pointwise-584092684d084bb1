import json
import sqlite3
from dataclasses import dataclass

from editor.stops import parse_stops, require_label


@dataclass(frozen=True)
class DraftRevision:
    guide: str
    revision: str
    stops: list

    def document(self) -> dict:
        return {'guide': self.guide, 'revision': self.revision, 'stops': self.stops}


def create_draft_tables(db: sqlite3.Connection) -> None:
    db.execute('''CREATE TABLE IF NOT EXISTS drafts (
        guide TEXT NOT NULL, revision TEXT NOT NULL, stops TEXT NOT NULL,
        PRIMARY KEY (guide, revision)
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS proofs (
        guide TEXT NOT NULL, revision TEXT NOT NULL, material TEXT NOT NULL,
        PRIMARY KEY (guide, revision),
        FOREIGN KEY (guide, revision) REFERENCES drafts(guide, revision)
    )''')


def _draft_row(db: sqlite3.Connection, guide: str, revision: str) -> tuple | None:
    return db.execute('SELECT stops FROM drafts WHERE guide = ? AND revision = ?', (guide, revision)).fetchone()


def save_draft(db: sqlite3.Connection, draft: DraftRevision, *, keep_existing: bool = False) -> DraftRevision:
    require_label(draft.guide, 'guide')
    require_label(draft.revision, 'revision')
    existing = _draft_row(db, draft.guide, draft.revision)
    if existing is not None and keep_existing:
        return DraftRevision(draft.guide, draft.revision, json.loads(existing[0]))
    parse_stops(draft.stops)
    encoded = json.dumps(draft.stops, sort_keys=True, allow_nan=False)
    if existing is None:
        db.execute('INSERT INTO drafts VALUES (?, ?, ?)', (draft.guide, draft.revision, encoded))
    elif existing[0] != encoded:
        raise ValueError(f'draft {draft.guide}/{draft.revision} already has fixed contents')
    return draft


def load_draft(db: sqlite3.Connection, guide: str, revision: str) -> DraftRevision:
    row = _draft_row(db, guide, revision)
    if row is None:
        raise KeyError(f'unknown draft {guide}/{revision}')
    return DraftRevision(guide, revision, json.loads(row[0]))


def save_proof(db: sqlite3.Connection, draft: DraftRevision, material: dict) -> None:
    encoded = json.dumps(material, sort_keys=True)
    db.execute('''INSERT INTO proofs VALUES (?, ?, ?)
        ON CONFLICT(guide, revision) DO NOTHING''', (draft.guide, draft.revision, encoded))
    if load_proof(db, draft.guide, draft.revision) != material:
        raise ValueError(f'proof contents changed for fixed revision {draft.guide}/{draft.revision}')


def load_proof(db: sqlite3.Connection, guide: str, revision: str) -> dict:
    row = db.execute('SELECT material FROM proofs WHERE guide = ? AND revision = ?', (guide, revision)).fetchone()
    if row is None:
        raise KeyError(f'no accepted proof for {guide}/{revision}')
    return json.loads(row[0])
