import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

source = Path(__file__).resolve().parent.parent
with tempfile.TemporaryDirectory() as d:
    root = Path(d)
    bindir = root / "bin"
    env = dict(os.environ, MINI_ME_BIN_DIR=str(bindir), PATH=str(bindir) + os.pathsep + os.environ["PATH"])
    for name in ("Mini-Me", "mini_me_cli.py", "worker_name.py"):
        shutil.copy2(source / name, root / name)
    py = root / ".venv/bin/python"
    py.parent.mkdir(parents=True)
    py.symlink_to(sys.executable)
    cmd = [sys.executable, str(root / "mini_me_cli.py")]
    def run(args, stdin=""):
        return subprocess.run(args, input=stdin, text=True, capture_output=True, cwd="/tmp", env=env)
    first = run(cmd)
    assert first.returncode == 130 and first.stdout.startswith("Mini-Me review.")
    changed = run([*cmd, "name", "Lab Reviewer"])
    assert changed.returncode == 0 and "Launch from anywhere: Lab-Reviewer" in changed.stdout
    assert (bindir / "Lab-Reviewer").is_symlink()
    state = root / "state/worker-name.json"
    assert os.stat(state).st_mode & 0o077 == 0
    second = run(["Lab-Reviewer"])
    assert second.returncode == 130 and second.stdout.startswith("Lab Reviewer review.")
    for bad in ("../escape", "bad\x1bname", "cd"):
        assert run([*cmd, "name", bad]).returncode == 1
    collision = bindir / "Occupied"
    collision.write_text("leave this alone")
    assert run([*cmd, "name", "Occupied"]).returncode == 1
    assert collision.read_text() == "leave this alone" and "Lab Reviewer" in state.read_text()
    renamed = run(["Lab-Reviewer", "name"], "Galactica\n")
    assert renamed.returncode == 0 and "Current name: Lab Reviewer" in renamed.stdout
    assert not (bindir / "Lab-Reviewer").exists() and (bindir / "Galactica").is_symlink()
    assert run(["Galactica"]).stdout.startswith("Galactica review.")
    assert (root / "Mini-Me").is_file()
print("PASS: name becomes a launcher, spaces map to hyphens, old link retires, collisions stay untouched")
