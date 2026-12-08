import json
import sqlite3

from play.emission import make_emission
from release.bundles import FrozenBundle, decode_bundle, encode_bundle


def create_install_table(db: sqlite3.Connection) -> None:
    db.execute('''CREATE TABLE IF NOT EXISTS installed (
        release_id TEXT PRIMARY KEY, bundle TEXT NOT NULL
    )''')


def install_bundle(db: sqlite3.Connection, payload: dict, *, keep_existing: bool = False) -> FrozenBundle:
    bundle = decode_bundle(json.dumps(payload, allow_nan=False))
    row = db.execute('SELECT bundle FROM installed WHERE release_id = ?', (bundle.release_id,)).fetchone()
    if row is not None and keep_existing:
        return decode_bundle(row[0])
    for item in bundle.iter_items():
        make_emission(item)
    encoded = encode_bundle(bundle)
    if row is None:
        db.execute('INSERT INTO installed VALUES (?, ?)', (bundle.release_id, encoded))
    elif row[0] != encoded:
        raise ValueError(f'fixed package conflict for {bundle.release_id}')
    return bundle


def load_installed_bundle(db: sqlite3.Connection, release_id: str) -> FrozenBundle:
    row = db.execute('SELECT bundle FROM installed WHERE release_id = ?', (release_id,)).fetchone()
    if row is None:
        raise KeyError(f'unknown installed release {release_id}')
    return decode_bundle(row[0])
