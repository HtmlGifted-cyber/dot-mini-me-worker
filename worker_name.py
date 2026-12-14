"""Local display label; never sent to the model or MCP."""
import json
import os
import tempfile
from pathlib import Path

DEFAULT = "Mini-Me"
PROFILE = Path(__file__).resolve().parent / "state" / "worker-name.json"

def checked(value):
    if not isinstance(value, str):
        raise ValueError("Use a name with 1 to 40 printable characters.")
    name = value.strip()
    if not 1 <= len(name) <= 40 or not all(c.isprintable() for c in name):
        raise ValueError("Use a name with 1 to 40 printable characters.")
    return name

def load_name():
    try:
        with PROFILE.open(encoding="utf-8") as f:
            raw = f.read(1025)
        if len(raw) <= 1024:
            payload = json.loads(raw)
            if isinstance(payload, dict):
                return checked(payload.get("name"))
    except (OSError, ValueError):
        pass
    return DEFAULT

def save_name(value):
    name = checked(value)
    PROFILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=PROFILE.parent, encoding="utf-8", delete=False) as f:
            tmp = f.name
            json.dump({"name": name}, f)
        os.replace(tmp, PROFILE)
    finally:
        if tmp is not None and os.path.exists(tmp):
            os.unlink(tmp)
    return name

def rename(value=None):
    try:
        if value is None:
            value = input(f"Current name: {load_name()}. New name: ")
        print("Worker name saved: " + save_name(value))
        return 0
    except (EOFError, KeyboardInterrupt):
        print("\nNo name change saved.")
        return 130
    except (ValueError, OSError) as e:
        print(str(e))
        return 1
