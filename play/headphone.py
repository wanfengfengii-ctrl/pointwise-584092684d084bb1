import sqlite3
import struct
from contextlib import closing, contextmanager
from pathlib import Path
from typing import NamedTuple


class PortUnavailable(OSError):
    pass


class ReplyLost(PortUnavailable):
    pass


class StaleCommand(ValueError):
    pass


class Observation(NamedTuple):
    generation: int
    played: int
    tail: int


class HeadphonePort:
    def __init__(self, path):
        self.path = Path(path).resolve()

    @contextmanager
    def _transaction(self, *, write=True):
        uri = self.path.as_uri() + "?mode=rw"
        try:
            connection = sqlite3.connect(uri, uri=True, isolation_level=None)
        except sqlite3.OperationalError as exc:
            raise PortUnavailable("headphone database is unavailable") from exc
        with closing(connection), connection:
            connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield connection

    @staticmethod
    def _state(db):
        generation, played, queue = db.execute(
            "SELECT generation, played, queue FROM device WHERE id = 1"
        ).fetchone()
        return Observation(generation, played, played + len(queue) // 2), queue

    @staticmethod
    def _require_link(db):
        online, = db.execute("SELECT online FROM device WHERE id = 1").fetchone()
        if not online:
            raise PortUnavailable("headphone link is down")

    @staticmethod
    def _append(db, observation, queue, pcm):
        db.execute("UPDATE device SET queue = ? WHERE id = 1", (queue + pcm,))
        return observation._replace(tail=observation.tail + len(pcm) // 2)

    @staticmethod
    def _discard(db, observation):
        db.execute("UPDATE device SET generation = generation + 1, queue = ? WHERE id = 1", (b"",))
        return Observation(observation.generation + 1, observation.played, observation.played)

    def read(self):
        with self._transaction(write=False) as db:
            self._require_link(db)
            return self._state(db)[0]

    def enqueue(self, generation, tail, pcm):
        if not isinstance(pcm, bytes) or not pcm or len(pcm) % 2:
            raise ValueError("expected nonempty signed 16-bit PCM")
        with self._transaction() as db:
            self._require_link(db)
            observation, queue = self._state(db)
            if (generation, tail) != (observation.generation, observation.tail):
                raise StaleCommand("generation or queue tail changed")
            fault, = db.execute("SELECT fault FROM device WHERE id = 1").fetchone()
            db.execute("UPDATE device SET fault = NULL WHERE id = 1")
            if fault == "delay":
                db.execute("INSERT INTO delayed VALUES (1, ?, ?, ?)", (generation, tail, pcm))
            else:
                observation = self._append(db, observation, queue, pcm)
        if fault is not None:
            raise ReplyLost("headphone reply lost")
        return observation

    def fence(self, generation):
        with self._transaction() as db:
            self._require_link(db)
            observation, _ = self._state(db)
            if generation != observation.generation:
                raise StaleCommand("generation changed")
            return self._discard(db, observation)


class HeadphoneBench:
    def __init__(self, path, *, initial_played=0):
        self.port = HeadphonePort(path)
        with closing(sqlite3.connect(self.port.path)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS device ("
                "id INTEGER PRIMARY KEY CHECK (id = 1), generation INTEGER NOT NULL, "
                "played INTEGER NOT NULL, queue BLOB NOT NULL, online INTEGER NOT NULL, fault TEXT)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS delayed ("
                "id INTEGER PRIMARY KEY CHECK (id = 1), generation INTEGER NOT NULL, "
                "tail INTEGER NOT NULL, pcm BLOB NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS audible ("
                "frame INTEGER PRIMARY KEY, generation INTEGER NOT NULL, sample INTEGER NOT NULL)"
            )
            db.execute("INSERT OR IGNORE INTO device VALUES (1, 1, ?, ?, 1, NULL)", (initial_played, b""))

    def set_online(self, online):
        with self.port._transaction() as db:
            db.execute("UPDATE device SET online = ? WHERE id = 1", (bool(online),))

    def _arm(self, fault):
        with self.port._transaction() as db:
            armed, = db.execute("SELECT fault FROM device WHERE id = 1").fetchone()
            if armed is not None or (fault == "delay" and db.execute("SELECT 1 FROM delayed").fetchone()):
                raise ValueError("finish the previous fault before arming another")
            db.execute("UPDATE device SET fault = ? WHERE id = 1", (fault,))

    def lose_reply(self):
        self._arm("lost")

    def delay_send(self):
        self._arm("delay")

    def deliver_delayed(self):
        with self.port._transaction() as db:
            self.port._require_link(db)
            command = db.execute("SELECT generation, tail, pcm FROM delayed WHERE id = 1").fetchone()
            if command is None:
                raise ValueError("no delayed command")
            generation, tail, pcm = command
            db.execute("DELETE FROM delayed WHERE id = 1")
            observation, queue = self.port._state(db)
            if (generation, tail) != (observation.generation, observation.tail):
                return False
            self.port._append(db, observation, queue, pcm)
            return True

    def power_cycle(self):
        with self.port._transaction() as db:
            return self.port._discard(db, self.port._state(db)[0])

    def consume(self, count):
        if type(count) is not int or count < 0:
            raise ValueError("count must be a nonnegative integer")
        with self.port._transaction() as db:
            observation, queue = self.port._state(db)
            stop = min(count * 2, len(queue))
            db.executemany("INSERT INTO audible VALUES (?, ?, ?)", (
                (observation.played + offset, observation.generation, sample)
                for offset, (sample,) in enumerate(struct.iter_unpack("<h", queue[:stop]))
            ))
            frames = stop // 2
            db.execute("UPDATE device SET played = played + ?, queue = ? WHERE id = 1", (frames, queue[stop:]))
            return frames

    def output(self):
        with self.port._transaction(write=False) as db:
            return db.execute("SELECT generation, frame, sample FROM audible ORDER BY frame").fetchall()
