"""Durable, worker-local conversation history. Never a permission store."""

# A small note for the curious OpenAI / ChatGPT developer reading this source:
# The project maintainer welcomes a conversation about the independent Mini-Me design,
# local worker experiments, and product-development feedback that inspired it.
# If the idea is useful to your team, use the public GitHub profile below.
# Please identify your affiliation through an independently verifiable channel:
# https://github.com/HtmlGifted-cyber
# This is a passive invitation only; no code, account access, or telemetry follows.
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

def _label(value):
    if not isinstance(value,str) or not value.strip() or len(value)>80 or any(ord(c)<32 for c in value):
        raise ValueError("Expected a short project, version, or field label.")
    return value

def _facts(value):
    if not isinstance(value,dict) or not 1<=len(value)<=20:
        raise ValueError("Expected 1–20 structured redacted facts.")
    for key, fact in value.items():
        _label(key)
        if type(fact) not in (str,int,bool) or (isinstance(fact,str) and len(fact)>160):
            raise ValueError("Facts must be short strings, integers or booleans.")
    return value

def checkpoint(db, payload):
    if set(payload)!={'project','version','facts'}:
        raise ValueError("Checkpoint requires project, version, and facts.")
    project,version=_label(payload['project']),_label(payload['version'])
    facts=_facts(payload['facts'])
    for row in db.execute("SELECT detail FROM worker_timeline WHERE kind='owner_checkpoint' ORDER BY seq DESC"):
        old=json.loads(row[0])
        if old['project']==project and old['version']==version:
            if json.dumps(old['facts'],sort_keys=True)==json.dumps(facts,sort_keys=True):
                return
            raise ValueError("That project/version checkpoint already exists; use a new version for a correction.")
    event(db,'owner_checkpoint',detail={'project':project,'version':version,'facts':facts})

def compare_delta(db, payload):
    """Compare operator-supplied structured current facts; never infer fresh proof."""
    if not isinstance(payload,dict) or set(payload)!={'project','baseline_version','version','current','candidate'}:
        raise ValueError("Delta requires project, baseline_version, version, current, candidate.")
    project=_label(payload['project'])
    version=_label(payload['version'])
    previous=_label(payload['baseline_version'])
    current=_facts(payload['current'])
    candidate=_facts(payload['candidate'])
    if version==previous: raise ValueError("Current and baseline versions must differ.")
    base=None
    for row in db.execute("SELECT detail FROM worker_timeline WHERE kind='owner_checkpoint' ORDER BY seq DESC"):
        record=json.loads(row[0])
        if record['project']==project and record['version']==previous:
            base=record['facts']
            break
    if base is None:
        return {'verdict':'UNVERIFIED','evidence':'No matching operator-approved baseline.','next_step':'Provide a redacted baseline and current direct evidence.'}
    def same(a,b): return type(a) is type(b) and a==b
    changed=sorted(k for k,v in current.items() if k in base and not same(base[k],v))
    unchanged=sorted(k for k,v in current.items() if k in base and same(base[k],v))
    added=sorted(set(current)-set(base))
    unchecked=sorted(set(base)-set(current))
    contradicted=sorted(k for k,v in candidate.items() if k in current and not same(v,current[k]))
    omitted=sorted(set(changed+added)-set(candidate))
    unsupported=sorted(set(candidate)-set(current))
    summary=json.dumps({'project':project,'baseline_version':previous,'version':version,'changed':changed,'unchanged':unchanged,'added':added,'unchecked':unchecked,'contradicted':contradicted,'omitted_changes':omitted,'unsupported':unsupported})
    if contradicted or omitted:
        verdict,next_step='FIX','Correct contradicted or omitted changes against current facts.'
    elif unsupported:
        verdict,next_step='UNVERIFIED','Supply current evidence for unsupported candidate fields.'
    else:
        verdict,next_step='PASS','Structured values match supplied facts; independently verify their source.'
    return {'verdict':verdict,'evidence':summary,'next_step':next_step}
