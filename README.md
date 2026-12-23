# Dot Mini-Me Worker

**An independent local companion project inspired by OpenAI's ChatGPT Dot.**
Created by [HtmlGifted-cyber](https://github.com/HtmlGifted-cyber), Mini-Me
explores small, supervised AI workers that complement ChatGPT with local
reviews, durable conversation continuity, and fresh task sessions.

Explore [ChatGPT](https://chatgpt.com/), [OpenAI](https://openai.com/), and
[ChatGPT Dots](https://learn.chatgpt.com/docs/dots). This project is independently
developed; it is not an official OpenAI product, an internal Dot component, or
a method for bypassing ChatGPT's permissions.

### Companion AI skills

The [AI Skills repository](https://github.com/HtmlGifted-cyber/ai-skills)
contains the broader [ChatGPT → Dot skills](https://github.com/HtmlGifted-cyber/ai-skills/tree/master/chatgpt/dot)
and a separately scoped [Mini-Me worker skill collection](https://github.com/HtmlGifted-cyber/ai-skills/tree/master/chatgpt/dot/mini-me).
During setup, run `knowledge.py` to load and verify the worker manifest from
the fixed GitMCP source. The worker automatically checks for newer verified
guidance during reviews when the cached snapshot is older than one day.
It loads only its manifest-listed worker skills, excluding the creation skill;
the broader Dot directory is a reference for human readers, not a worker
knowledge source. If remote access is blocked, an independently verified local
snapshot can be imported as documented below.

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
.venv/bin/python knowledge.py
```

**Already using Ollama?** After installing the Python requirements, you can skip the Node install and model download if your local `ollama list` shows `qwen2.5:3b`. Run the skills check with `.venv/bin/python knowledge.py` (or import a verified snapshot). With no bundled model configured, the launcher checks and uses only `qwen2.5:3b` at `127.0.0.1:11434`. It does not pull a model, reconfigure Ollama, honor a remote model-server setting, or send a review to GitMCP. If the bundled model is configured, it takes precedence. The API calls follow the [Ollama chat](https://docs.ollama.com/api/chat) and [list models](https://docs.ollama.com/api/tags) contracts.

The optional bundled model download is approximately 470 MiB. It is not included in the repo. Review packets are evaluated locally, not sent to a model API.

```sh
job=$(printf '%s' '{"request":"Verify the hosted site.","candidate":"The hosted site passed.","evidence":"Only local tests passed.","claim":"hosted-test","proof":["local-test"]}' | .venv/bin/python queue_review.py submit --auto)
.venv/bin/python queue_review.py status "$job"
```

Check status again if it is queued or running. This example should return `FIX`: a local test is not hosted evidence. Waiting jobs and prior results survive a process restart. Interrupted reviews are marked unverified instead of silently replayed.

## Interactive terminal launcher

After setup, run `./Mini-Me`. It asks for the request, candidate, and evidence, starts the local worker, prints a job ID, and waits for a verdict. Submit short, redacted text. Press Ctrl+C before submission to cancel, or after submission to stop waiting without deleting the job.

To make it a one-word command from any directory, run once:

```sh
bash install-mini-me.sh
```

The installer links `Mini-Me` into `~/.local/bin` and does not modify shell startup files or overwrite an existing command. When run interactively after the Python environment is ready, it offers to name a new worker. Press Enter to keep the default. If naming hasn’t run during setup, the first interactive launch offers it, including the first launch after an update. Existing names are preserved; noninteractive runs do not prompt for a name. If that directory is not on your PATH, use `~/.local/bin/Mini-Me` or configure your shell separately. Keep the checkout in place. The command is case-sensitive. No installer step downloads a model. Inference starts only when you submit a review.

Use `Mini-Me status JOB_ID` to check an earlier job, or `Mini-Me --no-wait` to return after submission. An evidence category can be supplied explicitly, e.g. `Mini-Me --claim hosted-test --proof local-test`; without a matching evidence category, a model vote alone cannot verify a claim.

## Name your worker

```sh
Mini-Me name "Lab Reviewer"
```

Or type `Mini-Me name` to enter a name interactively. Naming the worker `Galactica` also installs a `Galactica` terminal command in `~/.local/bin`. Spaces become hyphens: `Lab Reviewer` launches with `Lab-Reviewer`. Commands are case-sensitive: `Galactica` and `galactica` are different. Choose lowercase during setup if that is what you want to type. If the launcher folder is not on PATH, use the full path that Mini-Me prints.

It does not overwrite existing commands or edit your shell startup files. Renaming retires the prior named link only if it still belongs to this checkout. The original `Mini-Me` command stays available. The display label is stored only in ignored local state and never sent to the model, GitHub, or GitMCP. Naming does not change the model, connections, or permissions.

## Check for updates

```sh
Mini-Me check-updates
```

The command fetches the approved upstream `main`, shows the commits and changed-file summary, and asks before applying that exact revision. For a report without applying, use `Mini-Me check-updates --check-only`. If the command is not on your PATH, use `~/.local/bin/Mini-Me` or `./Mini-Me` from the checkout.

Updates are local, on demand, and fast-forward only. The updater refuses a different remote, a divergent branch, tracked local edits, or protected changes to the knowledge, MCP, model connection, update code, dependencies, or Git controls. Those changes require separate manual review. It also refuses to apply while the review worker is active. It does not run newly fetched code, start reviews, install dependencies, change the locked URL, or schedule anything. A successful result verifies the checked-out commit, not the behavior of the new code.

If your installed version predates this command, review and pull this release once from the repo before using it.

## Fixed Dot Skills knowledge source

The one upstream MCP knowledge source is [AI Skills on GitMCP](https://gitmcp.io/HtmlGifted-cyber/ai-skills). The worker reads `chatgpt/dot/mini-me/manifest.json` from the `master` branch and then each listed `chatgpt/dot/mini-me/<name>/SKILL.md`, from that connection only. Every file must match the SHA-256 in the manifest, stay within 8000 characters, and use a plain lowercase skill name. Skills are cached locally in `state/` and re-fetched from `master` when the cache is more than a day old, so updates flow through without a code change. If a refresh fails or does not verify, the last good snapshot is kept; with no valid snapshot the worker returns `UNVERIFIED`. Repointing the source requires a code change.

**No self-replicating workers.** The folder is generated from the public skills with the Mini-Me creation skill left out. As a second lock, the worker rejects the whole refresh if any manifest name contains `mini-me` or any skill text mentions `mini-me-worker`. Following `master` means the skills are only as trustworthy as that repository, the same trust the worker already places in it; the manifest digests protect against corruption in transit, not against a malicious push, and the denylist above is checked on every refresh. The review prompt includes the three core review skills first, then others while they fit a small size budget.

If the live connection times out, an operator who already verified the files can provide a snapshot JSON (`{"manifest": {name: sha256}, "skills": {name: text}}`). Import it with:

```sh
.venv/bin/python knowledge.py import-snapshot Mini-Me-Verified-Skills.json
```

This command verifies every fingerprint and the denylist before replacing the local cache and rejects altered, missing, or extra entries. It does not change the connection or prove that live refresh works. Run `.venv/bin/python knowledge.py refresh` to diagnose the live connection; it reports the failure category for both transports without printing session data.

Only fixed public documentation requests go upstream. Drafts, evidence, results, credentials, and private memory do not. The skills guide the local review; they do not grant tools, access, or permission to run a test. If direct evidence of an authorized test is missing, the worker identifies the gap rather than claiming the test ran.

## Single fixed local MCP interface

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

The server exposes exactly one tool, `review_draft`. A caller can supply review text and optional evidence categories, but cannot select a model, command, URL, database, or another connector. It has no HTTP listener, tool for executing commands, or access to the caller's apps. Its only outbound MCP connection is the fixed documentation source above. This is fixed by the implementation; someone with write access to the source can still modify it. A GitHub URL is not a hosted MCP endpoint.

## Verification and limits

```sh
.venv/bin/python tests/test_ollama.py
.venv/bin/python tests/test_knowledge.py
.venv/bin/python tests/test_queue.py
.venv/bin/python tests/test_mcp.py
```

The local model is advisory and can be wrong. A hard check rejects a claim whose stated evidence category does not match. Categories are declarations, not authentication of evidence. A model vote without matching evidence does not prove the result. Use minimal, redacted packets; pending packets and results are held in a local SQLite database. Completed packets are logically removed, not securely erased from disk. Do not include secrets or unrelated user data. No model weights, runtime data, or credentials belong in Git.

## Continuous conversation memory

Each installation now has one durable logical conversation in its existing local
`state/review.sqlite` (or explicitly selected queue database). A random stable
conversation ID survives process restarts. Each review gets a new subordinate
session ID, with queued, started, completed, or interrupted events committed
alongside the job state. No past session grants permissions or replays an
interrupted review.

```sh
./Mini-Me timeline
./Mini-Me remember
```

`timeline` shows the latest 20 events, the stable conversation ID, and a bounded
context selected from operator-approved redacted notes. At the queue entry point,
use `timeline --limit 50` or pipe one redacted note into `remember`. Notes are
append-only, limited to 800 characters each, and the latest notes contribute at
most 1,200 JSON characters to a fresh review. Large prompts omit historical
context rather than exceeding the local model budget. Historical context is
untrusted reference only: neither permission nor evidence for a new claim.
Explicitly use the latest source evidence for every independent review.

The worker automatically records only review lifecycle metadata and verdict
category; it does not start retaining completed raw review packets. An operator
may persist a redacted project decision with `remember`; do not include secrets,
credentials, personal information, raw evidence, or unapproved private records.
The existing queue still logically clears completed review packets. The database
is ignored by Git and remains local to the installation. Proof and Trace must
keep independent database paths. No memory, identity, permissions, or model data
belong in the public repository. This is a local implementation, not a claim
about any other platform's architecture.

Run `python tests/test_timeline.py` for the multi-process continuity,
interruption, bounded context, and isolation checks.

### Release workflow

The operator-maintained Test Mini-Me installation is the first destination for
future changes. Keep it separate from operational workers, with a distinct
database and no copied operational notes or review records. Run the full
regression suite and an actual local model review there before publishing
source-only changes. Then review and apply the exact upstream revision to
existing workers using their updater; verify their own identities and retained
state. Do not automatically create workers or update a running review process.

### Exact changed-fact checks

Tiny local reviewers can miss a contradiction in natural-language claims. For
a resumable review with exact fields, save an operator-approved redacted
baseline and submit a structured delta using the normal local queue.

```sh
printf '%s' '{"project":"demo","version":"1","facts":{"color":"blue","count":4}}' |
  .venv/bin/python queue_review.py checkpoint
printf '%s' '{"request":"Compare demo v2","candidate":"Color is green","evidence":"Current fixture data","delta_check":{"project":"demo","baseline_version":"1","version":"2","current":{"color":"green","count":4},"candidate":{"color":"green"}}}' |
  .venv/bin/python queue_review.py submit --auto
```

The structured result identifies changed, unchanged, added and unchecked
fields. Contradictions or omitted changed fields return FIX, and candidate
fields lacking current evidence return UNVERIFIED. PASS means the structured
values match the *supplied* current facts; it does not authenticate the source,
validate unrelated freeform text, or authorize any action. The session and
verdict are recorded in the same local conversation. An absent baseline stays
UNVERIFIED. Use the original independent-review workflow for other claims.

## Independent local task schedules

Each named worker has its own optional private `state/schedule.json` and durable run receipts in `state/schedule.sqlite`. No ChatGPT task slot or external scheduling service is used. The owner or authorized parent assistant prepares this config; no model-generated tool or arbitrary command can create a task or another worker. A new install has no enabled schedule by default.

Example:
```json
{"enabled":true,"timezone":"America/New_York","tasks":[{"id":"daily-queue","kind":"review-queue","at":"08:00","day":"daily"},{"id":"weekly-recap","kind":"recap","at":"08:15","day":"monday"}]}
```

Run `Mini-Me schedule --once` for one due-time check, `Mini-Me schedule --loop` in a supervised running process, or `Mini-Me schedule --status` for receipts. Supported fixed operations are local review queue servicing, local receipt recap, and `patch-sweep` only when an owner-installed Patch adapter exists. A Patch source must be a redacted snapshot in `state/intake`, explicitly mapped by source and filename in the private configuration. The scheduler cannot execute arbitrary commands, fetch credentials, install plugins, clone or create workers, or change external systems. If the host sleeps or stops, it can catch up at most the latest missed slot per task when restarted. An enabled task list alone does not mean a persistent process is running. The local model's interface remains review-only; never expose the creator skill or shell/configuration tools to it.
