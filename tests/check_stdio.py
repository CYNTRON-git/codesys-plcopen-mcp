"""Exercise the documented child-process entry point without an SDK or network."""

import hashlib
import json
import queue
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples"
SCOPED_GVL = ROOT / "tests" / "fixtures" / "scoped-gvl.xml"
COMMAND = [sys.executable, "-IB", str(ROOT / "codesys_mcp.py")]


def frame(method, rid=None, params=None):
    value = {"jsonrpc": "2.0", "method": method}
    if rid is not None:
        value["id"] = rid
    if params is not None:
        value["params"] = params
    return json.dumps(value, separators=(",", ":")).encode("utf-8") + b"\n"


def init(version="2025-11-25"):
    return frame(
        "initialize",
        1,
        {"protocolVersion": version, "capabilities": {}, "clientInfo": {"name": "fixture", "version": "1"}},
    )


READY = frame("notifications/initialized")


def call(rid, name, args=None):
    return frame("tools/call", rid, {"name": name, "arguments": {} if args is None else args})


def serve_cmd(root=DEMO, shares=("A=v1.xml", "B=v2.xml")):
    args = [*COMMAND, "--root", str(root)]
    for shared in shares:
        args += ["--share", shared]
    return [*args, "--serve"]


class StdioProcess(unittest.TestCase):
    def invoke(self, frames, root=DEMO, shares=("A=v1.xml", "B=v2.xml")):
        result = subprocess.run(
            serve_cmd(root, shares),
            input=b"".join(frames),
            capture_output=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, b"")
        self.assertTrue(result.stdout.endswith(b"\n"))
        replies = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertTrue(all(reply["jsonrpc"] == "2.0" for reply in replies))
        return replies

    def tool_payload(self, reply):
        result = reply["result"]
        self.assertFalse(result["isError"])
        self.assertEqual(len(result["content"]), 1)
        self.assertEqual(result["content"][0]["type"], "text")
        out = json.loads(result["content"][0]["text"])
        self.assertEqual(out["scope"], "SOURCE")
        self.assertEqual(out["native_build"], "NOT_RUN")
        return out

    def test_catalog_outline_diff_at_real_entry_point(self):
        replies = self.invoke(
            [
                frame("tools/list", 0), init(), READY, frame("tools/list", 2),
                call(3, "codesys_catalog"),
                call(4, "codesys_outline", {"project": "A", "section": "field", "limit": 1}),
                call(5, "codesys_outline", {"project": "A", "section": "field", "limit": 1, "offset": 1}),
                call(6, "codesys_diff", {"before": "A", "after": "B"}),
            ]
        )
        self.assertEqual([reply["id"] for reply in replies], list(range(7)))
        self.assertEqual(replies[0]["error"]["code"], -32002)
        self.assertEqual(replies[1]["result"]["protocolVersion"], "2025-11-25")
        tools = replies[2]["result"]["tools"]
        self.assertEqual(
            [x["name"] for x in tools],
            ["codesys_catalog", "codesys_outline", "codesys_diff", "codesys_review", "codesys_address_map"],
        )
        for tool in tools:
            self.assertTrue(tool["annotations"]["readOnlyHint"])
            self.assertFalse(tool["annotations"]["destructiveHint"])
            self.assertFalse(tool["annotations"]["openWorldHint"])
            self.assertFalse(tool["inputSchema"]["additionalProperties"])
        catalog = self.tool_payload(replies[3])
        self.assertEqual([s["id"] for s in catalog["projects"]], ["A", "B"])
        self.assertEqual(catalog["projects"][0]["sha256"], hashlib.sha256((DEMO / "v1.xml").read_bytes()).hexdigest())
        first = self.tool_payload(replies[4])
        second = self.tool_payload(replies[5])
        self.assertEqual(first["next_offset"], 1)
        self.assertIsNone(second["next_offset"])
        self.assertNotEqual(first["items"], second["items"])
        diff = self.tool_payload(replies[6])
        self.assertEqual(diff["indexed_total"], 4)
        self.assertEqual(diff["comparison_status"], "SUPPORTED_ONLY")
        self.assertFalse(diff["bytes_equal"])
        sample = next(row for row in diff["items"] if row["after"]["key"] == "type:Meter/struct:Samples")
        self.assertEqual(sample["before"]["type"], "ARRAY[0..3] OF INT")
        self.assertEqual(sample["after"]["type"], "ARRAY[0..7] OF DINT")
        output = json.dumps(replies)
        for disallowed in ("Value :=", "v1.xml", "v2.xml", str(ROOT)):
            self.assertNotIn(disallowed, output)

    def test_review_is_bounded_and_only_accepts_two_shared_aliases(self):
        root = ROOT / "tests" / "fixtures"
        shares = ("A=vendor-app-v1.xml", "B=vendor-app-v2.xml", "X=vendor-app-unrecognized.xml")
        params = {"before": "A", "after": "B"}
        replies = self.invoke(
            [
                init(), READY, frame("tools/list", 2),
                call(3, "codesys_review", params),
                call(4, "codesys_review", params),
                call(5, "codesys_review", {"before": "X", "after": "B"}),
                call(6, "codesys_review", {"before": "X", "after": "X"}),
                call(7, "codesys_review", {"before": "A", "after": "missing"}),
                call(8, "codesys_review", {**params, "section": "pou"}),
                call(9, "codesys_review", {**params, "offset": 0}),
                call(10, "codesys_review", {**params, "path": str(root)}),
                call(11, "codesys_review", {"before": "A"}),
            ],
            root,
            shares,
        )
        review_tool = next(t for t in replies[1]["result"]["tools"] if t["name"] == "codesys_review")
        self.assertEqual(set(review_tool["inputSchema"]["properties"]), {"before", "after"})
        out = self.tool_payload(replies[2])
        self.assertEqual(out, self.tool_payload(replies[3]))
        self.assertEqual(out["indexed_total"], 2)
        self.assertEqual(out["indexed_modified_pou_counts"]["body_and_interface"], 1)
        self.assertEqual(out["comparison_status"], "SUPPORTED_ONLY")
        self.assertEqual(set(out["indexed_counts"]), {"pou", "variable", "type", "field", "member", "global"})
        limited = self.tool_payload(replies[4])
        self.assertEqual(limited["comparison_status"], "INCOMPLETE")
        self.assertIsNone(limited["total"])
        self.assertEqual(limited["indexed_total"], 6)
        self.assertEqual(limited["indexed_counts"]["pou"]["added"], 1)
        self.assertIn("may reflect omissions", limited["review_note"])
        self.assertIn("nonstandard_declarations_omitted", limited["before"]["warnings"])
        empty_limited = self.tool_payload(replies[5])
        self.assertTrue(empty_limited["bytes_equal"])
        self.assertEqual(empty_limited["indexed_total"], 0)
        self.assertIsNone(empty_limited["total"])
        for response, code in zip(replies[6:], ("unknown_project",) + ("invalid_arguments",) * 4, strict=True):
            self.assertTrue(response["result"]["isError"])
            self.assertEqual(response["result"]["content"][0]["text"], code)
        output = json.dumps(replies)
        for disallowed in ("Count :=", "vendor-app-v1.xml", str(root)):
            self.assertNotIn(disallowed, output)

    def test_address_map_cli_and_stdio(self):
        tool = "codesys_address_map"
        args = {"project": "IO", "addressing": "byte", "overlaps_only": True, "limit": 2}
        replies = self.invoke([
            init(), READY, frame("ping", 2), frame("tools/list", 3),
            call(4, tool, args),
            call(5, tool, {**args, "offset": 2}),
            call(6, tool, {**args, "addressing": "word"}),
            call(7, tool, {"project": "IO"}),
            call(8, tool, {**args, "addressing": "auto"}),
            call(9, tool, {**args, "overlaps_only": 1}),
            call(10, tool, {**args, "project": "unknown"}),
            call(11, tool, {**args, "section": "pou"}),
            call(12, tool, {**args, "path": "addresses.xml"}),
        ], shares=("IO=addresses.xml",))
        self.assertEqual(replies[1]["result"], {})
        schema = next(t["inputSchema"] for t in replies[2]["result"]["tools"] if t["name"] == tool)
        self.assertEqual(schema["required"], ["project", "addressing"])
        first, last, word = map(self.tool_payload, replies[3:6])
        self.assertEqual(first["project"]["sha256"], last["project"]["sha256"])
        self.assertEqual(first["explicit_addresses"], 6)
        self.assertEqual(first["overlapping_addresses"], 4)
        self.assertEqual(first["next_offset"], 2)
        self.assertIsNone(last["next_offset"])
        self.assertEqual([v["address"] for v in first["items"]], ["%MD0", "%MB3"])
        self.assertEqual([v["address"] for v in last["items"]], ["%QW1", "%QX2.3"])
        self.assertEqual(word["total"], 2)
        self.assertEqual(word["items"], first["items"])
        self.assertTrue(all(r["result"]["isError"] for r in replies[6:]))
        cli = subprocess.run([*COMMAND, "--root", str(DEMO), "--share", "IO=addresses.xml",
                              "--call", tool, "--arguments", json.dumps(args)],
                             timeout=10, capture_output=True, check=True)
        self.assertEqual(json.loads(cli.stdout), first)
        self.assertEqual(cli.stderr, b"")

    def test_version_negotiation(self):
        for version in ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05", "2099-01-01"):
            with self.subTest(version=version):
                replies = self.invoke([init(version), READY, frame("ping", 2)])
                expected = version if version != "2099-01-01" else "2025-11-25"
                self.assertEqual(replies[0]["result"]["protocolVersion"], expected)
                self.assertEqual(replies[1]["result"], {})

    def test_errors_do_not_open_unapproved_files(self):
        replies = self.invoke(
            [init(), READY, call(2, "codesys_outline", {"project": "unshared"}),
             call(3, "codesys_outline", {"project": "A", "path": "v2.xml"}),
             call(4, "codesys_diff", {"before": "A", "after": "A", "offset": True}),
             call(5, "not_a_tool"), frame("ping", 6)]
        )
        for reply, code in zip(replies[1:4], ("unknown_project", "invalid_arguments", "invalid_page"), strict=True):
            self.assertTrue(reply["result"]["isError"])
            self.assertEqual(reply["result"]["content"][0]["text"], code)
        self.assertEqual(replies[4]["error"]["code"], -32602)
        self.assertEqual(replies[5]["result"], {})

    def test_line_budget_and_recovery(self):
        replies = self.invoke(
            [init(), READY, b" " * 16385 + b"\n", b'{"a":1,"a":2}\n',
             b"\xff\n", frame("ping", 2)]
        )
        self.assertEqual([r["error"]["code"] for r in replies[1:4]], [-32600, -32700, -32700])
        self.assertEqual(replies[4]["result"], {})

    def test_startup_is_all_or_nothing(self):
        result = subprocess.run(
            serve_cmd(shares=("A=v1.xml", "B=absent-private.xml")),
            input=init() + READY + call(2, "codesys_catalog"),
            capture_output=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b"")
        self.assertEqual(result.stderr, b"file_or_stream_unavailable\n")

    def test_named_globals_keep_their_owner_and_compare_locally(self):
        # The same list and member names appear in six distinct scopes.
        scope_to_type = {
            "global:Flags": ("project", "UINT"),
            "global:/application:OfflineApp/gvl:Flags": ("application:OfflineApp", "REAL"),
            "global:/configuration:Main/gvl:Flags": ("configuration:Main", "LREAL"),
            "global:/configuration:Main/resource:A/gvl:Flags": ("configuration:Main/resource:A", "BOOL"),
            "global:/configuration:Main/resource:B/gvl:Flags": ("configuration:Main/resource:B", "INT"),
            "global:/configuration:Reserve/resource:A/gvl:Flags": ("configuration:Reserve/resource:A", "BYTE"),
        }
        baseline = SCOPED_GVL.read_bytes()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "before.xml").write_bytes(baseline)
            (root / "after.xml").write_bytes(baseline.replace(b"<INT/>", b"<DINT/>"))
            (root / "vendor.xml").write_bytes(baseline.replace(b"<BYTE/>", b"<WORD/>"))
            (root / "moved.xml").write_bytes(baseline.replace(b'<resource name="B">', b'<resource name="C">'))
            shares = ("A=before.xml", "B=after.xml", "V=vendor.xml", "C=moved.xml")
            replies = self.invoke(
                [
                    init(), READY, call(2, "codesys_catalog"),
                    call(3, "codesys_outline", {"project": "A", "section": "global"}),
                    call(4, "codesys_outline", {"project": "A", "section": "variable"}),
                    call(5, "codesys_diff", {"before": "A", "after": "B"}),
                    call(6, "codesys_diff", {"before": "A", "after": "V"}),
                    call(7, "codesys_diff", {"before": "A", "after": "C"}),
                ],
                root,
                shares,
            )
        catalog = self.tool_payload(replies[1])
        self.assertEqual(catalog["profile"], "tc6-outline-v2")
        self.assertEqual(catalog["projects"][0]["declaration_coverage"], "SUPPORTED_ONLY")
        self.assertIn("vendor_declaration_envelope", catalog["projects"][0]["warnings"])
        self.assertIn("vendor_application_envelope", catalog["projects"][0]["warnings"])
        groups = self.tool_payload(replies[2])
        variables = self.tool_payload(replies[3])
        self.assertEqual(groups["total"], 6)
        self.assertEqual(variables["total"], 6)
        self.assertEqual({row["key"]: row["owner"] for row in groups["items"]},
                         {key: pair[0] for key, pair in scope_to_type.items()})
        self.assertEqual({row["key"]: row["type"] for row in variables["items"]},
                         {key + "/globalVars:Signal": pair[1] for key, pair in scope_to_type.items()})
        for reply, key, old, new in (
            (replies[4], "global:/configuration:Main/resource:B/gvl:Flags", "INT", "DINT"),
            (replies[5], "global:/configuration:Reserve/resource:A/gvl:Flags", "BYTE", "WORD"),
        ):
            delta = self.tool_payload(reply)
            self.assertEqual(delta["comparison_status"], "SUPPORTED_ONLY")
            self.assertEqual(delta["total"], 2)
            by_key = {row["after"]["key"]: row for row in delta["items"]}
            var = key + "/globalVars:Signal"
            self.assertEqual(set(by_key), {key, var})
            self.assertEqual({row["change"] for row in by_key.values()}, {"changed"})
            self.assertEqual(by_key[var]["before"]["type"], old)
            self.assertEqual(by_key[var]["after"]["type"], new)

        moved = self.tool_payload(replies[6])
        old = "global:/configuration:Main/resource:B/gvl:Flags"
        new = "global:/configuration:Main/resource:C/gvl:Flags"
        self.assertEqual(moved["total"], 4)
        self.assertEqual(
            {(row["change"], (row["after"] or row["before"])["key"]) for row in moved["items"]},
            {("removed", old), ("removed", old + "/globalVars:Signal"),
             ("added", new), ("added", new + "/globalVars:Signal")},
        )

    def test_true_duplicates_in_one_gvl_scope_still_reject_startup(self):
        baseline = SCOPED_GVL.read_bytes()
        anchor = b"        </resource>"
        group = b'<globalVars name="fLaGs"><variable name="Other"><type><LWORD/></type></variable></globalVars>'
        vendor_duplicate = (
            b'<addData><data name="http://www.3s-software.com/plcopenxml/globalvars" '
            b'handleUnknown="implementation">' + group + b'</data></addData>'
        )
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for duplication in (group, vendor_duplicate):
                with self.subTest(vendor=duplication is vendor_duplicate):
                    (root / "duplicate.xml").write_bytes(baseline.replace(anchor, duplication + anchor, 1))
                    result = subprocess.run(
                        serve_cmd(root, ("D=duplicate.xml",)),
                        input=init() + READY + call(2, "codesys_catalog"),
                        capture_output=True,
                        timeout=10,
                        check=False,
                    )
                    self.assertEqual(result.returncode, 2)
                    self.assertEqual(result.stdout, b"")
                    self.assertEqual(result.stderr, b"ambiguous_symbol\n")

    def test_snapshot_is_unchanged_until_process_restarts(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = root / "approved.xml"
            a, b = ((DEMO / name).read_bytes() for name in ("v1.xml", "v2.xml"))
            path.write_bytes(a)
            out = queue.Queue()

            def pump():
                for raw in proc.stdout:
                    out.put(raw)
                out.put(None)

            with subprocess.Popen(
                serve_cmd(root, ("A=approved.xml",)),
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            ) as proc:
                reader = threading.Thread(target=pump, daemon=True)
                reader.start()

                def request(data):
                    proc.stdin.write(data)
                    proc.stdin.flush()
                    reply = out.get(timeout=5)
                    self.assertIsNotNone(reply)
                    return json.loads(reply)

                try:
                    self.assertIn("result", request(init()))
                    original = self.tool_payload(request(READY + call(2, "codesys_catalog")))
                    replacement = root / "new.xml"
                    replacement.write_bytes(b)
                    replacement.replace(path)
                    previous = self.tool_payload(request(call(3, "codesys_catalog")))
                    self.assertEqual(original, previous)
                    proc.stdin.close()
                    self.assertEqual(proc.wait(timeout=5), 0)
                    self.assertEqual(proc.stderr.read(), b"")
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait(timeout=5)
                    reader.join(timeout=5)

            new = self.invoke([init(), READY, call(2, "codesys_catalog")], root, ("A=approved.xml",))
            self.assertEqual(self.tool_payload(new[1])["projects"][0]["sha256"], hashlib.sha256(b).hexdigest())
            self.assertEqual(list(root.iterdir()), [path])


if __name__ == "__main__":
    unittest.main()
