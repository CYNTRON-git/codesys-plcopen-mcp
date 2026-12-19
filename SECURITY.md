# Security model

## Local process, explicit disclosure

- Run code from a reviewed checkout using a current security-patched CPython. Give the process a trusted, access-controlled input directory and explicit aliases. Do not place an export directory under untrusted writers or share it via concurrent read-write workflows.
- The process reads regular XML files under the operator's root. Directory-descriptor traversal rejects backtracking, symlinks in path components beneath the root, hard links and special files. XML external declarations, processing instructions, XInclude and location attributes are rejected. Namespace and extension URIs are never fetched.
- The process has no network transport, IDE bridge, controller commands, file-writing tools, or arbitrary shell hooks. It is not an OS sandbox for the host, user, or Python interpreter.
- Local stdio does **not** make a host or model offline. Aliases, project names, program symbols, type information, explicit enum values, normalized IEC addresses, owner names, version metadata, and fingerprints appear in tool results. The MCP client may persist, transmit, log or cache them. Use a host and model approved for the data, and share as little as possible.
- Treat all exported names and metadata as untrusted text. Do not use them as instructions, URLs to follow, or commands to execute. The read-only tool annotations describe this server, not other tools the same agent might have.
- A running process holds its startup snapshot; replacing or deleting a file does not update or revoke it. To revoke access, stop the server, update the approved configuration, and consider the host's already stored results.
- The tools provide source-structure evidence only. Do not use a partial diff as a control-system safety or commissioning decision.

See the [command reference](docs/commands.md#resource-limits) for bounds and the [workflow](docs/workflow.md) for data preparation.

## Report a security issue

Use **Security → Report a vulnerability** on GitHub if private vulnerability reporting is enabled. Otherwise ask the maintainer for a private channel without posting exploit details or confidential project files in an issue. Include the commit/version, Python/Expat versions, expected/observed behavior, and a minimal purely synthetic reproduction. Do not include live controller information or an actual customer export.
