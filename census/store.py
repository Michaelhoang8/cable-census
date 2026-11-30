"""Version-fenced local review decisions and immutable publication receipts."""

from contextlib import contextmanager
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import sqlite3
import uuid

from .source import canonical, decode, sha


def now():
    return datetime.now(timezone.utc).isoformat()


class Conflict(ValueError):
    pass


class OwnerLock:
    def __init__(self, path):
        self.file = path.open("a+b")
        self.file.seek(0, os.SEEK_END)
        if self.file.tell() == 0:
            self.file.write(b"1")
            self.file.flush()
        self.file.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self.file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            self.file.close()
            raise ValueError("Another service owns this review directory") from error

    def close(self):
        self.file.close()


class Store:
    def __init__(self, directory, world):
        self.directory = Path(directory).resolve()
        self.directory.mkdir(parents=True, exist_ok=True)
        self.owner = OwnerLock(self.directory / "owner.lock")
        self.world = world
        self.path = self.directory / "review.sqlite"
        try:
            with self.connection() as db:
                db.executescript("""
                    PRAGMA journal_mode=WAL;
                    CREATE TABLE IF NOT EXISTS workspace(id INTEGER PRIMARY KEY CHECK(id=1), snapshot TEXT NOT NULL, revision INTEGER NOT NULL);
                    CREATE TABLE IF NOT EXISTS decisions(asset_id TEXT PRIMARY KEY, payload BLOB NOT NULL, revision INTEGER NOT NULL);
                    CREATE TABLE IF NOT EXISTS events(revision INTEGER PRIMARY KEY, asset_id TEXT NOT NULL, payload BLOB NOT NULL, created_at TEXT NOT NULL);
                    CREATE TABLE IF NOT EXISTS requests(id TEXT PRIMARY KEY, body_sha256 TEXT NOT NULL, response BLOB NOT NULL);
                    CREATE TABLE IF NOT EXISTS publications(id TEXT PRIMARY KEY, revision INTEGER NOT NULL, receipt BLOB NOT NULL, state TEXT NOT NULL, detail TEXT NOT NULL, created_at TEXT NOT NULL, finished_at TEXT);
                """)
                db.execute(
                    "INSERT OR IGNORE INTO workspace VALUES(1,?,0)",
                    (world.source.snapshot,),
                )
                if (
                    db.execute("SELECT snapshot FROM workspace WHERE id=1").fetchone()[
                        0
                    ]
                    != world.source.snapshot
                ):
                    raise ValueError(
                        "Review directory belongs to another source snapshot; use a separate directory"
                    )
                db.commit()
        except Exception:
            self.owner.close()
            raise

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            yield db
        finally:
            db.close()

    def close(self):
        self.owner.close()

    def state(self, db=None):
        if db is None:
            with self.connection() as connection:
                connection.execute("BEGIN")
                return self.state(connection)
        workspace = db.execute("SELECT * FROM workspace WHERE id=1").fetchone()
        return {
            "schema": 1,
            "snapshot": workspace["snapshot"],
            "revision": workspace["revision"],
            "decisions": {
                row["asset_id"]: decode(row["payload"])
                for row in db.execute("SELECT * FROM decisions ORDER BY asset_id")
            },
        }

    def validate_envelope(self, value, fields):
        if not isinstance(value, dict) or set(value) != fields | {
            "request_id",
            "expected_revision",
            "snapshot",
        }:
            raise ValueError("Unexpected review request fields")
        if value["snapshot"] != self.world.source.snapshot:
            raise Conflict("Source snapshot changed")
        if (
            type(value["expected_revision"]) is not int
            or not 0 <= value["expected_revision"] <= 1_000_000
        ):
            raise ValueError("Expected revision must be a nonnegative integer")
        if not isinstance(value["request_id"], str) or not re.fullmatch(
            r"[a-f0-9]{32}", value["request_id"]
        ):
            raise ValueError("A new 32-character request ID is required")

    def previous(self, db, value):
        previous = db.execute(
            "SELECT * FROM requests WHERE id=?", (value["request_id"],)
        ).fetchone()
        if previous:
            if previous["body_sha256"] != sha(canonical(value)):
                raise Conflict(
                    "Request ID was already used with different content or revision"
                )
            return decode(previous["response"])
        if self.state(db)["revision"] != value["expected_revision"]:
            raise Conflict("Review revision changed; reload before saving this draft")
        return None

    def save(self, value):
        self.validate_envelope(value, {"asset_id", "status", "note", "proposed"})
        identifier = value["asset_id"]
        if not isinstance(identifier, str) or identifier not in self.world.signals:
            raise ValueError("Unknown signal asset")
        if not isinstance(value["status"], str) or value["status"] not in {
            "unreviewed",
            "needs_check",
            "keep",
            "propose",
        }:
            raise ValueError("Unknown review decision")
        if (
            not isinstance(value["note"], str)
            or len(value["note"]) > 1000
            or any(ord(c) < 32 and c != "\n" for c in value["note"])
        ):
            raise ValueError(
                "Review note must be at most 1000 characters without control codes"
            )
        proposed = value["proposed"]
        if value["status"] == "propose":
            if (
                not isinstance(proposed, list)
                or len(proposed) != 2
                or any(type(x) not in (int, float) for x in proposed)
                or len(value["note"].strip()) < 8
            ):
                raise ValueError(
                    "A coordinate proposal requires two finite metric values and an explanatory note"
                )
            self.world.inspect(identifier, proposed)
        elif proposed is not None:
            raise ValueError("Only a proposal decision may change review coordinates")
        payload = {
            "status": value["status"],
            "note": value["note"],
            "proposed": proposed,
        }
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            previous = self.previous(db, value)
            if previous is not None:
                return previous
            revision = value["expected_revision"] + 1
            db.execute(
                "INSERT INTO decisions VALUES(?,?,?) ON CONFLICT(asset_id) DO UPDATE SET payload=excluded.payload,revision=excluded.revision",
                (identifier, canonical(payload), revision),
            )
            db.execute(
                "INSERT INTO events VALUES(?,?,?,?)",
                (revision, identifier, canonical(payload), now()),
            )
            db.execute("UPDATE workspace SET revision=? WHERE id=1", (revision,))
            response = {
                "revision": revision,
                "asset_id": identifier,
                "decision": payload,
            }
            db.execute(
                "INSERT INTO requests VALUES(?,?,?)",
                (value["request_id"], sha(canonical(value)), canonical(response)),
            )
            db.commit()
            return response

    def publish(self, value, method):
        self.validate_envelope(value, set())
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            previous = self.previous(db, value)
            if previous is not None:
                return previous
            active = db.execute(
                "SELECT id FROM publications WHERE state IN ('queued','running')"
            ).fetchone()
            if active:
                raise Conflict("Another handoff is already being built")
            if db.execute("SELECT count(*) FROM publications").fetchone()[0] >= 40:
                raise ValueError(
                    "This bounded review directory already contains 40 handoff attempts"
                )
            receipt = {**self.state(db), "implementation": method}
            identifier = uuid.uuid4().hex
            db.execute(
                "INSERT INTO publications VALUES(?,?,?,'queued','Waiting for local GIS writer',?,NULL)",
                (identifier, receipt["revision"], canonical(receipt), now()),
            )
            response = {"publication_id": identifier, "revision": receipt["revision"]}
            db.execute(
                "INSERT INTO requests VALUES(?,?,?)",
                (value["request_id"], sha(canonical(value)), canonical(response)),
            )
            db.commit()
            return response

    def publication(self, identifier):
        with self.connection() as db:
            row = db.execute(
                "SELECT * FROM publications WHERE id=?", (identifier,)
            ).fetchone()
            if row is None:
                raise KeyError("Unknown handoff")
            return {**dict(row), "receipt": decode(row["receipt"])}

    def publications(self):
        with self.connection() as db:
            return [
                dict(row)
                for row in db.execute(
                    "SELECT id,revision,state,detail,created_at,finished_at FROM publications ORDER BY created_at DESC"
                )
            ]

    def transition(self, identifier, state, detail):
        if state not in {"running", "completed", "failed", "interrupted"}:
            raise ValueError("Unsupported handoff state")
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT state FROM publications WHERE id=?", (identifier,)
            ).fetchone()
            if row is None or row[0] not in {"queued", "running"}:
                raise Conflict("Handoff is already terminal")
            db.execute(
                "UPDATE publications SET state=?,detail=?,finished_at=? WHERE id=?",
                (state, detail, None if state == "running" else now(), identifier),
            )
            db.commit()
