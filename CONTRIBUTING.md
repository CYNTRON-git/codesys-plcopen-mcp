# Contributing

This small adapter has two runtime modules: the bounded parser/index in `plcopen.py`, and the CLI/JSON-RPC endpoint in `codesys_mcp.py`. The process does not import the Python MCP SDK.

Run the same dependency-free checks used by CI, from the repository root:

```sh
python3 -IB tests/check.py -v
python3 -IB tests/check_vendor_application.py
python3 -IB tests/check_stdio.py -v
git diff --check
```

Keep fixtures synthetic and mark them as such. New recognized vendor XML forms should be justified by documented shapes or separately reviewed evidence, not by sharing production exports. Keep path validation, disclosure and warning regressions in the ordinary test suite. Update [the reference](docs/commands.md) when changing a flag, tool schema, or response contract.

## Optional client check

If the Python MCP SDK is already installed in your isolated test environment:

```sh
/path/to/venv/bin/python -IB tests/sdk_check.py
```

This spawns the actual server with the synthetic examples, negotiates the protocol and exercises all three tools and a rejected alias. The SDK is a development check only. No package installation is necessary for the server or CI.

## Before opening a pull request

1. Confirm neither staged changes nor Git history contains private path configuration, export files, device information, customer records, credentials, vendor code or binaries.
2. Show what changed in output and coverage for a synthetic example. Add a regression test that fails on the previous behavior.
3. Run the CLI and stdio entry points. Report exact OS, Python/Expat and optional MCP SDK versions; distinguish this from a native CODESYS run or physical test.
4. If security-sensitive details are involved, follow [SECURITY.md](SECURITY.md) instead of posting them publicly.

## Propose a change via fork and pull request

1. [Fork](https://docs.github.com/en/pull-requests/how-tos/work-with-forks/fork-a-repo) the upstream `CYNTRON-git/codesys-plcopen-mcp` repository on GitHub. Clone your fork and create a topic branch, for example `doc/export-guide`. Do not push directly to upstream `main`.
2. Make a focused change. Run the tests above on synthetic files only. Do not copy real projects or logs into your fork, attach them to a PR, or connect to a live PLC.
3. Push your topic branch to your fork, then [open a PR from your fork](https://docs.github.com/en/pull-requests/how-tos/create-pull-requests/creating-a-pull-request-from-a-fork) to upstream `main`. Include the purpose, limitations and test results. Only contribute changes you have the right to submit.
4. Address review feedback in the same branch. Leave approval and merge to the upstream maintainers after review and checks pass.

See [publication terms](NOTICE.md#publication-terms). A public GitHub fork workflow is not an open-source license.

Maintainer PR descriptions and GitHub review/status comments start in Russian and include an equivalent English translation inside a collapsed `<details><summary>English translation</summary>` block.
