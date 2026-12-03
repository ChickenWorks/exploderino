"""Format registry and detection for document containers."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from lxml import etree

from . import xmlfmt

ZIP_MAGIC = b"PK\x03\x04"
CONTENT_TYPES_PART = "[Content_Types].xml"
CONTENT_TYPES_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
SIGNATURE_CONTENT_TYPE = "application/vnd.openxmlformats-package.digital-signature-xmlsignature+xml"
OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


@dataclass(frozen=True)
class Family:
    name: str
    container: str  # "zip" or "ole"
    extensions: tuple[str, ...]


# Containers are detected from magic bytes, so these lists do not limit what can be
# exploded. They decide which embedded files --recursive treats as documents, and they
# are the documented set of supported formats (tests check the README lists them all).
# fmt: off
FAMILIES: tuple[Family, ...] = (
    Family("Word", "zip", (".docx", ".docm", ".dotx", ".dotm")),
    Family("Excel", "zip", (".xlsx", ".xlsm", ".xltx", ".xltm", ".xlam", ".xlsb")),
    Family(
        "PowerPoint",
        "zip",
        (".pptx", ".pptm", ".potx", ".potm", ".ppsx", ".ppsm", ".ppam", ".sldx", ".sldm", ".thmx"),
    ),
    Family("Visio", "zip", (".vsdx", ".vsdm", ".vstx", ".vstm", ".vssx", ".vssm")),
    Family(
        "OpenDocument",
        "zip",
        (
            ".odt", ".ott", ".ods", ".ots", ".odp", ".otp", ".odg", ".otg", ".odc", ".otc",
            ".odi", ".oti", ".odf", ".otf", ".odm", ".otm", ".oth", ".odb",
        ),
    ),
    Family("XPS", "zip", (".xps", ".oxps")),
    Family("EPUB", "zip", (".epub",)),
    Family(
        "Legacy Office (OLE)",
        "ole",
        (
            ".doc", ".dot", ".wbk", ".xls", ".xlt", ".xla", ".xlw", ".ppt", ".pot", ".pps",
            ".ppa", ".vsd", ".vss", ".vst", ".pub", ".mpp", ".mpt", ".msg",
        ),
    ),
)
# fmt: on

ZIP_DOCUMENT_EXTENSIONS = frozenset(e for f in FAMILIES if f.container == "zip" for e in f.extensions)
OLE_DOCUMENT_EXTENSIONS = frozenset(e for f in FAMILIES if f.container == "ole" for e in f.extensions)

# Parts that are XML and get pretty-printed on explode (when that is reversible).
# fmt: off
XML_EXTENSIONS = (
    ".xml", ".rels", ".vml",  # OOXML / ODF
    ".xhtml", ".html", ".htm", ".opf", ".ncx",  # EPUB
    ".fdseq", ".fdoc", ".fpage", ".dict", ".struct", ".frag",  # XPS
    ".psmdcp", ".psdsxs",  # OPC core properties and signatures
)
# fmt: on


def sniff(path: Path) -> str | None:
    """Return "zip", "ole" or None based on the file's magic bytes."""
    with open(path, "rb") as fh:
        head = fh.read(8)
    if head.startswith(ZIP_MAGIC):
        return "zip"
    if head == OLE_MAGIC:
        return "ole"
    return None


def is_nested_document(name: str, data: bytes) -> bool:
    """True if a zip entry is itself a ZIP-based document (e.g. an embedded workbook)."""
    return Path(name).suffix.lower() in ZIP_DOCUMENT_EXTENSIONS and data.startswith(ZIP_MAGIC)


def is_xml_name(name: str) -> bool:
    # endswith rather than Path.suffix: the package root "_rels/.rels" has no suffix.
    return name.lower().endswith(XML_EXTENSIONS)


def is_xml_content_type(content_type: str | None) -> bool:
    """XML by declared media type (images such as image/svg+xml are left alone)."""
    if not content_type or content_type.startswith("image/"):
        return False
    base = content_type.split(";")[0].strip().lower()
    return base.endswith("+xml") or base in ("application/xml", "text/xml")


def opc_content_types(types_xml: bytes, names: Iterable[str]) -> dict[str, str]:
    """Content type of each part, from an OPC ``[Content_Types].xml`` (Override, else Default).

    OPC part names are case-insensitive. Returns {} if the part cannot be parsed.
    """
    try:
        root = xmlfmt.parse(types_xml)[0].getroot()
    except etree.XMLSyntaxError:
        return {}
    overrides = {
        (el.get("PartName") or "").lstrip("/").lower(): el.get("ContentType") or ""
        for el in root.iter(f"{{{CONTENT_TYPES_NS}}}Override")
    }
    defaults = {
        (el.get("Extension") or "").lower(): el.get("ContentType") or ""
        for el in root.iter(f"{{{CONTENT_TYPES_NS}}}Default")
    }
    types = {}
    for name in names:
        key = name.lower()
        ext = PurePosixPath(key).suffix.lstrip(".")
        content_type = overrides.get(key) or defaults.get(ext)
        if content_type:
            types[name] = content_type
    return types
