import json, sqlite3, os
from .schemes import SCHEMES

DB_PATH = os.environ.get("SCHEMESENSE_DB", os.path.join(os.path.dirname(__file__), "..", "schemesense.db"))


def conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def init():
    c = conn()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS schemes (id TEXT PRIMARY KEY, body TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, user TEXT, scheme_id TEXT, result TEXT, evidence TEXT, prev_hash TEXT, hash TEXT);
    CREATE TABLE IF NOT EXISTS guidelines (id INTEGER PRIMARY KEY AUTOINCREMENT, scheme_id TEXT, version TEXT, ts TEXT, text TEXT, rules TEXT);
    """)
    cols = {r["name"] for r in c.execute("PRAGMA table_info(audit)")}
    for col in ("prev_hash", "hash"):            # databases made before the hash chain existed
        if col not in cols:
            c.execute(f"ALTER TABLE audit ADD COLUMN {col} TEXT")
    c.execute("DELETE FROM schemes")                 # the catalogue always comes from schemes.py
    for s in SCHEMES:
        c.execute("INSERT OR REPLACE INTO schemes (id, body) VALUES (?, ?)", (s["id"], json.dumps(s, ensure_ascii=False)))
    c.commit()
    c.close()


def schemes():
    c = conn()
    rows = [json.loads(r["body"]) for r in c.execute("SELECT body FROM schemes ORDER BY rowid")]
    c.close()
    return rows
