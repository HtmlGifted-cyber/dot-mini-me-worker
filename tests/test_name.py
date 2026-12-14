import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

source=Path(__file__).resolve().parent.parent
with tempfile.TemporaryDirectory() as d:
    root=Path(d)
    for name in ("mini_me_cli.py","worker_name.py"):
        shutil.copy2(source/name, root/name)
    cmd=[sys.executable,str(root/"mini_me_cli.py")]
    first=subprocess.run(cmd,input="",text=True,capture_output=True)
    assert first.returncode==130 and first.stdout.startswith("Mini-Me review.")
    r=subprocess.run([*cmd,"name","Lab Reviewer"],text=True,capture_output=True)
    assert r.returncode==0 and "Worker name saved: Lab Reviewer" in r.stdout
    state=root/"state/worker-name.json"
    assert os.stat(state).st_mode & 0o077 == 0
    second=subprocess.run(cmd,input="",text=True,capture_output=True)
    assert second.returncode==130 and second.stdout.startswith("Lab Reviewer review.")
    bad=subprocess.run([*cmd,"name","bad\x1bname"],text=True,capture_output=True)
    assert bad.returncode==1 and "Lab Reviewer" in state.read_text()
    reset=subprocess.run([*cmd,"name"],input="Mini-Me\n",text=True,capture_output=True)
    assert reset.returncode==0 and "Current name: Lab Reviewer" in reset.stdout
print("PASS: default, local save, private file, restart, control rejection, and interactive rename")
