"""Public skill guidance followed from the ai-skills master branch; the only upstream MCP is GitMCP."""
import argparse
import asyncio
import hashlib
import json
import os
import re
import tempfile
import time
from pathlib import Path

import anyio
import httpx
from mcp import ClientSession
from mcp.client.sse import sse_client
from mcp.client.streamable_http import streamable_http_client

SOURCE = "https://gitmcp.io/HtmlGifted-cyber/ai-skills"
RAW_PREFIX = "https://raw.githubusercontent.com/HtmlGifted-cyber/ai-skills/master/chatgpt/dot/mini-me/"
MANIFEST_URL = RAW_PREFIX + "manifest.json"
CACHE = Path(__file__).resolve().parent / "state" / "verified-skills.json"
FETCH_TOOL = "fetch_generic_url_content"
MAX_SKILL_CHARS = 8000
MAX_SKILLS = 40
MAX_CACHE_AGE = 24 * 3600  # seconds before a cached snapshot is refreshed from master
# Hard denylist. The creation skill must never reach a worker: no manifest name may
# contain DENY_NAME and no skill text may mention DENY_TEXT (links or plain text).
DENY_NAME = "mini-me"
CREATOR_NAMES = ("worker-builder", "worker-creator", "agent-builder", "agent-creator", "self-replication", "self-replicate")
DENY_TEXT = "mini-me-worker"
NAME_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
DIGEST_RE = re.compile(r"[0-9a-f]{64}")

def parse_manifest(data):
    """Return {name: sha256} from manifest JSON text/dict, or raise ValueError."""
    if isinstance(data, str):
        if len(data) > 8000:
            raise ValueError("Manifest too large")
        data = json.loads(data)
    skills = data.get("skills") if isinstance(data, dict) else None
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(skills, dict) \
            or not 0 < len(skills) <= MAX_SKILLS:
        raise ValueError("Invalid manifest")
    for name, digest in skills.items():
        if not isinstance(name, str) or not NAME_RE.fullmatch(name) or DENY_NAME in name.lower() or any(term in name.lower() for term in CREATOR_NAMES):
            raise ValueError("Manifest names a forbidden or invalid skill")
        if not isinstance(digest, str) or not DIGEST_RE.fullmatch(digest):
            raise ValueError("Invalid skill digest")
    return dict(skills)

def skill_urls(manifest):
    return {name: f"{RAW_PREFIX}{name}/SKILL.md" for name in manifest}

def validate(docs, manifest):
    manifest = parse_manifest({"version": 1, "skills": manifest})
    if not isinstance(docs, dict) or set(docs) != set(manifest):
        raise ValueError("Incomplete skill set")
    result = {}
    for name, digest in manifest.items():
        content = docs[name]
        if not isinstance(content, str) or len(content) > MAX_SKILL_CHARS:
            raise ValueError("Invalid skill content")
        if DENY_TEXT in content.lower():
            raise ValueError("Skill content refers to the forbidden creation skill")
        clean = content.strip() + "\n"
        if hashlib.sha256(clean.encode("utf-8")).hexdigest() != digest:
            raise ValueError("Skill digest mismatch")
        result[name] = clean
    return result

def http_factory(headers=None, timeout=None, auth=None):
    async def guard(request):
        u = request.url
        if u.scheme != "https" or u.host != "gitmcp.io" or u.port not in (443, None) or u.userinfo:
            raise ValueError("Blocked connection outside the fixed GitMCP origin")
    return httpx.AsyncClient(headers=headers, timeout=timeout or 6, auth=auth,
                             follow_redirects=False, event_hooks={"request": [guard]})

async def fetch_tools(streams):
    async with ClientSession(streams[0], streams[1]) as session:
        await session.initialize()
        tools = (await session.list_tools()).tools
        matches = [tool for tool in tools if (tool.name == FETCH_TOOL or
                   tool.name.endswith("_" + FETCH_TOOL)) and
                   set(tool.inputSchema.get("required", [])) == {"url"}]
        if len(matches) != 1:
            raise ValueError("Approved documentation tool missing or ambiguous")
        async def get(url):
            r = await session.call_tool(matches[0].name, {"url": url})
            if r.isError or len(r.content) != 1 or r.content[0].type != "text":
                raise ValueError("Invalid documentation response")
            return r.content[0].text
        manifest = parse_manifest(await get(MANIFEST_URL))
        docs = {name: await get(url) for name, url in skill_urls(manifest).items()}
        return manifest, validate(docs, manifest)

