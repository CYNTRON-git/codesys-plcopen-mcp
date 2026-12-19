"""Local regression suite. No project, network, installed IDE or MCP SDK needed."""

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from importlib import import_module
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
server = import_module("codesys_mcp")
plc = import_module("plcopen")

EXAMPLES = ROOT / "examples"
V1 = (EXAMPLES / "v1.xml").read_bytes()
V2 = (EXAMPLES / "v2.xml").read_bytes()


def index(data):
    xml = plc.parse(data)
    return plc.Index(xml).build(xml, data)


class Project(unittest.TestCase):
    def setUp(self):
        self.snap = plc.load(EXAMPLES, ["A=v1.xml", "B=v2.xml"])

    def test_metadata(self):
        first = server.call(self.snap, "codesys_catalog", {})["projects"][0]
        self.assertEqual(first["project_name"], "Demo")
        self.assertEqual(first["sha256"], plc.sha(V1))
        self.assertEqual(first["counts"]["field"], 2)

    def test_tc6_0200(self):
        old = index(V1.replace(b"tc6_0201", b"tc6_0200"))
        self.assertEqual(old.rows["pou:sample"]["pou_type"], "functionBlock")

    def test_structure(self):
        rows = self.snap["A"].rows
        self.assertEqual(rows["type:meter/struct:samples"]["type"], "ARRAY[0..3] OF INT")
        self.assertEqual(rows["pou:sample/inputvars:source"]["type"], "Meter")
        self.assertEqual(rows["pou:sample"]["languages"], ["ST"])

    def test_cyrillic(self):
        value = "Датчик"
        snap = index(V1.replace(b"Meter", value.encode()))
        self.assertEqual(snap.rows["type:датчик"]["type"], "STRUCT")

    def test_enums_return_type(self):
        enum = b'<dataType name="Mode"><baseType><enum><values><value name="Off" value="0"/></values></enum></baseType></dataType>'
        edited = V1.replace(b"</dataTypes>", enum + b"</dataTypes>").replace(
            b'="functionBlock"', b'="function"'
        )
        edited = edited.replace(b"<interface>", b"<interface><returnType><BOOL/></returnType>")
        rows = index(edited).rows
        self.assertEqual(rows["type:mode/member:off"]["explicit_value"], "0")
        self.assertEqual(rows["pou:sample"]["return_type"], "BOOL")

    def test_vendor_globals(self):
        gvl = b'<addData><data name="http://www.3s-software.com/plcopenxml/globalvars" handleUnknown="implementation"><globalVars name="GVL"><variable name="v"><type><REAL/></type></variable></globalVars></data></addData>'
        snap = index(V1.replace(b"</project>", gvl + b"</project>"))
        self.assertIn("vendor_extensions_not_interpreted", snap.info["warnings"])
        self.assertEqual(snap.rows["global:gvl/globalvars:v"]["type"], "REAL")

    def test_vendor_pou(self):
        extra = b'<addData><data name="http://www.3s-software.com/plcopenxml/pou" handleUnknown="implementation"><pou name="Another" pouType="program"/></data></addData>'
        snap = index(V1.replace(b"</project>", extra + b"</project>"))
        self.assertIn("vendor_declaration_envelope", snap.info["warnings"])
        self.assertIn("pou:another", snap.rows)

    def test_unknown_payload(self):
        extra = b'<addData><data name="urn:other" handleUnknown="discard"><globalVars name="Unknown"/></data></addData>'
        snap = index(V1.replace(b"</project>", extra + b"</project>"))
        self.assertIn("nonstandard_declarations_omitted", snap.info["warnings"])
        self.assertNotIn("global:unknown", snap.rows)

    def test_multiple_bodies(self):
        data = V1.replace(b"</body>", b"</body><body><FBD/></body>")
        self.assertEqual(index(data).rows["pou:sample"]["languages"], ["ST", "FBD"])

    def test_unnamed_globals(self):
        group = b'<globalVars nonpersistent="true"><variable name="v"><type><REAL/></type></variable></globalVars>'
        both = (
            b'<configurations><configuration name="Demo">'
            + group
            + group
            + b"</configuration></configurations>"
        )
        original = V1.replace(b"<configurations/>", both)
        snap = index(original)
        self.assertIn("anonymous_global_ordinal", snap.info["warnings"])
        self.assertIn("global:/configuration:demo/#2", snap.rows)
        item = snap.rows["global:/configuration:demo/#1/globalvars:v"]
        self.assertEqual(item["qualifiers"], {"nonpersistent": "true"})
        changed = index(original.replace(b"<REAL/>", b"<LREAL/>", 1))
        self.assertEqual(len(list(server.compare(snap, changed))), 2)

    def test_global_scope_in_interface(self):
        group = b'<globalVars name="Internal"><variable name="flag"><type><BOOL/></type></variable></globalVars>'
        snap = index(V1.replace(b"</interface>", group + b"</interface>"))
        self.assertNotIn("global:internal", snap.rows)
        self.assertIn("pou:sample/globalvars:flag", snap.rows)
        self.assertFalse(snap.info["warnings"])

    def test_no_source(self):
        out = server.call(self.snap, "codesys_outline", {"project": "A"})
        text = json.dumps(out)
        self.assertNotIn("Value :=", text)
        self.assertNotIn("v1.xml", text)
        self.assertEqual(out["native_build"], "NOT_RUN")

    def test_diff(self):
        args = {"before": "A", "after": "B"}
        out = server.call(self.snap, "codesys_diff", args)
        self.assertEqual(out["total"], 4)
        self.assertFalse(out["bytes_equal"])
        self.assertEqual({row["change"] for row in out["items"]}, {"changed"})
        self.assertEqual(out, server.call(self.snap, "codesys_diff", args))

    def test_review_pou_component_classification_and_digest_contract(self):
        body_edit = (b"Source.Samples[0]", b"Source.Samples[3]")
        interface_edit = (
            b'<variable name="Value"><type><INT/></type></variable>',
            b'<variable name="Value"><type><DINT/></type></variable>',
        )
        other_edit = (b'pouType="functionBlock"', b'pouType="functionBlock" globalId="fixture-id"')
        before = self.snap["A"].rows["pou:sample"]
        for edits, classification in (
            ((body_edit,), "body_only"),
            ((interface_edit,), "interface_only"),
            ((other_edit,), "other_only"),
            ((body_edit, interface_edit), "body_and_interface"),
            ((body_edit, other_edit), "body_and_other"),
            ((interface_edit, other_edit), "interface_and_other"),
            ((body_edit, interface_edit, other_edit), "body_interface_and_other"),
        ):
            with self.subTest(classification=classification):
                xml = V1
                for old, new in edits:
                    self.assertEqual(xml.count(old), 1)
                    xml = xml.replace(old, new)
                snaps = {"A": self.snap["A"], "B": index(xml)}
                after = snaps["B"].rows["pou:sample"]
                self.assertNotEqual(before["declaration_sha256"], after["declaration_sha256"])
                self.assertEqual(before["body_sha256"] != after["body_sha256"], body_edit in edits)
                self.assertEqual(
                    before["interface_sha256"] != after["interface_sha256"], interface_edit in edits
                )
                out = server.call(snaps, "codesys_review", {"before": "A", "after": "B"})
                self.assertEqual(out["comparison_status"], "SUPPORTED_ONLY")
                self.assertEqual(out["indexed_total"], 2 if interface_edit in edits else 1)
                self.assertEqual(out["indexed_counts"]["pou"], {"added": 0, "removed": 0, "changed": 1})
                self.assertEqual(out["indexed_modified_pou_counts"][classification], 1)
                self.assertEqual(sum(out["indexed_modified_pou_counts"].values()), 1)
                self.assertNotIn("fixture-id", json.dumps(out))
                self.assertNotIn("items", out)

    def test_review_missing_interface_and_whole_node_only_change(self):
        start = V1.index(b"<interface>")
        end = V1.index(b"</interface>") + len(b"</interface>")
        without_interface = index(V1[:start] + V1[end:])
        self.assertIsNone(without_interface.rows["pou:sample"]["interface_sha256"])
        data = {"A": self.snap["A"], "B": without_interface}
        args = {"before": "A", "after": "B"}
        out = server.call(data, "codesys_review", args)
        self.assertEqual(out["indexed_modified_pou_counts"]["interface_only"], 1)
        self.assertEqual(out["indexed_total"], 3)
        self.assertEqual(out["indexed_counts"]["variable"]["removed"], 2)

        # Only change the whitespace between explicit groups, not their subtrees.
        formatting = index(V1.replace(b"</interface>\n", b"</interface>\n\n"))
        changed = server.call({"A": self.snap["A"], "B": formatting}, "codesys_review", args)
        self.assertEqual(changed["indexed_modified_pou_counts"]["other_only"], 1)

    def test_review_counts_renames_and_empty_or_metadata_only_comparisons(self):
        def review_with(after):
            return server.call({"a": self.snap["A"], "b": after}, "codesys_review", {"before": "a", "after": "b"})

        identical = review_with(self.snap["A"])
        self.assertTrue(identical["bytes_equal"])
        self.assertEqual(identical["indexed_total"], 0)

        metadata_only = review_with(index(V1.replace(b'name="Demo"', b'name="AnotherDemo"')))
        self.assertFalse(metadata_only["bytes_equal"])
        self.assertEqual(metadata_only["total"], 0)
        self.assertEqual(sum(metadata_only["indexed_modified_pou_counts"].values()), 0)

        commented = review_with(index(V1.replace(b"<interface>", b"<interface><!--fixture-->", 1)))
        self.assertFalse(commented["bytes_equal"])
        self.assertEqual(commented["indexed_total"], 0)

        renamed = review_with(index(V1.replace(b'name="Sample"', b'name="OtherSample"')))
        self.assertEqual(renamed["indexed_counts"]["pou"], {"added": 1, "removed": 1, "changed": 0})
        self.assertEqual(renamed["indexed_counts"]["variable"], {"added": 2, "removed": 2, "changed": 0})
        self.assertEqual(renamed["indexed_total"], 6)
        self.assertEqual(sum(renamed["indexed_modified_pou_counts"].values()), 0)

    def test_removed_added(self):
        snap = {"a": index(V1), "b": index(V1.replace(b'="Value"', b'="Reading"'))}
        out = server.call(
            snap, "codesys_diff", {"before": "a", "after": "b", "section": "variable"}
        )
        self.assertEqual({row["change"] for row in out["items"]}, {"added", "removed"})

    def test_distinguish_metadata(self):
        snap = {"a": index(V1), "b": index(V1.replace(b"Demo", b"Demo2"))}
        out = server.call(snap, "codesys_diff", {"before": "a", "after": "b"})
        self.assertEqual(out["total"], 0)
        self.assertFalse(out["bytes_equal"])

    def test_same(self):
        out = server.call(self.snap, "codesys_diff", {"before": "A", "after": "A"})
        self.assertTrue(out["bytes_equal"])
        self.assertEqual(out["total"], 0)

    def test_pagination(self):
        args = {"project": "A", "section": "field", "limit": 1}
        first = server.call(self.snap, "codesys_outline", args)
        second = server.call(self.snap, "codesys_outline", {**args, "offset": first["next_offset"]})
        self.assertNotEqual(first["items"], second["items"])
        self.assertIsNone(second["next_offset"])

    def test_bad_arguments(self):
        for args in (
            {"project": "../demo"},
            {"project": "A", "root": "examples"},
            {"project": "A", "limit": True},
            {"project": "A", "offset": -1},
            {"project": "A", "section": []},
            {},
            [],
            None,
        ):
            with self.subTest(args=args), self.assertRaises(plc.Rejected):
                server.call(self.snap, "codesys_outline", args)

    def test_ambiguity(self):
        variant = V1.replace(b'="Valid"', b'="samples"')
        with self.assertRaisesRegex(plc.Rejected, "ambiguous_symbol"):
            index(variant)

    def test_unsupported(self):
        for data in (b"<project/>", b"<foo>", b"PK", V1.replace(b"<types>", b"<types/><types>")):
            with self.subTest(prefix=data[:12]), self.assertRaises(plc.Rejected):
                index(data)

    def test_active_xml(self):
        for content in (
            b'<!DOCTYPE project [<!ENTITY x "x">]>',
            b'<!DOCTYPE project SYSTEM "urn:fixture">',
            b'<?xml-stylesheet type="text/xsl" href="style.xsl"?>',
            b'<xi:include xmlns:xi="http://www.w3.org/2001/XInclude" href="demo.xml"/>',
            b'<extra xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:schemaLocation="urn:fixture"/>',
            b'<extra xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="demo.xml"/>',
        ):
            token = b"<project " if content.startswith((b"<!", b"<?")) else b"<types>"
            with (
                self.subTest(token=content),
                self.assertRaisesRegex(plc.Rejected, "external_or_active_xml"),
            ):
                index(V1.replace(token, content + token))

    def test_utf8(self):
        self.assertEqual(index(b"\xef\xbb\xbf" + V1).rows, self.snap["A"].rows)
        for data in (V1.decode().encode("utf-16"), V1.replace(b"utf-8", b"iso-8859-1")):
            with self.assertRaisesRegex(plc.Rejected, "expected_utf8"):
                index(data)

    def test_limits(self):
        for name in ("MAX_FILE", "MAX_ROWS", "MAX_DEPTH", "MAX_NODES"):
            with patch.object(plc, name, 1), self.assertRaises(plc.Rejected):
                index(V1)
        with (
            patch.object(plc, "MAX_TOTAL", len(V1)),
            self.assertRaisesRegex(plc.Rejected, "snapshot_budget"),
        ):
            plc.load(EXAMPLES, ["x=v1.xml", "y=v2.xml"])


