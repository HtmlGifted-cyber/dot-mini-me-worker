import errno
import os
import pty
import select
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SOURCE = Path(__file__).resolve().parent.parent

def terminal(args, env, answer=None, stop_on_review=False):
    master, slave = pty.openpty()
    process = subprocess.Popen(args, stdin=slave, stdout=slave, stderr=slave, env=env)
    os.close(slave)
    output, sent, stopped = b"", False, False
    try:
        end = time.monotonic() + 7
        while time.monotonic() < end:
            if not select.select([master], [], [], .05)[0]:
                if process.poll() is not None:
                    break
                continue
            try:
                data = os.read(master, 4096)
            except OSError as error:
                if error.errno != errno.EIO:
                    raise
                break
            if not data:
                break
            output += data
            if answer is not None and not sent and b"Name your worker" in output:
                os.write(master, (answer + "\n").encode())
                sent = True
            if stop_on_review and b"Your request:" in output:
                os.write(master, b"\x04")
                stopped = True
                stop_on_review = False
        return process.wait(timeout=2), output.decode(), sent, stopped
    finally:
        os.close(master)
        if process.poll() is None:
            process.kill()
            process.wait()

def fixture(path):
    path.mkdir()
    for f in ("Mini-Me", "install-mini-me.sh", "mini_me_cli.py", "worker_name.py"):
        shutil.copy2(SOURCE/f, path/f)
    py=path/".venv/bin/python"
    py.parent.mkdir(parents=True)
    py.symlink_to(sys.executable)
    bin_dir=path/"bin"
    env=dict(os.environ, MINI_ME_BIN_DIR=str(bin_dir), PATH=str(bin_dir)+os.pathsep+os.environ["PATH"])
    return env, bin_dir

with tempfile.TemporaryDirectory() as tmp:
    a=Path(tmp)/"installer"
    env,b=fixture(a)
    rc, out, sent, _=terminal(["bash",str(a/"install-mini-me.sh")],env,"Galactica")
    assert rc==0 and sent and (b/"Galactica").is_symlink(),out
    rc,out,sent,_=terminal(["bash",str(a/"install-mini-me.sh")],env)
    assert rc==0 and "Name your worker" not in out
    rc,out,sent,stopped=terminal([str(b/"Galactica")],env,stop_on_review=True)
    assert rc==130 and stopped and "Galactica review" in out and not sent,out
    z=Path(tmp)/"first-launch"
    env,b=fixture(z)
    rc,out,sent,stopped=terminal([str(z/"Mini-Me")],env,"",stop_on_review=True)
    assert rc==130 and sent and stopped and "Worker name saved: Mini-Me" in out,out
    rc,out,sent,stopped=terminal([str(z/"Mini-Me")],env,stop_on_review=True)
    assert rc==130 and stopped and "Name your worker" not in out,out
print("PASS: interactive install, first launch, default, repeat launch, and exact named command")
