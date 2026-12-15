import hashlib
import importlib.util
import json
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

root = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("knowledge", root / "knowledge.py")
knowledge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(knowledge)


def sha(text):
    return hashlib.sha256((text.strip() + "\n").encode()).hexdigest()


def make(texts):
    """A manifest dict and matching docs for {name: text}."""
    return {"version": 1, "skills": {n: sha(t) for n, t in texts.items()}}, dict(texts)


def rejects(call, *args):
    try:
        call(*args)
    except ValueError:
        return True
    return False


texts = {"check-before-handoff": "Check the work.\n", "yes-no-first": "Lead with yes or no.\n",
         "search-coverage": "[Check](../check-before-handoff/SKILL.md) first.\n"}

# the fixed, guarded fetch addresses
assert knowledge.SOURCE == "https://gitmcp.io/HtmlGifted-cyber/ai-skills"
assert knowledge.RAW_PREFIX == ("https://raw.githubusercontent.com/HtmlGifted-cyber/ai-skills/"
                                "master/chatgpt/dot/mini-me/")
manifest, docs = make(texts)
parsed = knowledge.parse_manifest(json.dumps(manifest))
assert knowledge.skill_urls(parsed)["yes-no-first"] == knowledge.RAW_PREFIX + "yes-no-first/SKILL.md"

# 1. a valid manifest passes (content normalized like the sync tool)
good = knowledge.validate(docs, parsed)
assert good == {n: t.strip() + "\n" for n, t in texts.items()}

# 2. a manifest including the creation skill is rejected, whole
for bad_name in ("mini-me-worker", "Mini-Me-Worker", "my-mini-me-skill"):
    m, d = make(dict(texts, **{bad_name: "x"}))
    assert rejects(knowledge.parse_manifest, m), bad_name
    assert rejects(knowledge.validate, d, m["skills"]), bad_name
for bad_name in ("../escape", "a/b", "UPPER", ""):
    m, _ = make(dict(texts, **{bad_name: "x"}))
    assert rejects(knowledge.parse_manifest, m), bad_name
assert rejects(knowledge.parse_manifest, {"version": 2, "skills": manifest["skills"]})
assert rejects(knowledge.parse_manifest, {"version": 1, "skills": {}})

# 3. a digest mismatch is rejected
assert rejects(knowledge.validate, dict(docs, **{"yes-no-first": "tampered"}), parsed)
assert rejects(knowledge.validate, {k: v for k, v in docs.items() if k != "yes-no-first"}, parsed)
assert rejects(knowledge.validate, dict(docs, extra="x"), parsed)
assert rejects(knowledge.parse_manifest, {"version": 1, "skills": {"yes-no-first": "abc"}})

# 4. a creation-skill link inside content is rejected even with a matching digest
linked = dict(texts, **{"yes-no-first": "See [Mini-Me Worker](../mini-me-worker/SKILL.md).\n"})
m, d = make(linked)
assert rejects(knowledge.validate, d, m["skills"])
m, d = make(dict(texts, **{"yes-no-first": "https://github.com/HtmlGifted-cyber/dot-mini-me-worker"}))
assert rejects(knowledge.validate, d, m["skills"])

# 5. the 8000-character limit holds
m, d = make(dict(texts, **{"yes-no-first": "a" * 8001}))
assert rejects(knowledge.validate, d, m["skills"])

# cache: import, last-good use on failed refresh, fresh cache, tamper rejection
async def unavailable():
    raise RuntimeError("offline test")

with tempfile.TemporaryDirectory() as tmp:
    cache = Path(tmp) / "skills.json"
    incoming = Path(tmp) / "snapshot.json"
    with patch.object(knowledge, "CACHE", cache), patch.object(knowledge, "refresh", unavailable):
        incoming.write_text(json.dumps({"manifest": parsed, "skills": docs}))
        assert knowledge.import_snapshot(incoming) == good
        assert knowledge.load_skills() == good
        # stale cache + failed refresh keeps the last good snapshot
        old = time.time() - knowledge.MAX_CACHE_AGE - 60
        import os
        os.utime(cache, (old, old))
        assert knowledge.load_skills() == good
        # bad imports never replace the cache
        for snap in ({"manifest": parsed, "skills": dict(docs, **{"yes-no-first": "tampered"})},
                     {"manifest": dict(parsed, **{"mini-me-worker": sha("x")}),
                      "skills": dict(docs, **{"mini-me-worker": "x"})},
                     {"manifest": m["skills"], "skills": d}):
            incoming.write_text(json.dumps(snap))
            try:
                knowledge.import_snapshot(incoming)
            except ValueError:
                assert knowledge.read_snapshot(cache)[1] == good
            else:
                raise AssertionError("bad import replaced the valid cache")
        # a tampered cache is not trusted, and without a refresh there is nothing to use
        cache.write_text(json.dumps({"manifest": parsed, "skills": dict(docs, **{"yes-no-first": "tampered"})}))
        try:
            knowledge.load_skills()
        except RuntimeError as e:
            assert str(e) == "offline test"
        else:
            raise AssertionError("tampered cache was accepted")
print("PASS: manifest skills verified; creation skill, tampering, oversize and bad names rejected")