async def refresh():
    try:
        with anyio.fail_after(30):
            async with http_factory() as client:
                async with streamable_http_client(SOURCE, http_client=client) as streams:
                    manifest, docs = await fetch_tools(streams)
    except Exception as http_error:
        # Both transports address the same approved service, never a second source.
        try:
            with anyio.fail_after(30):
                async with sse_client(SOURCE, timeout=5, sse_read_timeout=15,
                                      httpx_client_factory=http_factory) as streams:
                    manifest, docs = await fetch_tools(streams)
        except Exception as sse_error:
            raise RefreshError(error_label(http_error), error_label(sse_error)) from None
    save(manifest, docs)
    return docs

def save(manifest, docs):
    docs = validate(docs, manifest)
    CACHE.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=CACHE.parent, delete=False, encoding="utf-8") as f:
            tmp = f.name
            json.dump({"manifest": manifest, "skills": docs}, f)
        os.replace(tmp, CACHE)
    finally:
        if tmp is not None and os.path.exists(tmp):
            os.unlink(tmp)

def error_label(error):
    errors = getattr(error, "exceptions", ())
    if errors:
        return ", ".join(sorted({error_label(e) for e in errors}))
    if isinstance(error, (TimeoutError, httpx.TimeoutException)):
        return "timed out"
    if isinstance(error, httpx.HTTPStatusError):
        return f"HTTP {error.response.status_code}"
    if isinstance(error, httpx.RequestError):
        return "connection failed"
    if isinstance(error, ValueError):
        return "response failed validation"
    return "protocol or setup error"

class RefreshError(Exception):
    def __init__(self, http, sse):
        super().__init__(f"streamable HTTP: {http}; SSE: {sse}")

def read_snapshot(path):
    with Path(path).open(encoding="utf-8") as f:
        data = f.read(MAX_SKILLS * (MAX_SKILL_CHARS * 2 + 200) + 1)
    if len(data) > MAX_SKILLS * (MAX_SKILL_CHARS * 2 + 200):
        raise ValueError("Skill snapshot too large")
    obj = json.loads(data)
    if not isinstance(obj, dict) or set(obj) != {"manifest", "skills"}:
        raise ValueError("Invalid snapshot")
    manifest = parse_manifest({"version": 1, "skills": obj["manifest"]})
    return manifest, validate(obj["skills"], manifest)

def import_snapshot(path):
    # Validate everything before an atomic cache write.
    manifest, docs = read_snapshot(path)
    save(manifest, docs)
    return docs

def load_skills():
    """Use a fresh verified cache; otherwise follow master, falling back to the last good cache."""
    cached = None
    try:
        cached = read_snapshot(CACHE)[1]
        if time.time() - CACHE.stat().st_mtime < MAX_CACHE_AGE:
            return cached
    except (OSError, ValueError):
        pass
    try:
        return asyncio.run(refresh())
    except Exception:
        if cached is not None:
            return cached
        raise

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("refresh", help="Fetch the Mini-Me skill manifest and skills from the locked GitMCP source")
    snapshot = sub.add_parser("import-snapshot", help="Verify and import a local snapshot")
    snapshot.add_argument("path", type=Path)
    args = parser.parse_args()
    if args.command == "import-snapshot":
        try:
            import_snapshot(args.path)
        except (OSError, ValueError):
            raise SystemExit("Snapshot import rejected: file unreadable or content does not match its manifest.")
        print("Verified skills saved.")
        return
    try:
        docs = asyncio.run(refresh())
    except RefreshError as error:
        raise SystemExit(f"Unable to verify skills from the fixed GitMCP connection ({error}).")
    except Exception:
        raise SystemExit("Unable to fetch or store the skills from the fixed GitMCP connection.")
    print(f"Verified {len(docs)} skills from the master manifest.")

if __name__ == "__main__":
    main()
