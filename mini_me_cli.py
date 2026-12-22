"""Interactive launcher for one local Mini-Me review."""
import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from worker_name import load_name, rename, setup_name

HERE = Path(__file__).resolve().parent
CATEGORIES = ("local-test", "hosted-test", "send-accepted", "delivered", "source-readback")
VERDICT_EXIT = {"PASS": 0, "FIX": 2, "UNVERIFIED": 3}

def queue(*args, packet=None):
    out = subprocess.run([sys.executable, str(HERE / "queue_review.py"), *args],
                         input=packet, capture_output=True, text=True, timeout=5)
    if out.returncode:
        raise RuntimeError("The local review queue did not accept that operation.")
    return out.stdout.strip()

def field(prompt):
    while True:
        line = input(prompt).strip()
        if line:
            return line
        print("Enter at least one non-space character.")

def status(job_id):
    if not re.fullmatch(r"[a-f0-9]{32}", job_id):
        raise ValueError("Invalid job ID.")
    return json.loads(queue("status", job_id))

def show(record):
    if record["state"] != "done":
        print("Review status: " + record["state"])
        return 0
    result = record["result"]
    print(result["verdict"] + ": " + result["evidence"])
    print("Next: " + result["next_step"])
    return VERDICT_EXIT.get(result["verdict"], 3)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--claim", choices=CATEGORIES)
    parser.add_argument("--proof", choices=CATEGORIES, action="append")
    parser.add_argument("--no-wait", action="store_true", help="Return after printing the job ID")
    parser.add_argument("--check-only", action="store_true", help="Check for updates without applying them")
    parser.add_argument("action", nargs="?", choices=("status", "check-updates", "name", "setup-name", "timeline", "remember"))
    parser.add_argument("job_id", nargs="?")
    a = parser.parse_args()
    if bool(a.claim) != bool(a.proof):
        parser.error("provide --claim and at least one --proof together")
    if a.action in ("timeline","remember"):
        if a.claim or a.proof or a.no_wait or a.check_only or a.job_id:
            parser.error("timeline and remember take no arguments")
        try:
            if a.action == "timeline":
                print(queue("timeline"))
            else:
                print("Enter a short redacted note; it is stored locally and may inform future reviews.")
                print(queue("remember", packet=field("Memory note: ")))
            return 0
        except (RuntimeError, OSError, EOFError, KeyboardInterrupt):
            return 1
    if a.action == "setup-name":
        if a.job_id or a.claim or a.proof or a.no_wait or a.check_only:
            parser.error("setup-name takes no arguments")
        return setup_name()
    if a.action == "name":
        if a.claim or a.proof or a.no_wait or a.check_only:
            parser.error("name accepts only an optional display name")
        return rename(a.job_id)
    if a.action == "check-updates":
        if a.job_id or a.claim or a.proof or a.no_wait:
            parser.error("check-updates takes only the optional --check-only flag")
        from update_worker import main as update_main
        return update_main(a.check_only)
    if a.check_only:
        parser.error("--check-only is for check-updates")
    if a.action == "status" and not a.job_id:
        parser.error("status requires a job ID")
    job_id = None
    try:
        if a.action == "status":
            return show(status(a.job_id))
        setup = setup_name()
        if setup:
            return setup
        print(load_name() + " review. Keep secrets out of the review packet.")
        packet = {key: field(prompt) for key, prompt in (
            ("request", "Your request: "), ("candidate", "Your candidate or draft: "),
            ("evidence", "Your evidence: "))}
        if a.claim:
            packet.update(claim=a.claim, proof=list(dict.fromkeys(a.proof)))
        encoded = json.dumps(packet)
        if len(encoded.encode()) > 65536:
            raise ValueError("Review packet is too large.")
        job_id = queue("submit", "--auto", packet=encoded)
        if not re.fullmatch(r"[a-f0-9]{32}", job_id):
            raise ValueError("No valid receipt; check the queue before resubmitting.")
        print("Job ID: " + job_id, flush=True)
        if a.no_wait:
            print("Check it later: Mini-Me status " + job_id)
            return 0
        print("Waiting for the local reviewer...", flush=True)
        deadline = time.monotonic() + 84
        while time.monotonic() < deadline:
            record = status(job_id)
            if record["state"] == "done":
                return show(record)
            time.sleep(.4)
        print("Review still pending. Check later: Mini-Me status " + job_id)
        return 3
    except (EOFError, KeyboardInterrupt):
        print("\n" + ("Stopped waiting. Check later: Mini-Me status " + job_id
                        if job_id else "Canceled. No review submitted."))
        return 130
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as e:
        print(str(e), file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
