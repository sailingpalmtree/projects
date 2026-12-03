"""SQLite document storage with atomic optimistic-concurrency checks."""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


class Store:
    def __init__(self, path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("""
                CREATE TABLE IF NOT EXISTS canvases (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    document TEXT NOT NULL,
                    revision INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    @staticmethod
    def record(row):
        record = dict(row)
        record["document"] = json.loads(record["document"])
        return record

    def list(self):
        with self.connect() as connection:
            return [dict(row) for row in connection.execute("""
                SELECT id, name, revision, created_at, updated_at,
                       json_array_length(document, '$.nodes') AS node_count,
                       json_array_length(document, '$.edges') AS edge_count
                FROM canvases ORDER BY updated_at DESC, id
            """)]

    def get(self, canvas_id):
        with self.connect() as connection:
            row = connection.execute("SELECT * FROM canvases WHERE id = ?", (canvas_id,)).fetchone()
        if row is None:
            raise NotFound()
        return self.record(row)

    def create(self, document):
        canvas_id, now = str(uuid4()), timestamp()
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO canvases VALUES (?, ?, ?, 1, ?, ?)",
                (canvas_id, document["name"], json.dumps(document, allow_nan=False), now, now),
            )
        return self.get(canvas_id)

    def update(self, canvas_id, revision, document):
        with self.connect() as connection:
            cursor = connection.execute("""
                UPDATE canvases SET name = ?, document = ?, revision = revision + 1, updated_at = ?
                WHERE id = ? AND revision = ?
            """, (document["name"], json.dumps(document, allow_nan=False), timestamp(), canvas_id, revision))
            if cursor.rowcount != 1:
                self.check_missing_or_conflict(connection, canvas_id)
            # Read in the same transaction, not a later connection that could see another edit.
            return self.record(connection.execute("SELECT * FROM canvases WHERE id = ?", (canvas_id,)).fetchone())

    def delete(self, canvas_id, revision):
        with self.connect() as connection:
            cursor = connection.execute("DELETE FROM canvases WHERE id = ? AND revision = ?", (canvas_id, revision))
            if cursor.rowcount != 1:
                self.check_missing_or_conflict(connection, canvas_id)

    @staticmethod
    def check_missing_or_conflict(connection, canvas_id):
        if connection.execute("SELECT 1 FROM canvases WHERE id = ?", (canvas_id,)).fetchone() is None:
            raise NotFound()
        raise Conflict()
