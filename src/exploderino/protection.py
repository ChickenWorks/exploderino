"""Detect encrypted, obfuscated and digitally signed parts inside ZIP-based documents.

Password-protected ODF and DRM-protected EPUB files are ordinary ZIP archives whose
parts are encrypted by the document format itself; their manifests say which ones.
Such parts can be extracted and re-packed byte for byte but must never be parsed.
"""

from __future__ import annotations

import posixpath
from collections.abc import Callable, Collection, Container
from dataclasses import dataclass, field
from urllib.parse import unquote

from lxml import etree

from . import xmlfmt
from .formats import SIGNATURE_CONTENT_TYPE

ODF_MANIFEST = "META-INF/manifest.xml"
EPUB_ENCRYPTION = "META-INF/encryption.xml"
# ODF manifest namespaces: OASIS ODF, and OpenOffice.org 1.x (still read by LibreOffice).
MANIFEST_NAMESPACES = (
    "urn:oasis:names:tc:opendocument:xmlns:manifest:1.0",
    "http://openoffice.org/2001/manifest",
)
XMLENC_NS = "http://www.w3.org/2001/04/xmlenc#"

# EPUB font obfuscation (IDPF and Adobe): a reversible scrambling, not protection.
FONT_OBFUSCATION = frozenset({"http://www.idpf.org/2008/embedding", "http://ns.adobe.com/pdf/enc#RC"})

# Files that DRM schemes add: Adobe ADEPT / Kobo (rights.xml), Readium LCP, Apple FairPlay.
# Kobo encrypts content without listing it in encryption.xml.
DRM_MARKERS = ("META-INF/rights.xml", "rights.xml", "META-INF/license.lcpl", "META-INF/sinf.xml")

# Signature parts of OPC (OOXML, XPS), ODF and EPUB packages.
SIGNATURE_DIRS = ("_xmlsignatures/",)
SIGNATURE_SUFFIXES = (".psdsxs",)
SIGNATURE_FILES = frozenset(
    {
        "meta-inf/documentsignatures.xml",
        "meta-inf/macrosignatures.xml",
        "meta-inf/packagesignatures.xml",
        "meta-inf/signatures.xml",
    }
)


@dataclass
class Protection:
    encrypted: set[str] = field(default_factory=set)  # entries stored encrypted
    obfuscated: set[str] = field(default_factory=set)  # EPUB fonts with reversible obfuscation
    signatures: list[str] = field(default_factory=list)  # digital signature parts
    warnings: list[str] = field(default_factory=list)


def is_signature_part(name: str, content_type: str | None = None) -> bool:
    lower = name.lower()
    return (
        content_type == SIGNATURE_CONTENT_TYPE
        or lower in SIGNATURE_FILES
        or lower.endswith(SIGNATURE_SUFFIXES)
        or (lower.startswith(SIGNATURE_DIRS) and lower.endswith(".xml"))
    )


def scan(read: Callable[[str], bytes], names: Collection[str], types: dict[str, str]) -> Protection:
    """Inspect a package. ``read`` returns a member's bytes, ``types`` its OPC content types."""
    found = Protection(signatures=sorted(n for n in names if is_signature_part(n, types.get(n))))
    _scan_odf(read, names, found)
    _scan_epub(read, names, found)
    if found.signatures:
        found.warnings.append(
            "digitally signed: XML is only pretty-printed where that keeps the exact bytes, so an "
            "unedited round trip keeps the signature valid; editing a signed part invalidates it"
        )
    return found


def _scan_odf(read: Callable[[str], bytes], names: Container[str], found: Protection) -> None:
    root = _read_xml(read, ODF_MANIFEST, names, found)
    if root is None:
        return
    for ns in MANIFEST_NAMESPACES:
        for entry in root.iter(f"{{{ns}}}file-entry"):
            path = entry.get(f"{{{ns}}}full-path")
            if path is not None and path in names and entry.find(f"{{{ns}}}encryption-data") is not None:
                found.encrypted.add(path)
    if found.encrypted:
        found.warnings.append(
            f"password-protected document: {len(found.encrypted)} parts are encrypted and were "
            "extracted as opaque bytes; remove the password (e.g. in LibreOffice) to work with them"
        )


def _scan_epub(read: Callable[[str], bytes], names: Container[str], found: Protection) -> None:
    drm: set[str] = set()
    root = _read_xml(read, EPUB_ENCRYPTION, names, found)
    if root is not None:
        for data in root.iter(f"{{{XMLENC_NS}}}EncryptedData"):
            method = data.find(f"{{{XMLENC_NS}}}EncryptionMethod")
            ref = data.find(f"{{{XMLENC_NS}}}CipherData/{{{XMLENC_NS}}}CipherReference")
            uri = ref.get("URI") if ref is not None else None
            if not uri:
                continue
            # URL relative to the container root: percent-decode; "/" and ".." stay at the root.
            path = posixpath.normpath("/" + unquote(uri.split("#")[0])).lstrip("/")
            if path not in names:
                continue
            algorithm = method.get("Algorithm") if method is not None else None
            (found.obfuscated if algorithm in FONT_OBFUSCATION else drm).add(path)
    if drm:
        found.encrypted |= drm
        found.warnings.append(
            f"DRM-protected EPUB: {len(drm)} resources are encrypted and were extracted as opaque bytes"
        )
    else:
        markers = [m for m in DRM_MARKERS if m in names]
        if markers:
            found.warnings.append(
                f"possibly DRM-protected: {', '.join(markers)} is present, so content may be encrypted "
                "even though no encrypted parts are listed"
            )


def _read_xml(
    read: Callable[[str], bytes], name: str, names: Container[str], found: Protection
) -> etree._Element | None:
    if name not in names:
        return None
    try:
        return xmlfmt.parse(read(name))[0].getroot()
    except etree.XMLSyntaxError:
        found.warnings.append(f"could not read {name}, so encrypted parts cannot be detected")
        return None
