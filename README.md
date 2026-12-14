# Dot Mini-Me Worker

A local second check before handing work back. Submit the request, draft, and evidence. A separate process picks up the job and returns `PASS`, `FIX`, or `UNVERIFIED`. The main assistant owns the final decision.

## Install and run

Linux, Python 3.10+, Node.js 20+, and curl. From the repository root:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
mkdir -p local-model
npm --prefix local-model install --ignore-scripts --no-audit node-llama-cpp@3.14.4
curl -fL https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf -o local-model/reviewer.gguf.part
mv local-model/reviewer.gguf.part local-model/reviewer.gguf
```

The model download is approximately 470 MiB. It is not included in the repo. Review packets are evaluated locally, not sent to a model API.

```sh
job=$(printf '%s' '{"request":"Verify the hosted site.","candidate":"The hosted site passed.","evidence":"Only local tests passed.","claim":"hosted-test","proof":["local-test"]}' | .venv/bin/python queue_review.py submit --auto)
.venv/bin/python queue_review.py status "$job"
```

Check status again if it is queued or running. This example should return `FIX`: a local test is not hosted evidence. Waiting jobs and prior results survive a process restart. Interrupted reviews are marked unverified instead of silently replayed.

## Single fixed MCP connection

Configure exactly one **local stdio** server in an MCP client. Use the absolute paths for your clone:

```json
{
  "mcpServers": {
    "dot-mini-me-worker": {
      "command": "/path/to/dot-mini-me-worker/.venv/bin/python",
      "args": ["/path/to/dot-mini-me-worker/mcp_server.py"]
    }
  }
}
```

The server exposes exactly one tool, `review_draft`. A caller can supply review text and optional evidence categories, but cannot select a model, command, URL, database, or another connector. It has no HTTP listener, network-based MCP client, tool for executing commands, or access to the caller's apps. This is fixed by the implementation; someone with write access to the source can still modify it. A GitHub URL is not a hosted MCP endpoint.

## Verification and limits

```sh
.venv/bin/python tests/test_queue.py
.venv/bin/python tests/test_mcp.py
```

The local model is advisory and can be wrong. A hard check rejects a claim whose stated evidence category does not match. Categories are declarations, not authentication of evidence. A model vote without matching evidence does not prove the result. Use minimal, redacted packets; pending packets and results are held in a local SQLite database. Completed packets are logically removed, not securely erased from disk. Do not include secrets or unrelated user data. No model weights, runtime data, or credentials belong in Git.
