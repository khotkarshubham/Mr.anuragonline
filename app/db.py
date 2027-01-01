import sqlite3
from contextlib import contextmanager
from .config import get_settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS chats(id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL,
  summary TEXT NOT NULL DEFAULT '', summarized_upto INTEGER NOT NULL DEFAULT 0,
  updated TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS chat_profiles(
  chat_id TEXT PRIMARY KEY REFERENCES chats(id) ON DELETE CASCADE,
  settings TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY AUTOINCREMENT,
  chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
  role TEXT NOT NULL, content TEXT NOT NULL, context TEXT NOT NULL DEFAULT '', embedding BLOB);
CREATE TABLE IF NOT EXISTS chunks(id INTEGER PRIMARY KEY, source TEXT, text TEXT, embedding BLOB);
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE INDEX IF NOT EXISTS ix_msg ON messages(chat_id, id);
CREATE TABLE IF NOT EXISTS chat_imports(
  id TEXT PRIMARY KEY, chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
  filename TEXT NOT NULL, characters INTEGER NOT NULL DEFAULT 0, segments INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS archive_dynamics(
  import_id TEXT PRIMARY KEY REFERENCES chat_imports(id) ON DELETE CASCADE,
  version INTEGER NOT NULL, stats TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS import_segments(
  id INTEGER PRIMARY KEY AUTOINCREMENT, import_id TEXT NOT NULL REFERENCES chat_imports(id) ON DELETE CASCADE,
  chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE, seq INTEGER NOT NULL, text TEXT NOT NULL,
  UNIQUE(import_id,seq));
CREATE INDEX IF NOT EXISTS ix_import_chat ON import_segments(chat_id,id);
CREATE TABLE IF NOT EXISTS import_uploads(
  id TEXT PRIMARY KEY, chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
  filename TEXT NOT NULL, size INTEGER NOT NULL, touched REAL NOT NULL);

CREATE INDEX IF NOT EXISTS ix_chat ON chats(owner, updated);
"""

@contextmanager
def connect():
    con = sqlite3.connect(get_settings().db_path, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    try:
        with con:
            yield con
    finally:
        con.close()

def init():
    get_settings().db_path.parent.mkdir(parents=True, exist_ok=True)
    with connect() as con:
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript(SCHEMA)
        # FTS is optional: older SQLite builds still use bounded SQL LIKE retrieval.
        try:
            con.executescript("""
            CREATE VIRTUAL TABLE IF NOT EXISTS import_search USING fts5(text, chat_id UNINDEXED,
                content='import_segments', content_rowid='id');
            CREATE TRIGGER IF NOT EXISTS import_search_insert AFTER INSERT ON import_segments BEGIN
              INSERT INTO import_search(rowid,text,chat_id) VALUES(new.id,new.text,new.chat_id);
            END;
            CREATE TRIGGER IF NOT EXISTS import_search_delete AFTER DELETE ON import_segments BEGIN
              INSERT INTO import_search(import_search,rowid,text,chat_id) VALUES('delete',old.id,old.text,old.chat_id);
            END;
            """)
        except sqlite3.OperationalError:
            pass
        if "custom_title" not in {r["name"] for r in con.execute("PRAGMA table_info(chats)")}:
            con.execute("ALTER TABLE chats ADD COLUMN custom_title INTEGER NOT NULL DEFAULT 0")
