import sqlite3
from dataclasses import dataclass

from editor.drafts import load_proof


class UnapprovedRevision(ValueError):
    pass


@dataclass(frozen=True)
class Approval:
    id: str
    guide: str
    revision: str


def create_approval_table(db: sqlite3.Connection) -> None:
    db.execute('''CREATE TABLE IF NOT EXISTS approvals (
        number INTEGER PRIMARY KEY, guide TEXT NOT NULL, revision TEXT NOT NULL,
        UNIQUE (guide, revision),
        FOREIGN KEY (guide, revision) REFERENCES proofs(guide, revision)
    )''')


def find_approval(db: sqlite3.Connection, guide: str, revision: str) -> Approval | None:
    row = db.execute('SELECT number FROM approvals WHERE guide = ? AND revision = ?', (guide, revision)).fetchone()
    if row is None:
        return None
    return Approval(f'A{row[0]}', guide, revision)


def record_approval(db: sqlite3.Connection, guide: str, revision: str) -> Approval:
    load_proof(db, guide, revision)
    existing = find_approval(db, guide, revision)
    if existing is not None:
        return existing
    cursor = db.execute('INSERT INTO approvals (guide, revision) VALUES (?, ?)', (guide, revision))
    return Approval(f'A{cursor.lastrowid}', guide, revision)


def require_approval(db: sqlite3.Connection, guide: str, revision: str, approval_id: str) -> Approval:
    approval = find_approval(db, guide, revision)
    if approval is None or approval.id != approval_id:
        raise UnapprovedRevision(f'approval does not cover {guide}/{revision}')
    return approval
