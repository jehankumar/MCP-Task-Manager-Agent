import asyncio, sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def main():
    params = StdioServerParameters(command=sys.executable, args=["server.py"])
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            res = await s.call_tool("create_task", {"title": "test", "due_date": "2026-10-08"})
            print("isError:", res.isError)
            print("content:", res.content)
            print("structured:", getattr(res, "structuredContent", None))

asyncio.run(main())