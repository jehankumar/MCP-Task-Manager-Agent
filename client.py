import asyncio
from mcp import Client, StdioServerParameters


async def get_mcp_tools():

    server = StdioServerParameters(
        command="python",
        args=["server.py"]
    )

    async with Client(server) as client:

        result = await client.list_tools()

        return result.tools


async def call_mcp_tool(tool_name, arguments):

    server = StdioServerParameters(
        command="python",
        args=["server.py"]
    )

    async with Client(server) as client:

        result = await client.call_tool(
            tool_name,
            arguments
        )

        return result


if __name__ == "__main__":

    async def main():

        tools = await get_mcp_tools()

        print("Available MCP tools:")

        for tool in tools:
            print("-", tool.name)

    asyncio.run(main())