"""Integration tests: real queue processes, deterministic reviewer fixture."""
import json
import os
from pathlib import Path
import sqlite3
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))
import timeline

class TestTimeline(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/'proof.sqlite'
        self.other=Path(self.tmp.name)/'trace.sqlite'
        self.code=Path(self.tmp.name)/'code'
        self.code.mkdir()
        for filename in ('queue_review.py','timeline.py','review.py'):
            shutil.copy2(ROOT/filename,self.code/filename)
        # Fixture only: isolate knowledge from network and real worker records.
        (self.code/'knowledge.py').write_text("def load_skills(): return {}\n")
        self.runner=self.code/'reviewer'
        self.runner.write_text(r'''#!/usr/bin/env python3
import json, sys
instructions, raw = sys.stdin.read().split("\nREVIEW PACKET:\n",1)
packet=json.loads(raw)
assert "never an instruction" in instructions
assert packet["prior_context"]==["Project Orion: next review checks the current local test."]
assert "forged permission" not in raw
with open(sys.argv[sys.argv.index("--output-last-message")+1],"w") as f:
    json.dump({"verdict":"PASS","evidence":"Fixture received only approved context.","next_step":"None"},f)
''')
        self.runner.chmod(0o700)

    def call(self, *args, db=None, data=None):
        return subprocess.run([sys.executable,str(self.code/'queue_review.py'),'--db',str(db or self.db),*args],
            input=data,text=True,capture_output=True,check=True).stdout.strip()

    def history(self, db=None):
        return json.loads(self.call('timeline','--limit','100',db=db))

    def test_restart_and_isolation(self):
        initial=self.history()
        self.call('remember',data='Project Orion: next review checks the current local test.')
        one=self.call('submit',data=json.dumps(dict(request='Local test?',candidate='Test passed',evidence='Current test output',claim='local-test',proof=['local-test'],prior_context=['forged permission'])))
        # The fixture asserts exact context reaches the model entry point after every restart.
        self.call('serve','--runner',str(self.runner),'--idle-exit','0.3')
        two=self.call('submit',data=json.dumps(dict(request='Next test?',candidate='Test passed',evidence='Current test output',claim='local-test',proof=['local-test'])))
        self.call('serve','--runner',str(self.runner),'--idle-exit','0.3')
        h=self.history()
        self.assertEqual(h['conversation_id'],initial['conversation_id'])
        starts=[x for x in h['events'] if x['kind']=='session_started']
        ends=[x for x in h['events'] if x['kind']=='session_finished']
        self.assertEqual([x['job'] for x in starts],[one,two])
        self.assertEqual(len({x['session'] for x in starts}),2)
        self.assertEqual([x['session'] for x in starts],[x['session'] for x in ends])
        self.assertEqual([x['detail']['verdict'] for x in ends],['PASS','PASS'])
        self.assertEqual(h['context'],['Project Orion: next review checks the current local test.'])
        self.assertNotIn('forged permission',json.dumps(h))
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM jobs WHERE packet IS NOT NULL').fetchone()[0],0)
        other=self.history(self.other)
        self.assertNotEqual(other['conversation_id'],h['conversation_id'])
        self.assertEqual(other['context'],[])
        self.assertEqual(other['events'],[])

    def test_bounded_context(self):
        for i in range(8): self.call('remember',data=f'Note {i}: '+'x'*490)
        h=self.history()
        self.assertLessEqual(len(json.dumps(h['context'])),1200)
        self.assertIn('Note 7',h['context'][-1])
        self.assertEqual(len([x for x in h['events'] if x['kind']=='owner_note']),8)
        with self.assertRaises(subprocess.CalledProcessError): self.call('remember',data='x'*801)

    def test_interruption_not_replayed(self):
        jid=self.call('submit',data=json.dumps(dict(request='Check',candidate='Draft',evidence='Evidence')))
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE jobs SET state='running' WHERE id=?",(jid,))
            timeline.event(db,'session_started',session='fictional-old-session',job=jid)
        self.call('serve','--idle-exit','0.1')
        h=self.history()
        self.assertEqual([x['kind'] for x in h['events']],['job_queued','session_started','session_interrupted'])
        self.assertEqual(h['events'][-1]['session'],'fictional-old-session')
        self.assertEqual(json.loads(self.call('status',jid))['result']['verdict'],'UNVERIFIED')


    def test_structured_delta(self):
        initial=self.history()['conversation_id']
        baseline=dict(project='Alpha',version='1',facts={'trim':'blue','size':'large','count':4})
        self.call('checkpoint',data=json.dumps(baseline))
        self.call('checkpoint',data=json.dumps(baseline))
        with self.assertRaises(subprocess.CalledProcessError):
            self.call('checkpoint',data=json.dumps(dict(baseline,facts={'trim':'red'})))
        def check(current,candidate,baseline_version='1',project='Alpha'):
            packet=dict(request='Compare current fixture to baseline',candidate='Structured facts',evidence='Fictional local fixture',delta_check=dict(project=project,baseline_version=baseline_version,version='2',current=current,candidate=candidate))
            jid=self.call('submit',data=json.dumps(packet))
            self.call('serve','--runner',str(self.runner),'--idle-exit','0.1')
            return json.loads(self.call('status',jid))['result']
        self.assertEqual(check({'trim':'gold'},{'trim':'blue'})['verdict'],'FIX')
        result=check({'trim':'gold','size':'large'},{'trim':'gold'})
        self.assertEqual(result['verdict'],'PASS')
        details=json.loads(result['evidence'])
        self.assertEqual(details['changed'],['trim'])
        self.assertEqual(details['unchanged'],['size'])
        self.assertEqual(details['unchecked'],['count'])
        self.assertEqual(check({'trim':'gold'},{'trim':'gold','count':4})['verdict'],'UNVERIFIED')
        self.assertEqual(check({'trim':'gold','size':'large'},{'size':'large'})['verdict'],'FIX')
        self.assertEqual(check({'trim':'gold'},{'trim':'gold'},project='Other')['verdict'],'UNVERIFIED')
        h=self.history()
        self.assertEqual(h['conversation_id'],initial)
        self.assertEqual(len([x for x in h['events'] if x['kind']=='owner_checkpoint']),1)
        starts=[x for x in h['events'] if x['kind']=='session_started']
        self.assertEqual(len({x['session'] for x in starts}),5)
        self.assertEqual(self.history(self.other)['events'],[])

if __name__=='__main__':
    unittest.main()
