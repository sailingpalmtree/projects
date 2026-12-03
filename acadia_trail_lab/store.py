"""Small, local SQLite store. No accounts, analytics, or parent reporting."""

from contextlib import contextmanager
import datetime as dt
import json
from pathlib import Path
import sqlite3


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS work (
                    lesson TEXT NOT NULL, language TEXT NOT NULL, code TEXT NOT NULL,
                    checkpoint TEXT, completed_at TEXT, guided INTEGER NOT NULL DEFAULT 0,
                    reflection TEXT NOT NULL DEFAULT 'practicing', updated_at TEXT NOT NULL,
                    restored INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (lesson, language)
                );
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY, lesson TEXT NOT NULL, language TEXT NOT NULL,
                    code TEXT NOT NULL, created_at TEXT NOT NULL, result TEXT
                );
                CREATE TABLE IF NOT EXISTS journal (
                    id TEXT PRIMARY KEY, payload TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS routes (
                    id TEXT PRIMARY KEY, payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS chat (
                    id INTEGER PRIMARY KEY, lesson TEXT, language TEXT, role TEXT,
                    content TEXT, created_at TEXT, mode TEXT NOT NULL DEFAULT 'guide'
                );
            """)
            if "mode" not in {row["name"] for row in db.execute("PRAGMA table_info(chat)")}:
                db.execute("ALTER TABLE chat ADD COLUMN mode TEXT NOT NULL DEFAULT 'guide'")
            if "restored" not in {row["name"] for row in db.execute("PRAGMA table_info(work)")}:
                db.execute("ALTER TABLE work ADD COLUMN restored INTEGER NOT NULL DEFAULT 0")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def all_work(self):
        with self.connect() as db:
            return [dict(row) for row in db.execute("SELECT * FROM work")]

    def save_draft(self, lesson, language, code):
        with self.connect() as db:
            db.execute("""
                INSERT INTO work(lesson,language,code,updated_at) VALUES(?,?,?,?)
                ON CONFLICT(lesson,language) DO UPDATE SET code=excluded.code,updated_at=excluded.updated_at
            """, (lesson, language, code, now()))

    def guided(self, lesson, language, starter):
        with self.connect() as db:
            db.execute("""
                INSERT INTO work(lesson,language,code,guided,updated_at) VALUES(?,?,?,1,?)
                ON CONFLICT(lesson,language) DO UPDATE SET guided=1
            """, (lesson, language, starter, now()))

    def finalize(self, id, result):
        with self.connect() as db:
            row = db.execute("SELECT * FROM runs WHERE id=?", (id,)).fetchone()
            if not row:
                raise ValueError("Run not found")
            if row["result"]:
                return json.loads(row["result"])
            db.execute("UPDATE runs SET result=? WHERE id=?", (json.dumps(result), id))
            if result.get("status") == "passed":
                db.execute("""
                    INSERT INTO work(lesson,language,code,checkpoint,completed_at,updated_at)
                    VALUES(?,?,?,?,?,?)
                    ON CONFLICT(lesson,language) DO UPDATE SET
                        checkpoint=excluded.checkpoint,completed_at=excluded.completed_at,
                        updated_at=excluded.updated_at,restored=0
                """, (row["lesson"], row["language"], row["code"], row["code"], now(), now()))
        return result

    def setting(self, key, default=None):
        with self.connect() as db:
            row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
            return json.loads(row["value"]) if row else default

    def set_setting(self, key, value):
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (key, json.dumps(value)))

    def journal(self):
        with self.connect() as db:
            return [json.loads(row["payload"]) for row in db.execute("SELECT * FROM journal ORDER BY updated_at DESC")]

    def routes(self):
        with self.connect() as db:
            return [json.loads(row["payload"]) for row in db.execute("SELECT * FROM routes")]

    def chat(self, lesson, language):
        with self.connect() as db:
            return [dict(row) for row in db.execute(
                "SELECT role,content,mode FROM (SELECT * FROM chat WHERE lesson=? AND language=? ORDER BY id DESC LIMIT 20) ORDER BY id",
                (lesson, language))]

    def add_chat(self, lesson, language, role, content, mode="guide"):
        with self.connect() as db:
            db.execute("INSERT INTO chat(lesson,language,role,content,created_at,mode) VALUES(?,?,?,?,?,?)",
                       (lesson, language, role, content, now(), mode))

    def export(self):
        return {
            "format": "fieldwork-backup-v1", "exported_at": now(),
            "work": self.all_work(), "journal": self.journal(), "routes": self.routes(),
            "preferences": self.setting("preferences", {}),
        }
