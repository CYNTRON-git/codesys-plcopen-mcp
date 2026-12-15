"""Launch the documented Claude/stdio template against synthetic fixtures."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

repo = Path(__file__).resolve().parents[1]
config = json.loads((repo / "examples/claude.mcp.example.json").read_text(encoding="utf-8"))
servers = config["mcpServers"]
assert set(servers) == {"codesys-plcopen"}
server = servers["codesys-plcopen"]
assert set(server) == {"type", "command", "args"} and server["type"] == "stdio"
assert server["command"] == "/absolute/path/to/python3"
prefix = "/absolute/path/to/codesys-plcopen-mcp/"
expected = ["-IB", prefix + "codesys_mcp.py", "--root", prefix + "examples",
            "--share", "A=v1.xml", "--share", "B=v2.xml", "--serve"]
assert server["args"] == expected
command = [sys.executable, *[str(repo / a.removeprefix(prefix)) if a.startswith(prefix) else a for a in expected]]
messages = [
    {"method": "initialize", "id": 1, "params": {"protocolVersion": "2025-11-25",
     "capabilities": {}, "clientInfo": {"name": "config-fixture", "version": "1"}}},
    {"method": "notifications/initialized"},
    {"method": "tools/list", "id": 2},
    {"method": "tools/call", "id": 3, "params": {"name": "codesys_catalog", "arguments": {}}},
]
with tempfile.TemporaryDirectory() as other_cwd:
    p = subprocess.run(command, cwd=other_cwd, capture_output=True, timeout=10,
                       input="".join(json.dumps({"jsonrpc": "2.0", **m}) + "\n" for m in messages).encode())
assert p.returncode == 0 and p.stderr == b""
init, listing, catalog = [json.loads(line) for line in p.stdout.splitlines()]
assert [init["id"], listing["id"], catalog["id"]] == [1, 2, 3]
assert init["result"]["protocolVersion"] == "2025-11-25"
assert "codesys_catalog" in {tool["name"] for tool in listing["result"]["tools"]}
assert not catalog["result"]["isError"]
data = json.loads(catalog["result"]["content"][0]["text"])
assert data["scope"] == "SOURCE" and data["native_build"] == "NOT_RUN"
assert [p["id"] for p in data["projects"]] == ["A", "B"]
assert not any(x.encode() in p.stdout for x in (str(repo), "v1.xml", "v2.xml"))
print("client_example=PASS (real stdio child; Claude Code client not exercised)")
