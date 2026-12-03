"""Reversible XML pretty-printing.

Indentation is only added to element-only content (no meaningful text between
children) outside of ``xml:space="preserve"`` and outside elements whose whitespace
is content (see ``WHITESPACE_SENSITIVE``). ``condense`` removes exactly that kind of
whitespace. ``pretty`` additionally checks that compacting its output gives back the
original: the same XML content (canonical form, which includes all whitespace text) or,
when ``exact`` is requested, the same bytes. Parts that fail the check are left as stored.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from lxml import etree

XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
UTF8_BOM = b"\xef\xbb\xbf"

_ODF_TEXT = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
_LOEXT = "urn:org:documentfoundation:names:experimental:office:xmlns:loext:1.0"
_VISIO = (
    "http://schemas.microsoft.com/office/visio/2012/main",
    "http://schemas.microsoft.com/office/visio/2011/1/core",
)

# Elements whose subtrees are never re-indented, because whitespace between their
# children is content (ODF paragraphs and scripts, XHTML body, MathML, Visio mixed-content
# elements, legacy VML text boxes) or is covered by a digital signature (XML-DSig).
WHITESPACE_SENSITIVE = frozenset(
    {
        f"{{{_ODF_TEXT}}}p",
        f"{{{_ODF_TEXT}}}h",
        f"{{{_LOEXT}}}p",
        f"{{{_LOEXT}}}h",
        "{urn:oasis:names:tc:opendocument:xmlns:office:1.0}script",
        "{http://www.w3.org/1999/xhtml}body",
        "{http://www.w3.org/1998/Math/MathML}math",
        "{urn:schemas-microsoft-com:vml}textbox",
        "{http://www.w3.org/2000/09/xmldsig#}Signature",
        *(f"{{{ns}}}{name}" for ns in _VISIO for name in ("Text", "Cell", "Trigger", "ForeignData")),
    }
)
_XML_WHITESPACE = " \t\r\n"

# Indentation stops growing below this depth, so a deeply nested part can't make the
# exploded file many times larger (a few hundred levels of nesting cost no more per line).
MAX_INDENT_DEPTH = 64

# libxml2 2.11 and later keep their protection against entity amplification and excessive
# depth when huge_tree is on; older versions (bundled with lxml 4) turn it off.
_HUGE_TREE = etree.LIBXML_VERSION >= (2, 11)


class XmlEncodingError(ValueError):
    """An edited part contains characters its original encoding cannot represent."""


@dataclass
class XmlInfo:
    """What the original serialization looked like, so implode can restore it."""

    declaration: str | None  # exact prolog text incl. trailing whitespace, or None
    encoding: str
    bom: bool
    trailer: str = ""  # whitespace after the last top-level node

    def to_json(self) -> dict[str, Any]:
        return {
            "declaration": self.declaration,
            "encoding": self.encoding,
            "bom": self.bom,
            "trailer": self.trailer,
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> XmlInfo:
        return cls(data["declaration"], data["encoding"], data["bom"], data["trailer"])


def _parser() -> etree.XMLParser:
    # No entity expansion or network access: exploded files are untrusted input.
    return etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        huge_tree=_HUGE_TREE,
        strip_cdata=False,
        remove_blank_text=False,
    )


def parse(data: bytes) -> tuple[etree._ElementTree, XmlInfo]:
    """Parse XML bytes. Raises ``etree.XMLSyntaxError`` if not well-formed.

    The returned ``XmlInfo`` is only meaningful for ASCII-compatible encodings; see
    ``ascii_compatible``. Other parts are never re-serialized.
    """
    tree = etree.ElementTree(etree.fromstring(data, _parser()))
    bom = data.startswith(UTF8_BOM)
    body = data[len(UTF8_BOM) :] if bom else data
    match = _DECLARATION.match(body)
    info = XmlInfo(
        declaration=match.group(0).decode("ascii") if match else None,
        encoding=tree.docinfo.encoding or "UTF-8",
        bom=bom,
        trailer=body[len(body.rstrip(_XML_WHITESPACE.encode())) :].decode("ascii"),
    )
    return tree, info


_DECLARATION = re.compile(rb"<\?xml\s[^>]*\?>\s*")
_WIDE_BOMS = (b"\xff\xfe", b"\xfe\xff", b"\x00\x00\xfe\xff")


def ascii_compatible(data: bytes) -> bool:
    """False for UTF-16/UTF-32 documents, whose prolog this module cannot reproduce."""
    return not data.startswith(_WIDE_BOMS) and b"\x00" not in data[:4]


def serialize(tree: etree._ElementTree, info: XmlInfo) -> bytes:
    out = etree.tostring(tree, xml_declaration=False, encoding=info.encoding)
    if info.declaration:
        out = info.declaration.encode("ascii") + out
    out += info.trailer.encode("ascii")
    return UTF8_BOM + out if info.bom else out


def _is_ws(text: str | None) -> bool:
    # XML whitespace only: U+00A0, U+3000 and friends are characters, not formatting.
    return text is None or not text.strip(_XML_WHITESPACE)


def _element_only(elem: etree._Element, preserve: bool) -> bool:
    if preserve or len(elem) == 0 or not _is_ws(elem.text):
        return False
    # An entity reference (e.g. &nbsp; in EPUB 2 XHTML) is text, so its parent is mixed content.
    return all(_is_ws(child.tail) and not isinstance(child, etree._Entity) for child in elem)


def _walk(root: etree._Element, visit: Callable[[etree._Element, bool, int], None]) -> None:
    """Call ``visit(elem, preserve, depth)`` for every element outside sensitive subtrees."""
    stack = [(root, False, 0)]  # iterative: documents can nest deeper than Python's recursion limit
    while stack:
        elem, preserve, depth = stack.pop()
        if elem.tag in WHITESPACE_SENSITIVE:
            continue
        space = elem.get(XML_SPACE)
        if space == "preserve":
            preserve = True
        elif space == "default":
            preserve = False
        visit(elem, preserve, depth)
        stack.extend((child, preserve, depth + 1) for child in elem if isinstance(child.tag, str))


def indent(tree: etree._ElementTree, unit: str = "  ") -> None:
    def visit(elem: etree._Element, preserve: bool, depth: int) -> None:
        if not _element_only(elem, preserve):
            return
        inner = "\n" + unit * min(depth + 1, MAX_INDENT_DEPTH)
        elem.text = inner
        for child in elem:
            child.tail = inner
        elem[-1].tail = "\n" + unit * min(depth, MAX_INDENT_DEPTH)

    _walk(tree.getroot(), visit)


def condense(tree: etree._ElementTree) -> None:
    def visit(elem: etree._Element, preserve: bool, depth: int) -> None:
        if not _element_only(elem, preserve):
            return
        elem.text = None
        for child in elem:
            child.tail = None

    _walk(tree.getroot(), visit)


def pretty(data: bytes, *, exact: bool = False) -> tuple[bytes, XmlInfo] | None:
    """Return indented UTF-8 XML plus the original serialization info.

    Returns None when the part cannot be pretty-printed reversibly, i.e. when what implode
    would write back differs in XML content from ``data`` (e.g. whitespace that is not just
    formatting, or a UTF-16 prolog) or, with ``exact``, differs at all (lxml normalizes
    attribute order, quotes, empty elements and character references).
    """
    if not ascii_compatible(data):
        return None
    tree, info = parse(data)
    original = _fingerprint(tree)
    indent(tree)
    standalone = tree.docinfo.standalone
    decl = '<?xml version="1.0" encoding="UTF-8"%s?>\n' % (
        "" if standalone is None else f' standalone="{"yes" if standalone else "no"}"'
    )
    formatted = serialize(tree, XmlInfo(decl, "UTF-8", False, "\n"))
    written = serialize(_condensed(formatted), info)  # exactly what implode will produce
    if written == data:
        return formatted, info
    if exact or original is None:
        return None
    try:
        same = _fingerprint(parse(written)[0]) == original
    except etree.XMLSyntaxError:
        same = False
    return (formatted, info) if same else None


def _condensed(data: bytes) -> etree._ElementTree:
    tree, _ = parse(data)
    condense(tree)
    return tree


def _c14n(tree: etree._ElementTree) -> bytes | None:
    try:
        return etree.tostring(tree, method="c14n")
    except (etree.C14NError, ValueError):  # e.g. unexpanded entity references
        return None


def _fingerprint(tree: etree._ElementTree) -> tuple[bytes, bytes] | None:
    """XML content as canonical form plus the DOCTYPE (C14N omits it, including any internal subset)."""
    c14n = _c14n(tree)
    if c14n is None:
        return None
    doctype = b""
    if tree.docinfo.doctype:
        out = etree.tostring(tree)
        end = out.find(b">")
        if b"[" in out[:end]:
            end = out.find(b"]>") + 1
        doctype = out[: end + 1]
    return c14n, doctype


def compact(data: bytes, info: XmlInfo) -> bytes:
    """Remove formatting whitespace and re-serialize in the original style.

    Raises ``XmlEncodingError`` if the part's original encoding cannot represent the edited
    content (libxml2 would write character references where they are not allowed).
    """
    tree = _condensed(data)
    out = serialize(tree, info)
    if info.encoding.upper().replace("-", "") != "UTF8":
        try:
            ok = _c14n(parse(out)[0]) == _c14n(tree)
        except etree.XMLSyntaxError:
            ok = False
        if not ok:
            raise XmlEncodingError(f"content cannot be represented in the part's encoding ({info.encoding})")
    return out


def compact_new(data: bytes) -> bytes:
    """Condense a part added after explode, keeping its own prolog; UTF-16/32 parts are left as is."""
    return compact(data, parse(data)[1]) if ascii_compatible(data) else data


def same_content(a: bytes, b: bytes) -> bool:
    """True if two XML documents have the same content (canonical form and DOCTYPE)."""
    try:
        fa = _fingerprint(parse(a)[0])
        return fa is not None and fa == _fingerprint(parse(b)[0])
    except etree.XMLSyntaxError:
        return False
