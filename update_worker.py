"""Check the one approved Git remote and apply an operator-approved fast-forward."""
import contextlib
import fcntl
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REMOTE = "https://github.com/HtmlGifted-cyber/dot-mini-me-worker"
ALLOWED = (REMOTE, REMOTE + ".git")
BRANCH = "main"
PROTECTED = (
    "knowledge.py", "mcp_server.py", "update_worker.py", "auto-reviewer",
    "ollama_backend.py", "requirements.txt", ".gitattributes", ".gitmodules",
)

def git(*args, check=True):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_TERMINAL_PROMPT"] = "0"
    r = subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", "-c", "credential.helper=",
         "-c", "http.followRedirects=false", "-C", str(ROOT), *args],
        capture_output=True, text=True, timeout=30, env=env,
    )
    if check and r.returncode:
        raise RuntimeError(f"Git {args[0]} failed. No force or reset was attempted.")
    return r

def output(*args):
    return git(*args).stdout.strip()

def identity():
    if Path(output("rev-parse", "--show-toplevel")).resolve() != ROOT:
        raise RuntimeError("Run from the installed Mini-Me Git checkout.")
    if output("remote", "get-url", "origin") not in ALLOWED:
        raise RuntimeError("Origin is not the approved Mini-Me repository.")
    if output("branch", "--show-current") != BRANCH:
        raise RuntimeError("Only the main branch can be updated here.")

def assert_clean():
    if output("status", "--porcelain", "--untracked-files=no"):
        raise RuntimeError("Tracked local changes found. Review them before updating.")

def show_changes(old, new):
    details = output("log", "-8", "--format=%h %s", f"{old}..{new}")
    details = "".join(ch if ch.isprintable() or ch == "\n" else "?" for ch in details)
    print(f"Update available: {old[:8]} -> {new[:8]}", flush=True)
    print(details)
    print(output("diff", "--stat", old, new))

@contextlib.contextmanager
def no_running_review():
    state = ROOT / "state"
    state.mkdir(mode=0o700, exist_ok=True)
    with (state / "review.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("A review worker is active. Try again after it stops.") from None
        yield

def run(check_only=False, ask=input):
    identity()
    before = output("rev-parse", "HEAD")
    print("Checking the published Mini-Me main branch...", flush=True)
    git("fetch", "--no-tags", "--no-recurse-submodules", "origin", "refs/heads/main")
    after = output("rev-parse", "FETCH_HEAD^{commit}")
    if not all(re.fullmatch(r"[0-9a-f]{40,64}", sha) for sha in (before, after)):
        raise RuntimeError("Unexpected commit identifier.")
    if before == after:
        print("Mini-Me is up to date.")
        return 0
    if git("merge-base", "--is-ancestor", before, after, check=False).returncode:
        raise RuntimeError("The checked-out branch cannot fast-forward. Nothing applied.")
    show_changes(before, after)
    guarded = output("diff", "--name-only", before, after, "--", *PROTECTED)
    if guarded:
        print("Manual review required for protected files:\n" + guarded)
        return 0 if check_only else 3
    if check_only:
        print("No checkout changes made.")
        return 0
    assert_clean()
    if ask(f"Apply exactly {after[:8]}? [y/N] ").strip().lower() != "y":
        print("No checkout changes made.")
        return 0
    with no_running_review():
        assert_clean()
        if output("rev-parse", "HEAD") != before:
            raise RuntimeError("Checkout changed while waiting. Run the check again.")
        git("merge", "--ff-only", "--no-autostash", after)
        if output("rev-parse", "HEAD") != after:
            raise RuntimeError("Could not verify the applied commit.")
        assert_clean()
    print(f"Updated and verified {after[:12]}.")
    print("New code was not run; start a separate review to test behavior.")
    return 0

def main(check_only=False):
    try:
        return run(check_only)
    except (EOFError, KeyboardInterrupt):
        print("\nUpdate check canceled. No retry was made.")
        return 130
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
        print(str(e), file=sys.stderr)
        return 1
