"""Local display label and non-overwriting terminal launcher."""
import fcntl
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

DEFAULT = "Mini-Me"
ROOT = Path(__file__).resolve().parent
PROFILE = ROOT / "state" / "worker-name.json"
COMMAND = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,39}\Z")
RESERVED = set("alias bg break builtin case cd command continue do done echo elif else esac eval exec exit export false fi fg for function hash help history if in jobs kill let local popd printf pushd pwd read readonly return set shift shopt source test then time trap true type ulimit umask unalias unset until wait while".split())

def checked(value):
    if not isinstance(value, str):
        raise ValueError("Use a name with 1 to 40 printable characters.")
    name = value.strip()
    if not 1 <= len(name) <= 40 or not all(c.isprintable() for c in name):
        raise ValueError("Use a name with 1 to 40 printable characters.")
    return name

def command_for(name):
    command = re.sub(r" +", "-", name)
    if not COMMAND.fullmatch(command) or command in RESERVED:
        raise ValueError("Use letters, numbers, spaces, hyphens, or underscores. Start with a letter and avoid shell command names.")
    return command

def read_profile():
    try:
        with PROFILE.open(encoding="utf-8") as f:
            raw = f.read(1025)
        if len(raw) <= 1024:
            payload = json.loads(raw)
            if isinstance(payload, dict):
                return payload
    except (OSError, ValueError):
        pass
    return {}

def load_name():
    try:
        return checked(read_profile().get("name"))
    except ValueError:
        return DEFAULT

def write_profile(payload):
    tmp = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=PROFILE.parent, encoding="utf-8", delete=False) as f:
            tmp = f.name
            json.dump(payload, f)
        os.replace(tmp, PROFILE)
    finally:
        if tmp is not None and os.path.exists(tmp):
            os.unlink(tmp)

def is_ours(path, target):
    return path.is_symlink() and os.readlink(path) == str(target)

def save_name(value):
    name = checked(value)
    command = command_for(name)
    bindir = Path(os.environ.get("MINI_ME_BIN_DIR") or Path.home() / ".local" / "bin").expanduser().resolve()
    target = ROOT / DEFAULT
    if not target.is_file() or not os.access(target, os.X_OK):
        raise ValueError("The original Mini-Me launcher is missing or not executable.")
    PROFILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(PROFILE.with_suffix(".lock"), os.O_WRONLY | os.O_CREAT, 0o600)
    with os.fdopen(fd, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        previous = read_profile()
        created = False
        link = bindir / command
        if command != DEFAULT:
            found = shutil.which(command)
            if found and not is_ours(Path(found), target):
                raise ValueError(f"'{command}' is already a command. Choose a different name.")
            bindir.mkdir(parents=True, exist_ok=True)
            if not is_ours(link, target):
                try:
                    link.symlink_to(target)
                    created = True
                except FileExistsError:
                    raise ValueError(f"'{command}' already exists in the launcher folder. Nothing was overwritten.") from None
        try:
            write_profile({"name": name, "command": command, "bin": str(bindir)})
        except OSError:
            if created and is_ours(link, target):
                link.unlink(missing_ok=True)
            raise
        old = previous.get("command")
        if (previous.get("bin") == str(bindir) and isinstance(old, str)
                and COMMAND.fullmatch(old) and old not in (DEFAULT, command)):
            old_link = bindir / old
            if is_ours(old_link, target):
                try:
                    old_link.unlink()
                except OSError:
                    print("The old launcher could not be removed. The new name is saved.")
    return name, command, bindir

def rename(value=None):
    try:
        if value is None:
            value = input(f"Current name: {load_name()}. New name: ")
        name, command, bindir = save_name(value)
        print("Worker name saved: " + name)
        if command != DEFAULT:
            if str(bindir) in os.environ.get("PATH", "").split(os.pathsep):
                print("Launch from anywhere: " + command)
            else:
                from shlex import quote
                print("Launcher folder is not on PATH in this shell.")
                print("Run directly: " + quote(str(bindir / command)))
        return 0
    except (EOFError, KeyboardInterrupt):
        print("\nNo name change saved.")
        return 130
    except (ValueError, OSError) as e:
        print(str(e))
        return 1


def setup_name():
    """Offer a name exactly once, and only when someone is at the terminal."""
    import sys
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return 0
    try:
        checked(read_profile().get("name"))
        return 0
    except ValueError:
        pass
    try:
        value = input("Name your worker (Enter keeps Mini-Me): ")
    except (EOFError, KeyboardInterrupt):
        print("\nNo name change saved.")
        return 130
    return rename(value.strip() or DEFAULT)
