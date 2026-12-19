"""Small, offline, read-only view over deliberately shared TC6 exports (POSIX)."""

import hashlib
import json
import os
import re
import stat
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from itertools import groupby
from types import MappingProxyType
from xml.etree import ElementTree as ET
from xml.parsers import expat

MAX_FILE = 8 * 1024 * 1024
MAX_TOTAL = 32 * 1024 * 1024
MAX_ROWS = 12000
MAX_PROJECTS = 8
MAX_NODES = 80000
MAX_DEPTH = 64
MAX_PAGE = 128 * 1024
ID = r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}"
NAMESPACES = {"http://www.plcopen.org/xml/tc6_0200", "http://www.plcopen.org/xml/tc6_0201"}
VAR_GROUPS = {
    "localVars",
    "inputVars",
    "outputVars",
    "inOutVars",
    "externalVars",
    "globalVars",
    "tempVars",
    "accessVars",
}
SECTIONS = ("pou", "variable", "type", "field", "member", "global")
PROFILE = "tc6-outline-v2"
CODESYS_3S_ENVELOPE = "http://www.3s-software.com/plcopenxml/"
INCOMPLETE_DECLARATIONS = frozenset({
    "anonymous_global_ordinal",
    "no_supported_declarations",
    "nonstandard_declarations_omitted",
    "opaque_type",
    "partial_interface",
    "unknown_body_language",
    "unsupported_cds_application_envelope",
    "unsupported_cds_mixed_global_envelope",
})


class Rejected(ValueError):
    """Stable error code, never a path, project value or raw exception."""


def check(ok, code="unsupported_xml"):
    if not ok:
        raise Rejected(code)


