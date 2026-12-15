# CODESYS PLCopen MCP

**Review PLC changes offline, before opening a controller session.**

Compare two CODESYS 3.5 PLCopen XML exports in an MCP client or on the command line. See which declarations changed, and whether a POU body has a different fingerprint, without returning the program body to the client.

`local stdio` · `read-only` · `Python standard library` · source-visible · [По-русски](docs/ru.md)

```mermaid
flowchart LR
    A["CODESYS 3.5 IDE"] -->|"Manual PLCopen XML export"| B["Operator-selected files"]
    B -->|"Load once at startup"| C["Offline declaration index"]
    C -->|"Local stdio"| D["MCP client"]
    C -->|"One command, JSON"| E["Terminal"]
```

## Try it in one minute

Download or clone this repository, then open a terminal in its root. Use a currently security-patched CPython on macOS or Linux. The runtime has **no pip dependencies**; the two sample XML files are synthetic.

```sh
python3 -IB codesys_mcp.py --root examples --share A=v1.xml --share B=v2.xml \
  --call codesys_diff --arguments '{"before":"A","after":"B"}'
```

Expect four changed rows: `Meter`, its field `Samples`, the function block `Sample`, and its output `Value`. For example, `Samples` changes from `ARRAY[0..3] OF INT` to `ARRAY[0..7] OF DINT`. An aggregate and one of its members can both appear; those are not independent faults.

## Use it in an MCP client

The client launches a child process with the same arguments and `--serve` instead of `--call`. Allocate a separate export folder and share only the exact files the client may read.

```sh
PY="$(command -v python3)"
codex mcp add codesys-plcopen -- "$PY" -IB "$PWD/codesys_mcp.py" \
  --root "$PWD/examples" --share A=v1.xml --share B=v2.xml --serve
codex mcp list
```

Use absolute paths so the host can start the server from another directory. To disconnect it from Codex, run `codex mcp remove codesys-plcopen` and restart the session. See [client setup](docs/clients.md) for VS Code, generic stdio configuration, and how to revoke a snapshot.

## What it can tell you

| Tool | Question it answers | Takes |
| --- | --- | --- |
| `codesys_catalog` | Which snapshots were shared, and what did the parser recognize? | No arguments |
| `codesys_outline` | What POUs, variables, data types, fields, enum members, or globals were indexed? | `project` |
| `codesys_diff` | Which indexed declarations were added, removed, or changed? | `before`, `after` |

Both outline and diff support filters and paging. The result is a **partial structural index**. Always check the export scope, coverage, and warnings before interpreting the result. Unchanged indexed declarations do not imply that two native projects or their behavior are identical.

### What it intentionally does not do

- Open native `.project`, `.projectarchive`, or proprietary `.export` files.
- Call the CODESYS SDK, automate the IDE, run Structured Text, compile, simulate, or resolve libraries and hardware configuration.
- Discover or connect to a PLC, make runtime changes, or offer a network listener.
- Return raw XML, Structured Text (ST), filesystem paths, or arbitrary other files.

**The client receives project names, symbols, types, enum values, metadata, and fingerprints.** A stdio server is local, but its host may send tool results to an online model. Choose exports according to the host's data handling policy. Stop existing processes when sharing changes.

## Compatibility and documentation

| Layer | Scope |
| --- | --- |
| Export | PLCopen XML TC6 `tc6_0200` and `tc6_0201`, including known CODESYS 3.5 application envelopes; unsupported layouts report limited coverage |
| Server | macOS/Linux, CPython 3.12 or later with security updates and Expat ≥2.6.0; no native Windows launcher |
| MCP | stdio; advertises 2025-11-25 and negotiates 2025-06-18, 2025-03-26, and 2024-11-05; no HTTP/SSE |
| Evidence | Source-level tooling; no dependency on CODESYS software to run the included tests |

- [Export and compare like-for-like revisions](docs/workflow.md)
- [Install and configure an MCP client](docs/clients.md)
- [CLI and tool reference](docs/commands.md)
- [Security and trust boundaries](SECURITY.md)
- [Contribution guide](CONTRIBUTING.md) and [agent instructions](AGENTS.md)
- [Provenance, credits and publication terms](NOTICE.md) and [release notes](CHANGELOG.md)

## Local verification

```sh
python3 -IB tests/check.py
python3 -IB tests/check_vendor_application.py
python3 -IB tests/check_stdio.py
```

The test files use synthetic data, start the actual stdio process, and require no IDE, network, or PLC. An [optional Python MCP SDK check](CONTRIBUTING.md#optional-client-check) runs against the same entry point.
