# Changelog

## Unreleased

- Add `codesys_address_map` for paged review of explicit IEC addresses and possible overlaps in one PLCopen export. The caller selects byte or word bit addressing. The optional client test now supports Python MCP SDK 1.x and 2.x.
- Add `codesys_review` for compact counts by declaration type and changed POU component. POU rows now expose a separate explicit-interface fingerprint without changing the existing body/whole-node digests.

- Named global variable lists are indexed separately in each supported configuration, resource or application scope. A true duplicate in the same scope still fails closed.
- The declaration profile is now `tc6-outline-v2`. Project-level and anonymous GVL keys are unchanged; recompute cached v1 outlines/diffs to use scoped named keys.

## 0.1.0

- Initial standalone release of the offline PLCopen XML CLI and local MCP server.
- Catalog, outline and diff for approved, immutable CODESYS 3.5 snapshots and standard TC6 0200/0201 declarations, including known CODESYS Application export envelopes.
- Coverage warnings and bounded fail-closed input handling.
- Synthetic fixtures, dependency-free subprocess checks, optional SDK smoke test, and English/Russian instructions.