def canonical(obj):
    return json.dumps(
        obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_export(root_fd, path):
    parts = path.split("/")
    check(
        len(path) <= 512
        and len(parts) <= 12
        and path.lower().endswith(".xml")
        and all(
            p not in ("", ".", "..") and p.isprintable() and "\\" not in p and ":" not in p
            for p in parts
        ),
        "invalid_path",
    )
    flags = os.O_NOFOLLOW | os.O_RDONLY | os.O_NONBLOCK
    fd = os.dup(root_fd)
    try:
        for folder in parts[:-1]:
            child = os.open(folder, flags | os.O_DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        with os.fdopen(os.open(parts[-1], flags, dir_fd=fd), "rb") as stream:
            start = os.fstat(stream.fileno())
            check(stat.S_ISREG(start.st_mode) and start.st_nlink == 1, "not_plain_file")
            check(0 < start.st_size <= MAX_FILE, "file_size")
            data = stream.read(MAX_FILE + 1)
            end = os.fstat(stream.fileno())
            check(
                start.st_size == len(data) == end.st_size
                and start.st_mtime_ns == end.st_mtime_ns
                and start.st_ctime_ns == end.st_ctime_ns,
                "file_changed",
            )
            return data
    finally:
        os.close(fd)


def parse(data):
    check(expat.version_info >= (2, 6, 0), "update_python_expat")
    check(0 < len(data) <= MAX_FILE, "file_size")
    try:
        data.decode("utf-8-sig")
    except UnicodeError:
        raise Rejected("expected_utf8") from None
    check(b"\0" not in data, "expected_utf8")
    parser = expat.ParserCreate("UTF-8", namespace_separator="}")
    tree = ET.TreeBuilder()
    nodes = depth = expanded = 0

    def reject(*args):
        raise Rejected("external_or_active_xml")

    def declaration(version, encoding, standalone):
        check(
            version == "1.0" and (encoding or "utf-8").lower() in ("utf-8", "utf8"), "expected_utf8"
        )

    def tag(name):
        return "{" + name if "}" in name else name

    def start(name, attrs):
        nonlocal nodes, depth, expanded
        nodes += 1
        depth += 1
        expanded += len(name) + sum(map(len, attrs))
        check(
            depth <= MAX_DEPTH
            and nodes <= MAX_NODES
            and len(attrs) <= 64
            and len(name) <= 512
            and expanded <= 2 * MAX_FILE,
            "xml_limit",
        )
        if name.startswith("http://www.w3.org/2001/XInclude}"):
            reject()
        for attr in attrs:
            if attr.rsplit("}", 1)[-1].lower() in {
                "href",
                "src",
                "schemalocation",
                "nonamespaceschemalocation",
                "base",
            }:
                reject()
        tree.start(tag(name), {tag(k): v for k, v in attrs.items()})

    def end(name):
        nonlocal depth
        depth -= 1
        tree.end(tag(name))

    parser.StartDoctypeDeclHandler = reject
    parser.EntityDeclHandler = reject
    parser.ExternalEntityRefHandler = reject
    parser.ProcessingInstructionHandler = reject
    parser.XmlDeclHandler = declaration
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = tree.data
    try:
        parser.Parse(data, True)
        root = tree.close()
    except (expat.ExpatError, ET.ParseError, UnicodeError):
        raise Rejected("invalid_xml") from None
    check(root.tag in {"{" + n + "}project" for n in NAMESPACES}, "not_plcopen_project")
    return root


def label(text):
    check(
        text and len(text) <= 160 and text.isprintable() and text == text.strip(),
        "unsupported_label",
    )
    return text


def identifier(elem):
    name = label(elem.get("name"))
    check(not any(c in name for c in "/:"), "unsupported_identifier")
    return name


def fingerprint(node):
    """Hash ordered, expanded XML names and text. Never return XML, ST or literal values."""
    h = hashlib.sha256()

    def visit(elem):
        h.update(canonical([elem.tag, elem.attrib, elem.text, len(elem)]).encode())
        for child in elem:
            visit(child)
            h.update(canonical(child.tail).encode())

    visit(node)
    return h.hexdigest()


@dataclass(frozen=True)
class Snapshot:
    info: dict
    rows: dict
    pou_remainders: dict
    addresses: tuple


# Only simple direct addresses. The first position of a bit address counts
# bytes or words according to the target's IEC addressing mode.
DIRECT = re.compile(r"%([IQM])([XBWD]?)([0-9]{1,9})(?:\.([0-9]{1,2}))?", re.ASCII | re.I)
UNIT = {"B": 8, "W": 16, "D": 32}
SCALAR_BITS = {
    "BOOL": 8, "BYTE": 8, "SINT": 8, "USINT": 8,
    "WORD": 16, "INT": 16, "UINT": 16,
    "DWORD": 32, "DINT": 32, "UDINT": 32, "REAL": 32,
}


@dataclass(frozen=True)
class Address:
    key: str
    owner: str
    scalar: str
    parts: tuple | None

    def resolve(self, addressing):
        row = {"key": self.key, "owner": self.owner, "address": None}
        if not self.parts:
            return {**row, "unresolved": "unsupported_address"}
        area, size, position, bit = self.parts
        area, size, position = area.upper(), size.upper() or "X", int(position)
        if size == "X":
            unit = 8 if addressing == "byte" else 16
            if bit is None or int(bit) >= unit:
                return {**row, "unresolved": "unsupported_bit_position"}
            start, width = position * unit + int(bit), 1
            row["address"] = f"%{area}X{position}.{int(bit)}"
            compatible = self.scalar == "BOOL"
        else:
            if bit is not None:
                return {**row, "unresolved": "unsupported_address"}
            start, width = position * UNIT[size], SCALAR_BITS.get(self.scalar)
            row["address"] = f"%{area}{size}{position}"
            # Even at a word address, a BOOL without an explicit bit occupies one byte.
            compatible = width == UNIT[size] or self.scalar == "BOOL"
        if not compatible:
            return {**row, "unresolved": "unsupported_type_or_width"}
        return {**row, "area": area, "start_bit": start, "width_bits": width}


def address_map(snapshot, addressing):
    """Count direct intersections in O(n log n) without materializing pairs."""
    rows = []
    unresolved = []
    for entry in snapshot.addresses:
        row = entry.resolve(addressing)
        row["type"] = snapshot.rows[entry.key.casefold()]["type"]
        (unresolved if "unresolved" in row else rows).append(row)

    def space(r):
        return r["owner"].casefold(), r["area"]

    rows.sort(key=lambda r: (space(r), r["start_bit"], r["key"]))
    for _, group in groupby(rows, key=space):
        members = list(group)
        starts = [r["start_bit"] for r in members]
        ends = sorted(r["start_bit"] + r["width_bits"] for r in members)
        furthest, furthest_end = None, -1
        for i, r in enumerate(members):
            start = r["start_bit"]
            end = start + r["width_bits"]
            # Half-open intervals. Subtract ranges ending before this one
            # starts, plus the declaration itself.
            r["overlap_count"] = (
                bisect_left(starts, end) - bisect_right(ends, start) - 1
            )
            if r["overlap_count"]:
                # A direct witness even when its row is on another page.
                peer = furthest if furthest_end > start else members[i + 1]
                r["example_overlap_key"] = peer["key"]
            if end > furthest_end:
                furthest, furthest_end = r, end
    rows.extend(sorted(unresolved, key=lambda r: r["key"]))
    return rows


class Index:
    def __init__(self, root):
        self.ns = root.tag[: -len("project")]
        self.rows = {}
        self.pou_remainders = {}
        self.addresses = []
        self.warnings = set()
        self.seen = set()
        self.unnamed = {}

    def tag(self, elem):
        return elem.tag[len(self.ns) :] if elem.tag.startswith(self.ns) else ""

    def one(self, elem, tag, required=False):
        result = elem.findall(self.ns + tag)
        check(len(result) <= 1 and (result or not required), "ambiguous_or_missing_element")
        return result[0] if result else None

    def add(self, key, kind, **values):
        check(len(key) <= 640 and len(self.rows) < MAX_ROWS, "index_limit")
        lookup = key.casefold()
        check(lookup not in self.rows, "ambiguous_symbol")
        self.rows[lookup] = dict(key=key, kind=kind, **values)

    def decode_type(self, container, key, level=0):
        check(level < 12 and len(container) == 1, "unsupported_type")
        elem = container[0]
        kind = self.tag(elem)
        check(kind, "unsupported_type")
        if kind == "derived":
            return label(elem.get("name"))
        if kind == "struct":
            self.variables(elem, key, "field", level)
            return "STRUCT"
        if kind == "enum":
            items = self.one(elem, "values", True).findall(self.ns + "value")
            check(items, "empty_enum")
            for i, member in enumerate(items):
                self.add(
                    key + "/member:" + identifier(member),
                    "member",
                    ordinal=i,
                    explicit_value=label(member.get("value")) if "value" in member.attrib else None,
                )
            base = self.one(elem, "baseType")
            return "ENUM" if base is None else "ENUM " + self.decode_type(base, key, level + 1)
        if kind in {"array", "pointer", "subrangeSigned", "subrangeUnsigned"}:
            if kind == "pointer":
                prefix = "POINTER TO "
            else:
                dims = elem.findall(self.ns + ("dimension" if kind == "array" else "range"))
                check(0 < len(dims) <= 12, "invalid_dimensions")
                ranges = [label(d.get("lower")) + ".." + label(d.get("upper")) for d in dims]
                prefix = ("ARRAY" if kind == "array" else kind) + "[" + ",".join(ranges) + "] OF "
            base = self.decode_type(self.one(elem, "baseType", True), key, level + 1)
            check(len(prefix) + len(base) <= 768, "type_limit")
            return prefix + base
        if kind in {"string", "wstring"} and "length" in elem.attrib:
            return kind.upper() + "[" + label(elem.get("length")) + "]"
        if len(elem) or elem.attrib:
            self.warnings.add("opaque_type")
            return label(kind) + ":" + fingerprint(elem)
        return label(kind).upper()

    def variables(self, group, key, kind="variable", level=0, *, owner=None):
        for i, var in enumerate(group.findall(self.ns + "variable")):
            path = key + "/" + self.tag(group) + ":" + identifier(var)
            container = self.one(var, "type", True)
            desc = self.decode_type(container, path, level + 1)
            if owner is not None and "address" in var.attrib:
                match = DIRECT.fullmatch(var.attrib["address"])
                # A derived type named WORD must not be treated as a scalar.
                tag = self.tag(container[0])
                scalar = tag if tag == desc else ""
                self.addresses.append(Address(path, owner, scalar, match.groups() if match else None))
            attrs = {
                k: label(v)
                for k, v in group.attrib.items()
                if k in {"constant", "retain", "nonretain", "persistent", "nonpersistent"}
            }
            self.add(
                path,
                kind,
                ordinal=i,
                type=desc,
                qualifiers=attrs,
                declaration_sha256=fingerprint(var),
            )

    def pou_remainder(self, node):
        """Hash opaque POU attributes and direct content outside body/interface."""
        def significant(text):
            return text if text and text.strip() else None

        h = hashlib.sha256()
        h.update(canonical([node.tag, node.attrib, significant(node.text)]).encode())
        for child in node:
            tail = significant(child.tail)
            if self.tag(child) in {"body", "interface"}:
                if tail is not None:
                    h.update(canonical(["text", tail]).encode())
            else:
                h.update(canonical(["child", fingerprint(child), tail]).encode())
        return h.hexdigest()

    def pou(self, node, owner):
        key = "pou:" + identifier(node)
        interface = self.one(node, "interface")
        result = None
        if interface is not None:
            ret = self.one(interface, "returnType")
            if ret is not None:
                result = self.decode_type(ret, key + "/return")
            for group in interface:
                if self.tag(group) in VAR_GROUPS:
                    self.seen.add(group)
                    self.variables(group, key, owner=owner)
                elif self.tag(group) not in {"returnType", "documentation", "addData"}:
                    self.warnings.add("partial_interface")
        bodies = node.findall(self.ns + "body")
        check(len(bodies) <= 64, "unsupported_body")
        languages = []
        digests = []
        for body in bodies:
            active = [self.tag(c) for c in body if self.tag(c) not in {"documentation", "addData"}]
            check(len(active) <= 1, "unsupported_body")
            if not active or active[0] not in {"ST", "IL", "LD", "SFC", "FBD"}:
                self.warnings.add("unknown_body_language")
                languages.append("unknown")
            else:
                languages.append(active[0])
            digests.append(fingerprint(body))
        self.add(
            key,
            "pou",
            pou_type=label(node.get("pouType")),
            return_type=result,
            languages=languages,
            body_sha256=sha(canonical(digests).encode()) if bodies else None,
            interface_sha256=fingerprint(interface) if interface is not None else None,
            declaration_sha256=fingerprint(node),
        )
        self.pou_remainders[key.casefold()] = self.pou_remainder(node)

    def declaration(self, item, owner="project"):
        self.seen.add(item)
        if self.tag(item) == "pou":
            self.pou(item, owner)
        elif self.tag(item) == "dataType":
            key = "type:" + identifier(item)
            desc = self.decode_type(self.one(item, "baseType", True), key)
            self.add(key, "type", type=desc, declaration_sha256=fingerprint(item))
        elif self.tag(item) == "globalVars":
            if item.get("name"):
                name = identifier(item)
                # Retain the original key for project-level lists. Other
                # lists with the same name are distinct across owner paths.
                key = f"global:{name}" if owner == "project" else f"global:/{owner}/gvl:{name}"
            else:
                self.warnings.add("anonymous_global_ordinal")
                self.unnamed[owner] = self.unnamed.get(owner, 0) + 1
                key = f"global:/{owner}/#{self.unnamed[owner]}"
            self.add(key, "global", owner=owner, declaration_sha256=fingerprint(item))
            if not self.mixed_global_declarations(item, key, owner):
                self.variables(item, key, owner=owner)

    def mixed_global_declarations(self, item, key, owner):
        # CODESYS can wrap disjoint qualifier groups of the same GVL.
        # Read only one explicitly identified, immediate TC6 envelope.
        wrappers = [
            w for w in item.findall(self.ns + "addData/" + self.ns + "data")
            if w.get("name") == CODESYS_3S_ENVELOPE + "mixedattrsvarlist"
        ]
        if not wrappers:
            return
        if len(wrappers) != 1 or len(wrappers[0]) != 1 or self.tag(wrappers[0][0]) != "MixedAttrsVarList":
            self.warnings.add("unsupported_cds_mixed_global_envelope")
            return
        mixed = wrappers[0][0]
        if not len(mixed) or any(self.tag(group) != "globalVars" for group in mixed):
            self.warnings.add("unsupported_cds_mixed_global_envelope")
            return
        def mirror_shape(elem):
            # Ignore indentation between elements, never leaf text, nonblank
            # mixed content, attributes, namespace, type or initializer data.
            text = elem.text or ""
            if len(elem) and not text.strip():
                text = ""
            children = [
                [mirror_shape(child), child.tail if (child.tail or "").strip() else ""]
                for child in elem
            ]
            return [elem.tag, sorted(elem.attrib.items()), text, children]

        def declarations(groups):
            by_name = {}
            for group in groups:
                for var in group.findall(self.ns + "variable"):
                    name = identifier(var).casefold()
                    check(name not in by_name, "ambiguous_symbol")
                    by_name[name] = sha(canonical(mirror_shape(var)).encode())
            return by_name

        # The IDE writes a flat interoperability mirror next to qualified
        # chunks. Prefer the qualified representation only when the mirror
        # is absent or structurally identical apart from XML indentation.
        flat = declarations((item,))
        qualified = declarations(mixed)
        check(not flat or flat == qualified, "ambiguous_symbol")
        self.warnings.add("vendor_mixed_global_envelope")
        for group in mixed:
            self.seen.add(group)
            self.variables(group, key, owner=owner)
        return True

    def application_envelope(self, root):
        # The IDE's application-only PLCopen export uses exactly this URI
        # and a direct TC6 resource. Do not recurse into unknown vendor data
        # or merge multiple application namespaces into one index.
        wrappers = [
            w for w in root.findall(self.ns + "addData/" + self.ns + "data")
            if w.get("name") == CODESYS_3S_ENVELOPE + "application"
        ]
        if not wrappers:
            return
        if len(wrappers) != 1 or len(wrappers[0]) != 1 or self.tag(wrappers[0][0]) != "resource":
            self.warnings.add("unsupported_cds_application_envelope")
            return
        resource = wrappers[0][0]
        owner = "application:" + identifier(resource) if resource.get("name") else "application:/#1"
        self.warnings.add("vendor_application_envelope")
        for group in resource.findall(self.ns + "globalVars"):
            self.declaration(group, owner)
        self.extensions(resource, owner)

    def extensions(self, parent, owner="project"):
        # Only direct TC6 envelopes in known scopes. Never index declarations in documentation.
        prefix = CODESYS_3S_ENVELOPE
        for wrapper in parent.findall(self.ns + "addData/" + self.ns + "data"):
            name = wrapper.get("name", "")
            for item in wrapper:
                tag = self.tag(item)
                if tag in {"pou", "dataType", "globalVars"} and name == prefix + tag.lower():
                    self.declaration(item, owner)
                    self.warnings.add("vendor_declaration_envelope")

    def build(self, root, data):
        file_h = self.one(root, "fileHeader", True)
        content_h = self.one(root, "contentHeader", True)
        types = self.one(root, "types", True)
        for group, tag in (("dataTypes", "dataType"), ("pous", "pou")):
            container = self.one(types, group)
            if container is not None:
                for item in container.findall(self.ns + tag):
                    self.declaration(item)
        self.extensions(root)
        self.application_envelope(root)
        path = "/".join(self.ns + n for n in ("instances", "configurations", "configuration"))
        for config in root.findall(path):
            for scope in [config, *config.findall(self.ns + "resource")]:
                groups = scope.findall(self.ns + "globalVars")
                if not groups and scope.find(self.ns + "addData") is None:
                    continue
                owner = "configuration:" + identifier(config)
                if scope is not config:
                    owner += "/resource:" + identifier(scope)
                for group in groups:
                    self.declaration(group, owner)
                self.extensions(scope, owner)
        for item in root.iter():
            if self.tag(item) == "addData":
                self.warnings.add("vendor_extensions_not_interpreted")
            elif self.tag(item) in {"pou", "dataType", "globalVars"} and item not in self.seen:
                self.warnings.add("nonstandard_declarations_omitted")
        if not self.rows:
            self.warnings.add("no_supported_declarations")
        info = {
            "declaration_coverage": (
                "INCOMPLETE" if self.warnings & INCOMPLETE_DECLARATIONS else "SUPPORTED_ONLY"
            ),
            "sha256": sha(data),
            "bytes": len(data),
            "namespace": self.ns[1:-1],
            "project_name": label(content_h.get("name")),
            "warnings": sorted(self.warnings),
            "counts": {k: sum(row["kind"] == k for row in self.rows.values()) for k in SECTIONS},
        }
        for elem, keys in (
            (file_h, ("productName", "productVersion", "creationDateTime")),
            (content_h, ("modificationDateTime", "version")),
        ):
            for k in keys:
                if elem.get(k):
                    info[k] = label(elem.get(k))
        return Snapshot(
            MappingProxyType(info),
            MappingProxyType(self.rows),
            MappingProxyType(self.pou_remainders),
            tuple(self.addresses),
        )


def load(root, shares):
    check(os.name == "posix" and hasattr(os, "O_NOFOLLOW"), "unsupported_platform")
    check(0 < len(shares) <= MAX_PROJECTS, "share_count")
    snapshots = {}
    total = 0
    fd = os.open(os.path.normpath(root), os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        for share in shares:
            alias, sep, path = share.partition("=")
            check(sep and re.fullmatch(ID, alias) and alias not in snapshots, "invalid_share")
            data = read_export(fd, path)
            total += len(data)
            check(total <= MAX_TOTAL, "snapshot_budget")
            xml = parse(data)
            snapshots[alias] = Index(xml).build(xml, data)
            del xml
    finally:
        os.close(fd)
    return MappingProxyType(snapshots)
