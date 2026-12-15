from pathlib import Path
import json
import subprocess
import sys

home = Path(__file__).resolve().parent.parent
fixture = home / "tests" / "fixtures"
cmd = [
    sys.executable, "-IB", str(home / "codesys_mcp.py"), "--root", str(fixture),
    "--share", "a=vendor-app-v1.xml", "--share", "b=vendor-app-v2.xml",
    "--share", "unsupported=vendor-app-unrecognized.xml",
]

def run(tool, **kw):
    z = subprocess.run(
        cmd + ["--call", tool, "--arguments", json.dumps(kw)],
        check=True, capture_output=True,
    )
    return json.loads(z.stdout)

cat = {x["id"]: x for x in run("codesys_catalog")["projects"]}
assert cat["a"]["counts"]["pou"] == cat["a"]["counts"]["global"] == cat["a"]["counts"]["type"] == 1
assert cat["a"]["counts"]["variable"] == 3
assert cat["a"]["declaration_coverage"] == "SUPPORTED_ONLY"
assert cat["unsupported"]["declaration_coverage"] == "INCOMPLETE"
assert sum(cat["unsupported"]["counts"].values()) == 0
rows = run("codesys_outline", project="a", section="variable")["items"]
assert any(r["qualifiers"] == {"constant": "true"} for r in rows)
assert any(r["qualifiers"] == {"retain": "true"} for r in rows)
delta = run("codesys_diff", before="a", after="b")
assert delta["comparison_status"] == "SUPPORTED_ONLY"
assert delta["total"] == delta["indexed_total"] == 2
assert sorted(r["kind"] for r in delta["items"]) == ["pou", "variable"]
partial = run("codesys_diff", before="unsupported", after="unsupported")
assert partial["comparison_status"] == "INCOMPLETE"
assert partial["total"] is None and partial["indexed_total"] == 0
cross = run("codesys_diff", before="unsupported", after="b")
assert cross["comparison_status"] == "INCOMPLETE"
assert cross["total"] is None and cross["indexed_total"] == 6
conflict = subprocess.run(
    [sys.executable, "-IB", str(home / "codesys_mcp.py"), "--root", str(fixture),
     "--share", "conflict=vendor-app-conflict.xml", "--call", "codesys_catalog"],
    capture_output=True,
)
assert conflict.returncode == 2 and b"ambiguous_symbol" in conflict.stderr
print("vendor_application_fixture=PASS")
