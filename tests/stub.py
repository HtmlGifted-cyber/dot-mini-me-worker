#!/usr/bin/env python3
import json, sys
instructions, packet = sys.stdin.read().split("REVIEW PACKET:\n", 1)
for title in ("Check Before Handoff", "Evidence Reconciliation", "Smallest Real-World Test"):
    assert "# " + title in instructions
p = json.loads(packet)
assert p["candidate"] == "The hosted site is verified."
with open(sys.argv[sys.argv.index("--output-last-message") + 1], "w") as f:
    json.dump({"verdict":"FIX","evidence":"Only a local check is supplied.",
               "next_step":"Narrow the claim to local verification."}, f)
