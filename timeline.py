"""Durable, worker-local conversation history. Never a permission store."""
import json
import sqlite3
from datetime import datetime, timezone
import uuid

MAX_NOTE = 800
CONTEXT_CHARS = 1200
MAX_RECENT = 8

def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS worker_timeline (
        seq INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL,
        kind TEXT NOT NULL, session TEXT, job TEXT, detail TEXT NOT NULL
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS worker_identity (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1), conversation_id TEXT NOT NULL
    )""")
    db.execute("INSERT OR IGNORE INTO worker_identity VALUES (1, ?)", (uuid.uuid4().hex,))
    db.execute("CREATE INDEX IF NOT EXISTS timeline_kind_seq ON worker_timeline(kind, seq)")

def event(db, kind, *, session=None, job=None, detail=None):
    db.execute("INSERT INTO worker_timeline(at,kind,session,job,detail) VALUES(?,?,?,?,?)",
               (datetime.now(timezone.utc).isoformat(),kind,session,job,
                json.dumps(detail or {}, ensure_ascii=True, separators=(",", ":"))))

def note(db, text):
    text = text.strip()
    if not text or len(text) > MAX_NOTE or any(ord(c)<32 and c not in ('\n','\t') for c in text):
        raise ValueError("Memory note must contain 1–800 characters of redacted text.")
    event(db, "owner_note", detail={"text": text})

def conversation_id(db):
    return db.execute("SELECT conversation_id FROM worker_identity WHERE singleton=1").fetchone()[0]

def context(db):
    """Bounded historical notes only; never replay approvals or prior evidence."""
    chosen = []
    for row in db.execute("SELECT detail FROM worker_timeline WHERE kind='owner_note' ORDER BY seq DESC LIMIT ?", (MAX_RECENT,)):
        value = json.loads(row[0])["text"]
        candidate = [value] + chosen
        if len(json.dumps(candidate, ensure_ascii=True)) > CONTEXT_CHARS:
            break
        chosen = candidate
    return chosen

def recent(db, limit):
    limit = max(1, min(100, int(limit)))
    rows = db.execute("SELECT seq,at,kind,session,job,detail FROM worker_timeline ORDER BY seq DESC LIMIT ?", (limit,))
    return [dict(seq=r[0],at=r[1],kind=r[2],session=r[3],job=r[4],detail=json.loads(r[5])) for r in reversed(list(rows))]

def running_session(db, job):
    row = db.execute("SELECT session FROM worker_timeline WHERE job=? AND kind='session_started' ORDER BY seq DESC LIMIT 1",(job,)).fetchone()
    return row[0] if row else None
