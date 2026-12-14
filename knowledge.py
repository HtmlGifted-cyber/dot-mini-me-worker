"""Pinned public skill guidance; the only upstream MCP is GitMCP."""
import argparse
import asyncio
import hashlib
import json
import os
import tempfile
from pathlib import Path

import anyio
import httpx
from mcp import ClientSession
from mcp.client.sse import sse_client
from mcp.client.streamable_http import streamable_http_client

SOURCE = "https://gitmcp.io/HtmlGifted-cyber/ai-skills"
REVISION = "1fdbf6ef3606eb3b81da3421683cd1ffd2612943"
SKILL_DIGESTS = {"check-before-handoff":"46cc34fafb5e8942dfb237886317fbc890e1d595f71d262b2e142497eb9e174f","evidence-reconciliation":"c88c6c037ccf6f81776b43e6fb44655bddc538dc23665d6a1c4d81d98e8379c2","smallest-real-world-test":"3ed7a57922b9c2a6049535e4495cc09721c7c6a3a87b440484d3c92d1ccd4bc1"}
CACHE = Path(__file__).resolve().parent / "state" / "verified-skills.json"
FETCH_TOOL = "fetch_generic_url_content"

def fixed_skill_urls():
    prefix = "https://raw.githubusercontent.com/HtmlGifted-cyber/ai-skills/"
    return {name: f"{prefix}{REVISION}/chatgpt/dot/{name}/SKILL.md" for name in SKILL_DIGESTS}

def validate(docs):
    if not isinstance(docs, dict) or set(docs) != set(SKILL_DIGESTS):
        raise ValueError("Incomplete skill set")
    result = {}
    for name, digest in SKILL_DIGESTS.items():
        content = docs[name]
        if not isinstance(content, str) or len(content) > 8000:
            raise ValueError("Invalid skill content")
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
        docs = {}
        for name, url in fixed_skill_urls().items():
            r = await session.call_tool(matches[0].name, {"url": url})
            if r.isError or len(r.content) != 1 or r.content[0].type != "text":
                raise ValueError("Invalid documentation response")
            docs[name] = r.content[0].text
        return validate(docs)

async def refresh():
    try:
        with anyio.fail_after(8):
            async with http_factory() as client:
                async with streamable_http_client(SOURCE, http_client=client) as streams:
                    docs = await fetch_tools(streams)
    except Exception as http_error:
        # Both transports address the same approved service, never a second source.
        try:
            with anyio.fail_after(8):
                async with sse_client(SOURCE, timeout=5, sse_read_timeout=6,
                                      httpx_client_factory=http_factory) as streams:
                    docs = await fetch_tools(streams)
        except Exception as sse_error:
            raise RefreshError(error_label(http_error), error_label(sse_error)) from None
    save(docs)
    return docs

def save(docs):
    docs = validate(docs)
    CACHE.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=CACHE.parent, delete=False, encoding="utf-8") as f:
            tmp = f.name
            json.dump(docs, f)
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
        data = f.read(24001)
    if len(data) > 24000:
        raise ValueError("Skill snapshot too large")
    return validate(json.loads(data))

def import_snapshot(path):
    # Validate all three documents before an atomic cache write.
    docs = read_snapshot(path)
    save(docs)
    return docs

def load_skills():
    try:
        return read_snapshot(CACHE)
    except (OSError, ValueError):
        return asyncio.run(refresh())

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("refresh", help="Fetch pinned skills from the locked GitMCP source")
    snapshot = sub.add_parser("import-snapshot", help="Verify and import a local snapshot")
    snapshot.add_argument("path", type=Path)
    args = parser.parse_args()
    if args.command == "import-snapshot":
        try:
            import_snapshot(args.path)
        except (OSError, ValueError):
            raise SystemExit("Snapshot import rejected: file unreadable or content does not match the three pinned skills.")
        print("Verified skills saved.")
        return
    try:
        asyncio.run(refresh())
    except RefreshError as error:
        raise SystemExit(f"Unable to verify skills from the fixed GitMCP connection ({error}).")
    except Exception:
        raise SystemExit("Unable to fetch or store the pinned skills from the fixed GitMCP connection.")
    print(f"Verified three skills at {REVISION}.")

if __name__ == "__main__":
    main()
