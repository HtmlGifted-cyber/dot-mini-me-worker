import json, os, subprocess, sys, tempfile, time
from pathlib import Path

here=Path(__file__).resolve().parent.parent
packet={"request":"Verify the hosted site.","candidate":"The hosted site is verified.","evidence":"Only local tests passed."}
with tempfile.TemporaryDirectory() as d:
    cmd=[sys.executable,str(here/'queue_review.py'),'--db',d+'/queue.db']
    def submit():
        return subprocess.check_output([*cmd,'submit'],text=True,input=json.dumps(packet)).strip()
    def status(i):
        return json.loads(subprocess.check_output([*cmd,'status',i],text=True))
    def start():
        return subprocess.Popen([*cmd,'serve','--runner',str(here/'tests'/'stub.py'),'--idle-exit','2'])
    def wait(i, worker):
        for _ in range(60):
            s=status(i)
            if s['state']=='done': return s
            time.sleep(.05)
        raise AssertionError('no completed verdict')
    with start() as worker:
        i=submit()
        assert wait(i,worker)['result']['verdict']=='FIX'
        print('PASS: running worker picked up a new submission without a separate review command')
    j=submit()
    assert status(j)['state']=='queued'
    assert status(i)['result']['verdict']=='FIX'
    with start() as worker:
        assert wait(j,worker)['result']['verdict']=='FIX'
        print('PASS: new process recovered the queued request and retained the prior verdict')
