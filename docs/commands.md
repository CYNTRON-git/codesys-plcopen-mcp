# CLI and MCP reference

## Process start

```text
python3 -IB codesys_mcp.py --root DIRECTORY --share ID=RELATIVE.xml [--share ID=RELATIVE.xml …] --serve
python3 -IB codesys_mcp.py --root DIRECTORY --share ID=RELATIVE.xml [--share ID=RELATIVE.xml …] --call TOOL [--arguments JSON_OBJECT]
```

- `--root`: trusted directory chosen by the local operator. Prefer an absolute path in client configuration.
- `--share`: repeat up to eight times. The ASCII alias starts with a letter or digit and is up to 48 characters including letters, digits, hyphens, and underscores. Aliases are case-sensitive. Paths are relative to the root and must name ordinary `.xml` files, not links. They are never accepted as tool arguments.
- `--serve`: read and write newline-delimited UTF-8 JSON-RPC on stdin/stdout. Supports `initialize`, `notifications/initialized`, `ping`, `tools/list`, and `tools/call`. There is no separate runtime prompt.
- `--call`: call one tool and print its JSON result. `--arguments` defaults to an empty object. Exit status 0 means the request was answered, not that a diff is empty. Exit status 2 means invalid input/configuration or execution rejection; diagnostics are emitted to stderr.
- `-IB`: the Python interpreter must run isolated and without bytecode writes. Arguments to Python must precede the script path.

## Calls

| Tool | Required JSON object entries | Returns |
| --- | --- | --- |
| `codesys_catalog` | None; pass `{}` | `projects`: aliases, SHA-256 of input bytes, size, recognized sections, XML namespace, selected metadata and coverage warnings |
| `codesys_outline` | `project` | `items`: rows with stable declaration keys, kind, ordinal where relevant, types, qualifiers and fingerprints |
| `codesys_diff` | `before`, `after` | `items`: added/removed/changed rows with before/after; `bytes_equal`, `comparison_status`, `indexed_total` |

Outline and diff optionally accept `section` in `pou`, `variable`, `type`, `field`, `member`, or `global`; nonnegative `offset` ≤24,000 (default 0); and `limit` 1–50 (default 25). A page may be shorter because of its size cap. Pass `next_offset` to continue until it is null. Unknown arguments are rejected. Compare the result's linked snapshot SHA-256 across pages.

In MCP, a successful tool call has `isError: false` and its result is JSON in `content[0].text`. `isError: true` contains an error code rather than an empty success. JSON-RPC framing/handshake errors are separate. All successful tool results carry `scope: SOURCE` and `native_build: NOT_RUN`.

### Coverage and fingerprints

`SUPPORTED_ONLY` means the known declaration index was built without a detected omission that marks coverage incomplete. It is not a guarantee of full project coverage. `INCOMPLETE` means a limitation affected at least one compared snapshot. In that case, diff `total` is null, and `indexed_total`, `items` and `next_offset` refer only to indexed entries.

- Standard TC6 `types/pous`, data types and interface declarations are supported, plus recognized GVL layouts and exactly one known CODESYS application resource envelope. The known vendor application envelope recognizes exact POU, DUT and `MixedAttrsVarList` containers. Other vendor sections are not traversed generically.
- `vendor_declaration_envelope` notes known vendor declaration handling. `vendor_extensions_not_interpreted` is a reminder that extensions are not a complete object model. Warnings such as `nonstandard_declarations_omitted`, `no_supported_declarations`, and `unsupported_cds_application_envelope` mark incomplete coverage.
- Profile `tc6-outline-v2` scopes named global variable list (GVL) keys by owner. Project-level keys remain `global:Flags`; for example, configuration, resource and application keys are `global:/configuration:Main/gvl:Flags`, `global:/configuration:Main/resource:A/gvl:Flags` and `global:/application:OfflineApp/gvl:Flags`. The corresponding variable keys begin with the same scoped prefix. Two lists with the same case-insensitive name in one owner remain an error. A move between owners is reported as a removal and an addition.
- Anonymous global lists still use an ordinal within their scope; reordering them can produce apparent changes. Existing project-level and anonymous keys are unchanged. Reindex saved snapshots with the same version rather than mixing cached `tc6-outline-v1` and `tc6-outline-v2` rows.
- Fingerprints preserve relevant element/text ordering and can change with formatting or opaque content. A POU reports language labels and fingerprints rather than the body. For POUs, `declaration_sha256` covers the complete POU element, including bodies, while `body_sha256` covers the bodies only. A body-only edit can change both fields without changing the interface. Raw XML, initial values and program text are not returned; explicit enum values and declaration metadata are.
- Not a TC6 XSD validator, semantic ST comparator, cross-reference resolver, project diff for native files, or full device/task/visualization inventory.

## Resource limits

| Resource | Bound |
| --- | --- |
| Approved snapshots | 1–8 |
| Input bytes | 8 MiB per XML; 32 MiB for all snapshots |
| Single XML | 80,000 element nodes; depth 64; 12,000 declaration rows |
| JSON-RPC request | 16 KiB per UTF-8 line, including newline |
| Result page | 50 rows and 128 KiB of row data before output wrapping |

No DTD, entity declarations, processing instructions, XInclude or resolving external references. URI strings identifying XML namespaces and known extensions are inspected as inert data and never fetched. Startup is all-or-nothing if any shared export fails.

[Return to README](../README.md) · [Client setup](clients.md)
