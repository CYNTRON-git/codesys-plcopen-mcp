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
| `codesys_review` | `before`, `after` | Compact indexed counts by kind and change, separate POU component counts, snapshot coverage and warnings |
| `codesys_address_map` | `project`, `addressing` | Explicit IEC addresses, unresolved declarations and possible overlaps within each indexed owner and area |

Outline and diff optionally accept `section` in `pou`, `variable`, `type`, `field`, `member`, or `global`; nonnegative `offset` ≤24,000 (default 0); and `limit` 1–50 (default 25). A page may be shorter because of its size cap. Pass `next_offset` to continue until it is null. Unknown arguments are rejected. Compare the result's linked snapshot SHA-256 across pages.

In MCP, a successful tool call has `isError: false` and its result is JSON in `content[0].text`. `isError: true` contains an error code rather than an empty success. JSON-RPC framing/handshake errors are separate. All successful tool results carry `scope: SOURCE` and `native_build: NOT_RUN`.

### Explicit IEC address map

```sh
python3 -IB codesys_mcp.py --root examples --share IO=addresses.xml \
  --call codesys_address_map --arguments '{"project":"IO","addressing":"byte","overlaps_only":true}'
```

Set `addressing` explicitly from the target's [CODESYS addressing mode](https://content.helpme-codesys.com/en/CODESYS%20Development%20System/_cds_operands_addresses.html). Bit addresses use `byte` (8 bits per position) or `word` (16 bits per position). This selection does not affect the other widths. In this synthetic example `%QX2.3` starts at bit 19 or 35, respectively. Only bit 19 overlaps `%QW1` (bits 16–31). Both modes report `%MD0` overlapping `%MB3` in the same resource. These can be intentional aliases.

The map reads the `address` attribute on indexed POU and global variables. It compares declarations only within one owner (project, application, configuration or resource) and memory area (`I`, `Q`, `M`). It does not follow instantiation, resolve cross-owner aliases, expand structure fields, parse ST expressions or consult device configuration. Review the full device tree separately.

- Bit forms accept a `BOOL` with a position and bit number, e.g. `%IX2.3` or `%I2.3`. The bit number must be below the selected unit size. `B`, `W`, `D` use zero-based units of 8, 16, 32 bits respectively. The supported scalar groups are `BYTE/SINT/USINT`, `WORD/INT/UINT` and `DWORD/DINT/UDINT/REAL`. A [BOOL without an explicit bit](https://content.helpme-codesys.com/en/CODESYS%20Development%20System/_cds_at_declaration.html) occupies one byte. Decimal positions accept up to nine digits and bit numbers up to two.
- Recognized rows include a normalized `address`, its `start_bit`, `width_bits`, and `overlap_count`. The count includes each other resolved declaration intersecting this range once, even outside the returned page. `example_overlap_key` identifies one such declaration when any exist.
- Unsupported syntax (including wildcards and hierarchical positions), unknown types and unsupported widths yield an `unresolved` reason. Unrecognized address text is withheld. `address_status` is `INCOMPLETE` and `total` is null if any address is unresolved, the declaration index is incomplete or no explicit addresses are present. `SUPPORTED_ONLY` covers the supported subset. An empty list cannot establish that a device has no mappings or aliases.
- `explicit_addresses`, `unresolved_addresses` and `overlapping_addresses` count declarations across the snapshot before filtering. The optional Boolean `overlaps_only` (default false) keeps only resolved rows with a positive count. `indexed_total` counts selected rows before paging. Use `offset` and `limit` as above, keeping the alias, hash, addressing mode and filter fixed. `section` is unavailable for this tool.

### Compact change review

Use the summary before asking for full diff rows. For example, from the repository root:

```sh
python3 -IB codesys_mcp.py --root examples --share A=v1.xml --share B=v2.xml \
  --call codesys_review --arguments '{"before":"A","after":"B"}'
```

The example has `indexed_total: 4`: one changed POU, variable, data type, and field. Its POU increments `body_and_interface`. A parent row and a member can both change; these are indexed rows, not independent review findings.

- Same `before` and `after` snapshot metadata as diff, including each snapshot's SHA-256, declaration coverage, and warnings. Review accepts only the two aliases; use outline/diff for filtering, pagination, or row details.
- `indexed_counts` has the six declaration kinds and an `added`, `removed`, and `changed` count for each. `indexed_total` is their sum. If either snapshot is incomplete, `total` is null; apparent additions/removals can reflect export scope or omissions. Confirm both exports cover the same objects even when the status is `SUPPORTED_ONLY`.
- `indexed_modified_pou_counts` groups **modified** POU rows exactly once into `body_only`, `interface_only`, `other_only`, `body_and_interface`, `body_and_other`, `interface_and_other`, or `body_interface_and_other`. Added/removed POUs are included only in `indexed_counts`. The counters have a fixed-size shape; review does not emit per-symbol lists or raw payloads.
- The body and interface labels are fingerprint changes to explicit XML elements, not semantic analysis. Other includes changes to POU attributes and XML outside those elements, or differences seen in the whole-node fingerprint but not accounted for by a changed body or interface. The residual comparison ignores standalone XML indentation; content inside a body or interface can still change its corresponding fingerprint through formatting or opaque extensions.

### Coverage and fingerprints

`SUPPORTED_ONLY` means the known declaration index was built without a detected omission that marks coverage incomplete. It is not a guarantee of full project coverage. `INCOMPLETE` means a limitation affected at least one compared snapshot. In that case, diff and review `total` are null. Their `indexed_total` and row data or counts refer only to indexed entries.

- Standard TC6 `types/pous`, data types and interface declarations are supported, plus recognized GVL layouts and exactly one known CODESYS application resource envelope. The known vendor application envelope recognizes exact POU, DUT and `MixedAttrsVarList` containers. Other vendor sections are not traversed generically.
- `vendor_declaration_envelope` notes known vendor declaration handling. `vendor_extensions_not_interpreted` is a reminder that extensions are not a complete object model. Warnings such as `nonstandard_declarations_omitted`, `no_supported_declarations`, and `unsupported_cds_application_envelope` mark incomplete coverage.
- Profile `tc6-outline-v2` scopes named global variable list (GVL) keys by owner. Project-level keys remain `global:Flags`; for example, configuration, resource and application keys are `global:/configuration:Main/gvl:Flags`, `global:/configuration:Main/resource:A/gvl:Flags` and `global:/application:OfflineApp/gvl:Flags`. The corresponding variable keys begin with the same scoped prefix. Two lists with the same case-insensitive name in one owner remain an error. A move between owners is reported as a removal and an addition.
- Anonymous global lists still use an ordinal within their scope; reordering them can produce apparent changes. Existing project-level and anonymous keys are unchanged. Reindex saved snapshots with the same version rather than mixing cached `tc6-outline-v1` and `tc6-outline-v2` rows.
- Fingerprints preserve relevant element/text ordering and can change with formatting or opaque content. A POU reports language labels and fingerprints rather than the body. For POUs, `declaration_sha256` covers the complete POU element, including bodies, while `body_sha256` covers the bodies only and `interface_sha256` covers the explicit `interface` subtree only (or null when absent). These are parsed XML fingerprints: retained element text, whitespace, and nested metadata can affect them; literal XML comments are discarded by the parser. A body-only edit can change the whole-POU and body fingerprints without changing the interface fingerprint. Raw XML, initial values and program text are not returned; explicit enum values and declaration metadata are.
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