class AddressMap(unittest.TestCase):
    def query(self, data, mode="byte", **options):
        return server.call({"A": index(data)}, "codesys_address_map",
                           {"project": "A", "addressing": mode, **options})

    def test_mixed_gvl_mirror_and_pou_share_application_address_space(self):
        data = (ROOT / "tests/fixtures/vendor-app-v1.xml").read_bytes()
        data = data.replace(b'name="Limit"', b'name="Limit" address="%IW1"')
        data = data.replace(b'name="Count"', b'name="Count" address="%iw001"')
        out = self.query(data)
        self.assertEqual(out["total"], 2)
        self.assertEqual(out["overlapping_addresses"], 2)
        for row in out["items"]:
            self.assertEqual(row["owner"], "application:Application")
            self.assertEqual(row["address"], "%IW1")
            self.assertEqual(row["overlap_count"], 1)
        self.assertNotIn("Count :=", json.dumps(out))

    def test_range_sweep_counts_direct_peers_and_touching_boundaries(self):
        # Repeated bits, one encompassing DWORD, adjacent bytes and a BOOL
        # at a word address. Verify each witness against a simple bit-set oracle.
        ranges = [
            ("%MD0", "DWORD", 0, 32), ("%MW2", "BOOL", 32, 8),
            ("%MB5", "USINT", 40, 8), ("%M3.7", "BOOL", 31, 1),
            ("%MX3.7", "BOOL", 31, 1), ("%MB0", "SINT", 0, 8),
            ("%MW0", "UINT", 0, 16), ("%MB1", "BYTE", 8, 8),
        ]
        xml = "".join(
            f'<variable name="v{i}" address="{addr}"><type><{scalar}/></type></variable>'
            for i, (addr, scalar, _, _) in enumerate(ranges)
        )
        expected = {f"pou:Sample/localVars:v{i}": set(range(pos, pos + width))
                    for i, (_, _, pos, width) in enumerate(ranges)}
        data = V1.replace(b"</interface>", f"<localVars>{xml}</localVars></interface>".encode())
        out = self.query(data)
        self.assertEqual(out["total"], len(expected))
        for row in out["items"]:
            key = row["key"]
            peers = {k for k, bits in expected.items() if k != key and bits & expected[key]}
            self.assertEqual(row["overlap_count"], len(peers))
            if peers:
                self.assertIn(row["example_overlap_key"], peers)
            else:
                self.assertNotIn("example_overlap_key", row)

    def test_no_explicit_addresses_and_partial_declaration_coverage(self):
        out = self.query(V1)
        self.assertEqual(out["address_status"], "INCOMPLETE")
        self.assertIsNone(out["total"])
        self.assertEqual(out["explicit_addresses"], 0)
        partial = V1.replace(b'name="Value"', b'name="Value" address="%QW0"')
        partial = partial.replace(b"</interface>", b"<unknown/></interface>")
        out = self.query(partial)
        self.assertEqual(out["indexed_total"], 1)
        self.assertEqual(out["unresolved_addresses"], 0)
        self.assertIsNone(out["total"])
        self.assertIn("partial_interface", out["project"]["warnings"])

    def test_unresolved_omits_arbitrary_text_and_does_not_claim_no_overlaps(self):
        variables = """
            <variable name="Auto" address="%I*"><type><INT/></type></variable>
            <variable name="Meta" address="private-marker"><type><BOOL/></type></variable>
            <variable name="Target" address="%IW2.5.7.1"><type><WORD/></type></variable>
            <variable name="Alias" address="%QW1"><type><derived name="WORD"/></type></variable>
            <variable name="Width" address="%MD0"><type><INT/></type></variable>
            <variable name="Bit" address="%QX0.15"><type><BOOL/></type></variable>
        """
        data = V1.replace(b"</interface>", f"<localVars>{variables}</localVars></interface>".encode())
        out = self.query(data)
        self.assertEqual(out["unresolved_addresses"], 6)
        self.assertTrue(all("unresolved" in r and "overlap_count" not in r for r in out["items"]))
        self.assertNotIn("private-marker", json.dumps(out))
        self.assertEqual(self.query(data, "word")["unresolved_addresses"], 5)
        out = self.query(data, overlaps_only=True)
        self.assertEqual(out["items"], [])
        self.assertIsNone(out["total"])
        self.assertEqual(out["unresolved_addresses"], 6)


