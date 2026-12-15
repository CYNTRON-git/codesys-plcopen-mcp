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
        self.assertEqual([x["name"] for x in tools], ["codesys_catalog", "codesys_outline", "codesys_diff"])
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
