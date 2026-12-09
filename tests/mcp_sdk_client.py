#!/usr/bin/env python3
"""Official Python MCP SDK v1 compatibility (CI only, no model/API calls)."""
import asyncio,json,pathlib,sys
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
ROOT=pathlib.Path(__file__).resolve().parents[1]
async def main():
    for profile,expected in (("public",3),("creator",4),("operator",5)):
        params=StdioServerParameters(command=sys.executable,args=["-I","-B",str(ROOT/"mcp_server/server.py"),"--profile",profile])
        async with stdio_client(params) as (read,write):
            async with ClientSession(read,write) as client:
                init=await client.initialize()
                assert init.protocolVersion=="2025-11-25"
                tools=await client.list_tools()
                assert len(tools.tools)==expected
                assert all(t.annotations and t.annotations.readOnlyHint for t in tools.tools)
                catalog=await client.call_tool("game_catalog",arguments={})
                assert not catalog.isError and len(json.loads(catalog.content[0].text)["games"])==3
                # Unknown or forbidden tools must fail even when bypassing discovery.
                forbidden="review_status" if profile!="creator" else "backup_status"
                denied=await client.call_tool(forbidden,arguments={})
                assert denied.isError
        print("Official SDK legacy stdio profile:",profile,"PASS")
asyncio.run(asyncio.wait_for(main(),timeout=45))
