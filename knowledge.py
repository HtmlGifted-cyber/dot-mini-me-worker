"""Pinned public skill guidance; the only upstream MCP is GitMCP."""
import asyncio
import hashlib
import json
import os
import tempfile
from pathlib import Path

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
        async with asyncio.timeout(8):
            async with http_factory() as client:
                async with streamable_http_client(SOURCE, http_client=client) as streams:
                    docs = await fetch_tools(streams)
    except Exception:
        # Both transports address the same approved service, never a second source.
        async with asyncio.timeout(8):
            async with sse_client(SOURCE, timeout=5, sse_read_timeout=6,
                                  httpx_client_factory=http_factory) as streams:
                docs = await fetch_tools(streams)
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

def load_skills():
    try:
        with CACHE.open(encoding="utf-8") as f:
            data = f.read(24001)
        if len(data) > 24000:
            raise ValueError("Skill cache too large")
        return validate(json.loads(data))
    except (OSError, ValueError):
        return asyncio.run(refresh())

if __name__ == "__main__":
    try:
        asyncio.run(refresh())
    except Exception:
        raise SystemExit("Unable to fetch and validate skills from the fixed GitMCP connection.")
    print(f"Verified three skills at {REVISION}.")
