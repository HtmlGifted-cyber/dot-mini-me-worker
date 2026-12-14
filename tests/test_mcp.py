import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent.parent
PACKET = dict(request="Verify the hosted site.", candidate="Hosted passed.",
              evidence="Only local tests passed.", claim="hosted-test", proof=["local-test"])

async def main():
    cfg = StdioServerParameters(command=sys.executable, args=[str(ROOT/"mcp_server.py")])
    async with stdio_client(cfg) as (read, write):
        async with ClientSession(read, write) as client:
            await client.initialize()
            assert [t.name for t in (await client.list_tools()).tools] == ["review_draft"]
            assert (await client.call_tool("unknown", {})).isError
            assert (await client.call_tool("review_draft", {**PACKET, "url": "https://example.com"})).isError
            actual = await client.call_tool("review_draft", PACKET)
            assert not actual.isError, actual
            result = json.loads(actual.content[0].text)
            assert result["verdict"] == "FIX", result
            print("PASS: one MCP tool, invalid options rejected, real review returned FIX")

asyncio.run(main())
