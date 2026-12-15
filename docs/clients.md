# Set up a local MCP client

The adapter runs as a local POSIX child process on macOS or Linux. A supported development machine can export with the CODESYS IDE; transfer approved XML to the machine that runs the client. A Windows client that launches Windows executables natively is not supported. Linux under WSL is an unverified environment for this repository; a Windows client would need to launch a Linux-side process explicitly.

1. Clone or unpack the repository.
2. Run the [demo CLI command](../README.md#try-it-in-one-minute).
3. Find the absolute Python path with `command -v python3`; use a maintained Python 3.12+ installation. Include `-IB`, the repository script path, a separate trusted export folder, your explicit aliases, then `--serve`.
4. Register the server in a client that supports local stdio. Reload its tools or restart its session. Expect exactly three tools, all prefixed `codesys_`.

## Codex CLI

Run the [README setup](../README.md#use-it-in-an-mcp-client) from the repository root. Inspect the result with `codex mcp get codesys-plcopen`. Use the fixture setup first. To use your own exports change `--root` and the relative XML names, not the Python script location.

## VS Code

Use the local user-profile MCP configuration or a workspace-specific `.vscode/mcp.json`. Adjust the three absolute paths below before use. If you write this to a workspace file, do not commit actual local paths or private profiles. See [VS Code's MCP server guide](https://code.visualstudio.com/docs/agent-customization/mcp-servers).

```json
{
  "servers": {
    "codesys-plcopen": {
      "type": "stdio",
      "command": "/absolute/path/to/python3",
      "args": [
        "-IB",
        "/absolute/path/to/codesys-plcopen-mcp/codesys_mcp.py",
        "--root",
        "/absolute/path/to/approved-exports",
        "--share",
        "Before=before.xml",
        "--share",
        "After=after.xml",
        "--serve"
      ]
    }
  }
}
```

For hosts that use an `mcpServers` wrapper, place the same `command` and `args` directly inside its server entry; omit `type` if that host doesn't accept it. Consult the host's own documentation. The repository does not need API tokens or additional environment variables.

## Refresh, revoke, troubleshoot

- The process reads all allowlisted files once at startup. To refresh or revoke a snapshot, stop the server process, edit the configuration or files, and restart. This does not retract tool results that the client already saved.
- Add an alias via operator configuration, not via a chat request. To reuse a fixed alias with a new file, restart and verify catalog SHA-256 before comparing again.
- If the host reports that the process exited, run the equivalent CLI command from a terminal. `update_python_expat` means the linked XML library needs updating. `file_or_stream_unavailable` means a path or permissions likely need checking. `not_plcopen_project` indicates an unsupported root/namespace. `external_or_active_xml` is an intentional rejection; use a clean export rather than relaxing the boundary.
- If a host rejects lifecycle negotiation, use a host or compatibility mode that supports MCP 2025-11-25 or one of the revisions listed in the [README](../README.md#compatibility-and-documentation). The one-shot CLI is available independently.

[Return to README](../README.md) · [Security notes](../SECURITY.md)
