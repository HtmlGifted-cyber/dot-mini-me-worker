import contextlib
import importlib.util
import io
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

path=Path(__file__).resolve().parent.parent / "update_worker.py"
spec=importlib.util.spec_from_file_location("update_worker",path)
u=importlib.util.module_from_spec(spec)
spec.loader.exec_module(u)

def git(where,*args):
    return subprocess.check_output(["git","-C",str(where),*args],text=True,stderr=subprocess.DEVNULL).strip()

def commit(repo,name,text):
    (repo/name).write_text(text)
    git(repo,"add",name)
    git(repo,"-c","user.name=Fixture","-c","user.email=fixture@invalid","commit","-m",name)
    return git(repo,"rev-parse","HEAD")

with tempfile.TemporaryDirectory() as d:
    root=Path(d); upstream=root/"upstream"; local=root/"local"
    upstream.mkdir()
    git(upstream,"init","-b","main")
    start=commit(upstream,"README.md","before")
    git(root,"clone",str(upstream),str(local))
    after=commit(upstream,"README.md","verified fixture update")
    with patch.object(u,"ROOT",local), patch.object(u,"ALLOWED",(str(upstream),)):
        with contextlib.redirect_stdout(io.StringIO()):
            assert u.run(check_only=True)==0 and git(local,"rev-parse","HEAD")==start
            assert u.run(ask=lambda _:"n")==0 and git(local,"rev-parse","HEAD")==start
            (local/"README.md").write_text("dirty")
            try: u.run(ask=lambda _:"y")
            except RuntimeError as e: assert "Tracked local changes" in str(e)
            else: raise AssertionError("dirty checkout was updated")
            git(local,"restore","README.md")
            assert u.run(ask=lambda _:"y")==0
            assert git(local,"rev-parse","HEAD")==after
            assert (local/"README.md").read_text()=="verified fixture update"
            assert u.run(check_only=True)==0
            commit(upstream,"knowledge.py","unapproved knowledge change")
            assert u.run(ask=lambda _:"y")==3 and git(local,"rev-parse","HEAD")==after
            git(local,"remote","set-url","origin",str(root/"unapproved"))
            try: u.run()
            except RuntimeError as e: assert "approved Mini-Me repository" in str(e)
            else: raise AssertionError("unapproved remote allowed")
print("PASS: report, decline, dirty guard, apply exact update, file readback, protected files, and origin guard")