class Files(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.fixture = self.root / "t.xml"
        self.fixture.write_bytes(V1)

    def test_snapshot_immutable(self):
        snap = plc.load(self.root, ["one=t.xml"])
        self.fixture.write_bytes(V2)
        out = server.call(snap, "codesys_catalog", {})["projects"][0]
        self.assertEqual(out["sha256"], plc.sha(V1))
        self.assertEqual(self.fixture.read_bytes(), V2)

    def test_traversal(self):
        for path in (
            "../t.xml",
            "./t.xml",
            "/t.xml",
            "a//t.xml",
            "t.project",
            "z:\\a.xml",
            "a/../t.xml",
        ):
            with self.subTest(path=path), self.assertRaises(plc.Rejected):
                plc.load(self.root, ["one=" + path])

    def test_duplicate_alias(self):
        with self.assertRaisesRegex(plc.Rejected, "invalid_share"):
            plc.load(self.root, ["A=t.xml", "A=t.xml"])

    def test_special_files(self):
        (self.root / "link.xml").symlink_to(self.fixture)
        (self.root / "alias").symlink_to(self.root, target_is_directory=True)
        os.mkfifo(self.root / "pipe.xml")
        os.link(self.fixture, self.root / "second.xml")
        for path in ("link.xml", "alias/t.xml", "pipe.xml", "second.xml"):
            with self.subTest(path=path), self.assertRaises((plc.Rejected, OSError)):
                plc.load(self.root, ["one=" + path])

    def test_cli_no_paths_on_error(self):
        command = [
            sys.executable,
            "-IB",
            str(ROOT / "codesys_mcp.py"),
            "--root",
            str(self.root),
            "--share",
            "one=unshared.xml",
            "--call",
            "codesys_catalog",
        ]
        task = subprocess.run(command, timeout=5, capture_output=True, check=False)
        self.assertEqual(task.returncode, 2)
        self.assertEqual(task.stdout, b"")
        self.assertNotIn(b"unshared", task.stderr)


class Stdio(unittest.TestCase):
    def invoke(self, lines):
        source = io.BytesIO(
            b"\n".join(
                line if isinstance(line, bytes) else json.dumps({"jsonrpc": "2.0", **line}).encode()
                for line in lines
            )
            + b"\n"
        )
        sink = io.BytesIO()
        server.serve(plc.load(EXAMPLES, ["a=v1.xml"]), source, sink)
        return [json.loads(line) for line in sink.getvalue().splitlines()]

    def test_lifecycle(self):
        replies = self.invoke(
            [
                {"id": 0, "method": "tools/list"},
                {
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-06-18",
                        "capabilities": {},
                        "clientInfo": {"name": "local", "version": "1"},
                    },
                },
                {"method": "notifications/initialized"},
                {"id": 2, "method": "tools/list"},
                {
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "codesys_outline", "arguments": {"project": "a"}},
                },
                {
                    "id": 4,
                    "method": "tools/call",
                    "params": {"name": "codesys_outline", "arguments": {"project": "b"}},
                },
                {"id": 5, "method": "tools/call", "params": {"name": "other"}},
            ]
        )
        self.assertEqual([r["id"] for r in replies], list(range(6)))
        self.assertIn("error", replies[0])
        self.assertEqual(replies[1]["result"]["protocolVersion"], "2025-06-18")
        self.assertTrue(
            all(tool["annotations"]["readOnlyHint"] for tool in replies[2]["result"]["tools"])
        )
        self.assertFalse(replies[3]["result"]["isError"])
        self.assertTrue(replies[4]["result"]["isError"])
        self.assertEqual(replies[5]["error"]["code"], -32602)

    def test_frame_limits_recovery(self):
        replies = self.invoke(
            [
                b"!" * (server.MAX_REQUEST + 1),
                b"{bad",
                b'{"a":1,"a":2}',
                b'{"id":NaN}',
                b"\xff",
                b"[]",
                {"id": 9, "method": "ping"},
            ]
        )
        self.assertTrue(all("error" in reply for reply in replies[:-1]))
        self.assertEqual(replies[-1]["result"], {})


if __name__ == "__main__":
    unittest.main()
