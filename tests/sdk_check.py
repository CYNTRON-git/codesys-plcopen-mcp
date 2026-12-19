"""Optional actual MCP client check; uses the already installed Python SDK, never installs it."""

import asyncio
import json
import sys
from importlib.metadata import version
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def run():
    root = Path(__file__).resolve().parents[1]
    command = StdioServerParameters(
        command=sys.executable,
        args=[
            "-IB",
            str(root / "codesys_mcp.py"),
            "--root",
            str(root / "examples"),
            "--share",
            "A=v1.xml",
            "--share",
            "B=v2.xml",
            "--share",
            "IO=addresses.xml",
            "--serve",
        ],
    )
    async with (
        stdio_client(command) as (source, sink),
        ClientSession(source, sink) as client,
    ):
        # Compare protocol keys across SDK 1.x/2.x Python naming conventions.
        info = (await client.initialize()).model_dump(by_alias=True)
        tools = (await client.list_tools()).tools
        if len(tools) != 5 or not all(t.annotations.model_dump(by_alias=True)["readOnlyHint"] for t in tools):
            raise RuntimeError("Unexpected contract")
        for name, args, expected in (
            ("codesys_catalog", {}, None),
            ("codesys_outline", {"project": "A"}, 6),
            ("codesys_diff", {"before": "A", "after": "B"}, 4),
            ("codesys_review", {"before": "A", "after": "B"}, 4),
            ("codesys_address_map", {"project": "IO", "addressing": "byte", "overlaps_only": True}, 4),
        ):
            answer = (await client.call_tool(name, args)).model_dump(by_alias=True)
            if answer["isError"] or json.loads(answer["content"][0]["text"]).get("total") != expected:
                raise RuntimeError(name)
        with_error = await client.call_tool("codesys_outline", {"project": "missing"})
        if not with_error.model_dump(by_alias=True)["isError"]:
            raise RuntimeError("unknown alias")
        print(
            "PASS SDK",
            version("mcp"),
            info["protocolVersion"],
            "5 tools, 5 valid calls, 1 rejection",
        )


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(run(), 20))
