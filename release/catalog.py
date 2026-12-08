import sqlite3
from dataclasses import dataclass

from release.bundles import FrozenBundle, build_bundle, decode_bundle, encode_bundle
from release.snapshot import capture_approved_snapshot


@dataclass(frozen=True)
class Release:
    id: str
    guide: str
    revision: str
    approval: str
    bundle: FrozenBundle

    def metadata(self) -> dict:
        return {'release_id': self.id, 'guide': self.guide, 'revision': self.revision, 'approval': self.approval}


def create_release_table(db: sqlite3.Connection) -> None:
    db.execute('''CREATE TABLE IF NOT EXISTS releases (
        number INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE,
        guide TEXT NOT NULL, revision TEXT NOT NULL, approval TEXT NOT NULL, bundle TEXT NOT NULL,
        FOREIGN KEY (guide, revision) REFERENCES approvals(guide, revision)
    )''')


def issue_release(db: sqlite3.Connection, guide: str, revision: str, approval_id: str) -> Release:
    snapshot = capture_approved_snapshot(db, guide, revision, approval_id)
    number = db.execute('SELECT COALESCE(MAX(number), 0) + 1 FROM releases').fetchone()[0]
    release_id = f'R{number}'
    bundle = build_bundle(snapshot, release_id)
    db.execute('INSERT INTO releases VALUES (?, ?, ?, ?, ?, ?)',
               (number, release_id, guide, revision, approval_id, encode_bundle(bundle)))
    return Release(release_id, guide, revision, approval_id, bundle)


def get_release(db: sqlite3.Connection, release_id: str) -> Release:
    row = db.execute('SELECT id, guide, revision, approval, bundle FROM releases WHERE id = ?', (release_id,)).fetchone()
    if row is None:
        raise KeyError(f'unknown release {release_id}')
    return Release(*row[:4], decode_bundle(row[4]))
