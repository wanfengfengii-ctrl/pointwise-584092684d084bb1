import sqlite3

from release.bundles import FrozenBundle
from release.catalog import get_release


def create_pickup_table(db: sqlite3.Connection) -> None:
    db.execute('''CREATE TABLE IF NOT EXISTS pickups (
        number INTEGER PRIMARY KEY, release_id TEXT NOT NULL REFERENCES releases(id)
    )''')


def pickup_bundle(db: sqlite3.Connection, release_id: str) -> FrozenBundle:
    release = get_release(db, release_id)
    db.execute('INSERT INTO pickups (release_id) VALUES (?)', (release.id,))
    return release.bundle


def list_pickups(db: sqlite3.Connection, release_id: str) -> list[int]:
    release = get_release(db, release_id)
    return [row[0] for row in db.execute(
        'SELECT number FROM pickups WHERE release_id = ? ORDER BY number', (release.id,)
    )]
