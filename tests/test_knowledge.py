import importlib.util
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

root = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("knowledge", root / "knowledge.py")
knowledge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(knowledge)
docs = knowledge.load_skills()
assert tuple(docs) == ("check-before-handoff", "evidence-reconciliation", "smallest-real-world-test")
assert len(knowledge.fixed_skill_urls()) == 3

async def unavailable():
    raise RuntimeError("offline test")

with tempfile.TemporaryDirectory() as tmp:
    cache = Path(tmp) / "skills.json"
    with patch.object(knowledge, "CACHE", cache), patch.object(knowledge, "refresh", unavailable):
        incoming = Path(tmp) / "snapshot.json"
        incoming.write_text(json.dumps(docs))
        assert knowledge.import_snapshot(incoming) == docs
        assert knowledge.load_skills() == docs
        incoming.write_text(json.dumps(dict(docs, **{"check-before-handoff": "tampered"})))
        try:
            knowledge.import_snapshot(incoming)
        except ValueError:
            assert knowledge.load_skills() == docs
        else:
            raise AssertionError("tampered import replaced the valid cache")
        cache.write_text(json.dumps(dict(docs, **{"check-before-handoff": "tampered"})))
        try:
            knowledge.load_skills()
        except RuntimeError as e:
            assert str(e) == "offline test"
        else:
            raise AssertionError("tampered cache was accepted")
print("PASS: pinned snapshots verified; modified content was rejected without a different source")
