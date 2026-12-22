#!/usr/bin/env python3
"""Local durable queue. Run 'serve' once; 'submit' wakes the waiting loop."""
import argparse, fcntl, json, os, sqlite3, subprocess, sys, time, uuid
from pathlib import Path
import timeline
HERE = Path(__file__).resolve().parent

def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db', default=str(HERE / 'state' / 'review.sqlite'))
    modes = p.add_subparsers(dest='mode', required=True)
    submit = modes.add_parser('submit')
    submit.add_argument('--auto', action='store_true', help='Wake a local worker if needed')
    submit.add_argument('--runner', default=str(HERE / 'auto-reviewer'))
    show = modes.add_parser('status'); show.add_argument('id')
    history = modes.add_parser('timeline'); history.add_argument('--limit', type=int, default=20)
    modes.add_parser('remember', help='Read one explicitly approved, redacted note from stdin')
    modes.add_parser('checkpoint', help='Save an operator-approved structured baseline from JSON stdin')
    serve = modes.add_parser('serve')
    serve.add_argument('--runner', default=str(HERE / 'auto-reviewer'))
    serve.add_argument('--idle-exit', type=float, default=60)
    a = p.parse_args()
    path = Path(a.db).resolve()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    with db:
        db.execute('CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, state TEXT, packet TEXT, verdict TEXT)')
        timeline.init(db)
    if a.mode == 'timeline':
        print(json.dumps({'conversation_id':timeline.conversation_id(db),'events':timeline.recent(db,a.limit),'context':timeline.context(db)}))
        return
    if a.mode == 'checkpoint':
        try:
            raw=sys.stdin.read(16385)
            if len(raw)>16384: raise ValueError("Checkpoint is too large.")
            payload=json.loads(raw)
            if not isinstance(payload,dict): raise ValueError("Expected a JSON checkpoint.")
            with db:
                db.execute('BEGIN IMMEDIATE')
                timeline.checkpoint(db,payload)
        except (ValueError,TypeError,UnicodeError) as e: p.error(str(e))
        print('Structured checkpoint saved locally.')
        return
    if a.mode == 'remember':
        try:
            with db: timeline.note(db,sys.stdin.read(timeline.MAX_NOTE+1))
        except ValueError as e: p.error(str(e))
        print('Memory note saved locally.')
        return
    if a.mode == 'submit':
        raw = sys.stdin.buffer.read(65537)
        try:
            if len(raw) > 65536: raise ValueError()
            packet = json.loads(raw)
            if not isinstance(packet, dict) or not all(isinstance(packet.get(k), str) and packet[k].strip() for k in ('request','candidate','evidence')): raise ValueError()
        except (ValueError, UnicodeError):
            p.error('Expected a JSON packet with request, candidate, and evidence.')
        jid = uuid.uuid4().hex
        # Do not accept forged runtime context through a caller's packet.
        packet.pop('prior_context', None)
        if 'delta_check' in packet:
            try: timeline.compare_delta(db,packet['delta_check'])
            except (ValueError,TypeError,UnicodeError) as e: p.error(str(e))
        with db:
            db.execute("INSERT INTO jobs VALUES (?, 'queued', ?, NULL)", (jid, json.dumps(packet)))
            timeline.event(db,'job_queued',job=jid)
        if a.auto:
            try:
                subprocess.Popen([sys.executable, str(Path(__file__).resolve()), '--db', str(path),
                                  'serve', '--runner', a.runner, '--idle-exit', '30'],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
            except OSError:
                with db:
                    changed = db.execute("UPDATE jobs SET state='done', packet=NULL, verdict=? WHERE id=? AND state='queued'",
                               (json.dumps(dict(verdict='UNVERIFIED', evidence='The worker could not start.', next_step='No independent verdict was returned.')), jid))
                    if changed.rowcount: timeline.event(db,'job_finished',job=jid,detail={'verdict':'UNVERIFIED','reason':'worker_start_failed'})
        print(jid)
        return
    if a.mode == 'status':
        row = db.execute('SELECT state, verdict FROM jobs WHERE id=?', (a.id,)).fetchone()
        if row is None: sys.exit('Unknown review job.')
        print(json.dumps({'state': row['state'], 'result': json.loads(row['verdict']) if row['verdict'] else None}))
        return
    lock = path.with_suffix('.lock').open('a')
    try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError: return
    def uncertain(reason):
        return json.dumps({'verdict':'UNVERIFIED','evidence':reason,'next_step':'Do not claim independent verification.'})
    with db:
        for interrupted in db.execute("SELECT id FROM jobs WHERE state='running'").fetchall():
            jid=interrupted['id']
            db.execute("UPDATE jobs SET state='done', packet=NULL, verdict=? WHERE id=?", (uncertain('Worker stopped before returning a verdict.'),jid))
            timeline.event(db,'session_interrupted',session=timeline.running_session(db,jid),job=jid,detail={'verdict':'UNVERIFIED'})
    idle = time.monotonic()
    while time.monotonic() - idle < a.idle_exit:
        with db:
            row = db.execute("SELECT id, packet FROM jobs WHERE state='queued' ORDER BY rowid LIMIT 1").fetchone()
            if row:
                sid=uuid.uuid4().hex
                db.execute("UPDATE jobs SET state='running' WHERE id=?", (row['id'],))
                timeline.event(db,'session_started',session=sid,job=row['id'])
                packet=json.loads(row['packet'])
                packet['prior_context']=timeline.context(db)
                delta=timeline.compare_delta(db,packet['delta_check']) if 'delta_check' in packet else None
                encoded=json.dumps(packet)
                if len(encoded.encode())>65536:
                    packet.pop('prior_context',None)
                    encoded=json.dumps(packet)
        if not row:
            time.sleep(0.15)
            continue
        if delta is not None:
            # A structured comparison is exact and does not rely on a small model's opinion.
            # This tests supplied values only; not their authenticity or any freeform claim.
            with db:
                db.execute("UPDATE jobs SET state='done', packet=NULL, verdict=? WHERE id=?", (json.dumps(delta),row['id']))
                timeline.event(db,'session_finished',session=sid,job=row['id'],detail={'verdict':delta['verdict'],'method':'structured_delta'})
            idle=time.monotonic()
            continue
        try:
            r = subprocess.run([sys.executable, str(HERE/'review.py'), '--runner', a.runner], input=encoded, capture_output=True, text=True, timeout=80)
            data = json.loads(r.stdout)
            if r.returncode not in (0,2,3) or data.get('verdict') not in ('PASS','FIX','UNVERIFIED'):
                raise ValueError()
            verdict = json.dumps(data)
        except (ValueError, AttributeError, OSError, subprocess.TimeoutExpired):
            verdict = uncertain('No valid independent verdict was returned.')
        with db:
            db.execute("UPDATE jobs SET state='done', packet=NULL, verdict=? WHERE id=?", (verdict,row['id']))
            timeline.event(db,'session_finished',session=sid,job=row['id'],detail={'verdict':json.loads(verdict)['verdict']})
        idle = time.monotonic()

if __name__ == '__main__':
    main()
