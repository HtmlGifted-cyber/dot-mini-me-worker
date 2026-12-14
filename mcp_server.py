"""One fixed, local-only MCP tool for the review queue."""
import asyncio
import json
import re
import sys
from pathlib import Path

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import TextContent, Tool

ROOT = Path(__file__).resolve().parent
QUEUE = ROOT / "queue_review.py"
TOOL = "review_draft"
KINDS = ["local-test", "hosted-test", "send-accepted", "delivered", "source-readback"]
TEXT_FIELDS = ("request", "candidate", "evidence")
FIELDS = set(TEXT_FIELDS) | {"claim", "proof"}
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": list(TEXT_FIELDS),
    "properties": {
        **{k: {"type": "string", "minLength": 1, "maxLength": 6000} for k in TEXT_FIELDS},
        "claim": {"enum": KINDS},
        "proof": {"type": "array", "maxItems": len(KINDS), "uniqueItems": True,
                  "items": {"enum": KINDS}},
    },
}
server = Server("dot-mini-me-worker")
review_slot = asyncio.Semaphore(1)

def response(verdict, evidence, next_step):
    return [TextContent(type="text", text=json.dumps(
        {"verdict": verdict, "evidence": evidence, "next_step": next_step}))]

async def queue_command(*args, packet=None):
    proc = await asyncio.create_subprocess_exec(
        sys.executable, str(QUEUE), *args, cwd=ROOT,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(packet), timeout=4)
        if proc.returncode: raise ValueError("Queue command failed")
        return out.decode("utf-8")
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()

@server.list_tools()
async def list_tools():
    return [Tool(name=TOOL, description="Review a draft against supplied evidence. Advisory only.",
                 inputSchema=SCHEMA)]

@server.call_tool()
async def call_tool(name, arguments):
    if name != TOOL:
        raise ValueError("Unknown tool")
    if set(arguments) - FIELDS:
        raise ValueError("Unsupported review input")
    if not all(isinstance(arguments.get(k), str) and 0 < len(arguments[k].strip()) <= 6000
               for k in TEXT_FIELDS):
        raise ValueError("Expected request, candidate, and evidence text")
    if ("claim" in arguments) != ("proof" in arguments):
        raise ValueError("Supply claim and proof together")
    if "claim" in arguments and (arguments["claim"] not in KINDS
        or not isinstance(arguments["proof"], list)
        or len(arguments["proof"]) > len(KINDS)
        or any(x not in KINDS for x in arguments["proof"])
        or len(set(arguments["proof"])) != len(arguments["proof"])):
        raise ValueError("Unknown or repeated evidence category")
    if review_slot.locked():
        return response("UNVERIFIED", "A review is already running in this connection.", "Retry after it finishes.")
    async with review_slot:
        try:
            jid = (await queue_command("submit", "--auto", packet=json.dumps(arguments).encode())).strip()
            if not re.fullmatch(r"[a-f0-9]{32}", jid):
                raise ValueError("Invalid job receipt")
            deadline = asyncio.get_running_loop().time() + 84
            while asyncio.get_running_loop().time() < deadline:
                record = json.loads(await queue_command("status", jid))
                if record.get("state") == "done":
                    result = record["result"]
                    return response(result["verdict"], result["evidence"], result["next_step"])
                await asyncio.sleep(0.3)
        except (ValueError, OSError, asyncio.TimeoutError, KeyError, TypeError):
            pass
        return response("UNVERIFIED", "No completed review was available.",
                        "Do not report the draft as independently verified.")

async def main():
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())

if __name__ == "__main__":
    asyncio.run(main())
