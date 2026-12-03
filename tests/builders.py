"""Builders for small, spec-shaped document packages used by the tests."""

from __future__ import annotations

import zipfile
from pathlib import Path

STORED, DEFLATED = zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED
WHEN = (2020, 5, 17, 10, 30, 0)
OPAQUE = bytes(range(256)) * 4  # stands in for ciphertext, fonts and binary records


def write_zip(path: Path, entries: list[tuple[str, bytes, int]], comment: bytes = b"") -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        for name, data, compress in entries:
            info = zipfile.ZipInfo(name, date_time=WHEN)
            info.compress_type = compress
            zf.writestr(info, data)
        zf.comment = comment
    return path


def add_entries(src: Path, dst: Path, extra: list[tuple[str, bytes, int]]) -> Path:
    """Copy a ZIP and append entries."""
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w") as zout:
        for info in zin.infolist():
            zout.writestr(info, zin.read(info))
        for name, data, compress in extra:
            info = zipfile.ZipInfo(name, date_time=WHEN)
            info.compress_type = compress
            zout.writestr(info, data)
    return dst


# --------------------------------------------------------------------------- OpenDocument

ODF_MIMETYPES = {
    ".odt": "application/vnd.oasis.opendocument.text",
    ".ott": "application/vnd.oasis.opendocument.text-template",
    ".ods": "application/vnd.oasis.opendocument.spreadsheet",
    ".ots": "application/vnd.oasis.opendocument.spreadsheet-template",
    ".odp": "application/vnd.oasis.opendocument.presentation",
    ".otp": "application/vnd.oasis.opendocument.presentation-template",
    ".odg": "application/vnd.oasis.opendocument.graphics",
    ".otg": "application/vnd.oasis.opendocument.graphics-template",
    ".odc": "application/vnd.oasis.opendocument.chart",
    ".otc": "application/vnd.oasis.opendocument.chart-template",
    ".odi": "application/vnd.oasis.opendocument.image",
    ".oti": "application/vnd.oasis.opendocument.image-template",
    ".odf": "application/vnd.oasis.opendocument.formula",
    ".otf": "application/vnd.oasis.opendocument.formula-template",
    ".odm": "application/vnd.oasis.opendocument.text-master",
    ".otm": "application/vnd.oasis.opendocument.text-master-template",
    ".oth": "application/vnd.oasis.opendocument.text-web",
    ".odb": "application/vnd.oasis.opendocument.base",
}

_ODF_NS = (
    b'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
    b'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" office:version="1.3"'
)
_ENCRYPTION_DATA = (
    b'<manifest:encryption-data manifest:checksum-type="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0#sha256-1k" '
    b'manifest:checksum="AAAA"><manifest:algorithm manifest:algorithm-name="http://www.w3.org/2001/04/xmlenc#aes256-cbc" '
    b'manifest:initialisation-vector="AAAA"/><manifest:start-key-generation '
    b'manifest:start-key-generation-name="http://www.w3.org/2000/09/xmldsig#sha256" manifest:key-size="32"/>'
    b'<manifest:key-derivation manifest:key-derivation-name="PBKDF2" manifest:key-size="32" '
    b'manifest:iteration-count="100000" manifest:salt="AAAA"/></manifest:encryption-data>'
)


def odf_package(
    path: Path,
    *,
    body: bytes = b"<office:text><text:p>Hello</text:p></office:text>",
    encrypted: tuple[str, ...] = (),
) -> Path:
    """A minimal ODF package; ``encrypted`` parts get ciphertext and manifest encryption data."""
    mimetype = ODF_MIMETYPES[path.suffix]
    parts = {
        "content.xml": b'<?xml version="1.0" encoding="UTF-8"?>\n<office:document-content '
        + _ODF_NS
        + b"><office:body>"
        + body
        + b"</office:body></office:document-content>",
        "styles.xml": b'<?xml version="1.0" encoding="UTF-8"?>\n<office:document-styles '
        + _ODF_NS
        + b"><office:styles/></office:document-styles>",
        "meta.xml": b'<?xml version="1.0" encoding="UTF-8"?>\n<office:document-meta '
        + _ODF_NS
        + b"><office:meta/></office:document-meta>",
    }
    entries = [f'<manifest:file-entry manifest:full-path="/" manifest:media-type="{mimetype}"/>'.encode()]
    for name in parts:
        enc = _ENCRYPTION_DATA if name in encrypted else b""
        entries.append(
            f'<manifest:file-entry manifest:full-path="{name}" manifest:media-type="text/xml">'.encode()
            + enc
            + b"</manifest:file-entry>"
        )
        if name in encrypted:
            parts[name] = OPAQUE
    manifest = (
        b'<?xml version="1.0" encoding="UTF-8"?>\n<manifest:manifest '
        b'xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.3">'
        + b"".join(entries)
        + b"</manifest:manifest>"
    )
    return write_zip(
        path,
        [("mimetype", mimetype.encode(), STORED)]
        + [(n, d, STORED if n in encrypted else DEFLATED) for n, d in parts.items()]
        + [("META-INF/manifest.xml", manifest, DEFLATED)],
    )


# --------------------------------------------------------------------------- EPUB

_CONTAINER = (
    b'<?xml version="1.0" encoding="UTF-8"?>\n<container version="1.0" '
    b'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
    b'<rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
    b"</rootfiles></container>"
)
EPUB3_CHAPTER = (
    b'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE html>\n<html xmlns="http://www.w3.org/1999/xhtml" '
    b'xmlns:epub="http://www.idpf.org/2007/ops"><head><title>One</title>'
    b'<link rel="stylesheet" href="style.css"/></head><body><section><h1>One</h1>'
    b"<p><em>a</em> <strong>b</strong></p><p><em>c</em><strong>d</strong></p></section></body></html>"
)
EPUB2_CHAPTER = (
    b'<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" '
    b'"http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">\n<html xmlns="http://www.w3.org/1999/xhtml">'
    b"<head><title>One</title></head><body><p>a&nbsp;b <i>c</i></p></body></html>"
)


def epub(path: Path, *, version: int = 3, encryption: bytes | None = None, font: str | None = None) -> Path:
    if version == 3:
        opf = (
            b'<?xml version="1.0" encoding="UTF-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="3.0" '
            b'unique-identifier="uid"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
            b'<dc:identifier id="uid">urn:uuid:00000000-0000-0000-0000-000000000001</dc:identifier>'
            b"<dc:title>Test</dc:title><dc:language>en</dc:language>"
            b'<meta property="dcterms:modified">2026-01-01T00:00:00Z</meta></metadata><manifest>'
            b'<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
            b'<item id="ch1" href="chapter1.xhtml" media-type="application/xhtml+xml"/>'
            b'<item id="css" href="style.css" media-type="text/css"/></manifest>'
            b'<spine><itemref idref="ch1"/></spine></package>'
        )
        nav = (
            b'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE html>\n<html xmlns="http://www.w3.org/1999/xhtml" '
            b'xmlns:epub="http://www.idpf.org/2007/ops"><head><title>Contents</title></head><body>'
            b'<nav epub:type="toc"><ol><li><a href="chapter1.xhtml">One</a></li></ol></nav></body></html>'
        )
        content = [("OEBPS/nav.xhtml", nav), ("OEBPS/chapter1.xhtml", EPUB3_CHAPTER)]
    else:
        opf = (
            b'<?xml version="1.0" encoding="UTF-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="2.0" '
            b'unique-identifier="uid"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
            b'<dc:identifier id="uid">urn:uuid:00000000-0000-0000-0000-000000000002</dc:identifier>'
            b"<dc:title>Test</dc:title><dc:language>en</dc:language></metadata><manifest>"
            b'<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>'
            b'<item id="ch1" href="chapter1.html" media-type="application/xhtml+xml"/></manifest>'
            b'<spine toc="ncx"><itemref idref="ch1"/></spine></package>'
        )
        ncx = (
            b'<?xml version="1.0" encoding="UTF-8"?>\n<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" '
            b'version="2005-1"><head><meta name="dtb:uid" content="urn:uuid:00000000-0000-0000-0000-000000000002"/>'
            b"</head><docTitle><text>Test</text></docTitle><navMap>"
            b'<navPoint id="n1" playOrder="1"><navLabel><text>One</text></navLabel>'
            b'<content src="chapter1.html"/></navPoint></navMap></ncx>'
        )
        content = [("OEBPS/toc.ncx", ncx), ("OEBPS/chapter1.html", EPUB2_CHAPTER)]

    entries = [
        ("mimetype", b"application/epub+zip", STORED),
        ("META-INF/container.xml", _CONTAINER, DEFLATED),
    ]
    if encryption is not None:
        entries.append(("META-INF/encryption.xml", encryption, DEFLATED))
    entries.append(("OEBPS/content.opf", opf, DEFLATED))
    entries += [(n, d, DEFLATED) for n, d in content]
    entries.append(("OEBPS/style.css", b"p { margin: 0 }\n", DEFLATED))
    if font:
        entries.append((font, OPAQUE, DEFLATED))
    return write_zip(path, entries)


def epub_encryption(*references: tuple[str, str]) -> bytes:
    """META-INF/encryption.xml for (algorithm, URI) pairs."""
    items = b"".join(
        b'<enc:EncryptedData><enc:EncryptionMethod Algorithm="%s"/><enc:CipherData>'
        b'<enc:CipherReference URI="%s"/></enc:CipherData></enc:EncryptedData>' % (alg.encode(), uri.encode())
        for alg, uri in references
    )
    return (
        b'<?xml version="1.0" encoding="UTF-8"?>\n<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container" '
        b'xmlns:enc="http://www.w3.org/2001/04/xmlenc#">' + items + b"</encryption>"
    )


# --------------------------------------------------------------------------- XPS / OpenXPS

XPS_NS = {"xps": "http://schemas.microsoft.com/xps/2005/06", "oxps": "http://schemas.openxps.org/oxps/v1.0"}


def xps(path: Path, flavor: str = "xps") -> Path:
    """A two-page XPS document; page 2 is stored as interleaved pieces."""
    ns = XPS_NS[flavor].encode()
    rel_type = b"http://schemas.microsoft.com/xps/2005/06/fixedrepresentation"
    if flavor == "oxps":
        rel_type = b"http://schemas.openxps.org/oxps/v1.0/fixedrepresentation"
    types = (
        b'<?xml version="1.0" encoding="utf-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        b'<Default Extension="fdseq" ContentType="application/vnd.ms-package.xps-fixeddocumentsequence+xml"/>'
        b'<Default Extension="fdoc" ContentType="application/vnd.ms-package.xps-fixeddocument+xml"/>'
        b'<Default Extension="fpage" ContentType="application/vnd.ms-package.xps-fixedpage+xml"/>'
        b'<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        b'<Default Extension="odttf" ContentType="application/vnd.ms-package.obfuscated-opentype"/>'
        b'<Default Extension="psmdcp" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
        b"</Types>"
    )
    rels = (
        b'<?xml version="1.0" encoding="utf-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        b'<Relationship Type="' + rel_type + b'" Target="/FixedDocSeq.fdseq" Id="R0"/>'
        b'<Relationship Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" '
        b'Target="/package/services/metadata/core-properties/1.psmdcp" Id="R1"/></Relationships>'
    )
    seq = (
        b'<?xml version="1.0" encoding="utf-8"?><FixedDocumentSequence xmlns="' + ns + b'">'
        b'<DocumentReference Source="/Documents/1/FixedDoc.fdoc"/></FixedDocumentSequence>'
    )
    doc = (
        b'<?xml version="1.0" encoding="utf-8"?><FixedDocument xmlns="' + ns + b'">'
        b'<PageContent Source="/Documents/1/Pages/1.fpage"/><PageContent Source="/Documents/1/Pages/2.fpage"/>'
        b"</FixedDocument>"
    )

    def page(text: bytes) -> bytes:
        return (
            b'<?xml version="1.0" encoding="utf-8"?><FixedPage xmlns="' + ns + b'" Width="816" Height="1056" '
            b'xml:lang="en-US"><Canvas><Path Data="M 0,0 L 10,10" Stroke="#FF000000"/>'
            b'<Glyphs FontUri="/Resources/font.odttf" OriginX="96" OriginY="96" FontRenderingEmSize="12" '
            b'Fill="#FF000000" UnicodeString="' + text + b'"/></Canvas></FixedPage>'
        )

    page2 = page(b"Second  page")
    page_rels = (
        b'<?xml version="1.0" encoding="utf-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        b'<Relationship Type="http://schemas.microsoft.com/xps/2005/06/required-resource" '
        b'Target="/Resources/font.odttf" Id="R0"/></Relationships>'
    )
    core = (
        b'<?xml version="1.0" encoding="utf-8"?><coreProperties '
        b'xmlns="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        b'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Test</dc:title></coreProperties>'
    )
    return write_zip(
        path,
        [
            ("[Content_Types].xml", types, DEFLATED),
            ("_rels/.rels", rels, DEFLATED),
            ("FixedDocSeq.fdseq", seq, DEFLATED),
            ("Documents/1/FixedDoc.fdoc", doc, DEFLATED),
            ("Documents/1/Pages/1.fpage", page(b"Hello  world"), DEFLATED),
            ("Documents/1/Pages/_rels/1.fpage.rels", page_rels, DEFLATED),
            ("Documents/1/Pages/2.fpage/[0].piece", page2[:120], DEFLATED),
            ("Documents/1/Pages/2.fpage/[1].last.piece", page2[120:], DEFLATED),
            ("Resources/font.odttf", OPAQUE, DEFLATED),
            ("package/services/metadata/core-properties/1.psmdcp", core, DEFLATED),
        ],
    )


# --------------------------------------------------------------------------- Excel binary


def xlsb(path: Path) -> Path:
    types = (
        b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n<Types '
        b'xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        b'<Default Extension="bin" ContentType="application/vnd.ms-excel.sheet.binary.macroEnabled.main"/>'
        b'<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        b'<Override PartName="/xl/worksheets/sheet1.bin" ContentType="application/vnd.ms-excel.worksheet"/></Types>'
    )
    rels = (
        b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n<Relationships '
        b'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" '
        b'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        b'Target="xl/workbook.bin"/></Relationships>'
    )
    return write_zip(
        path,
        [
            ("[Content_Types].xml", types, DEFLATED),
            ("_rels/.rels", rels, DEFLATED),
            ("xl/workbook.bin", OPAQUE, DEFLATED),
            ("xl/worksheets/sheet1.bin", OPAQUE[::-1], DEFLATED),
        ],
    )


# --------------------------------------------------------------------------- signatures

SIGNATURE = (
    b'<?xml version="1.0" encoding="UTF-8"?>\r\n<Signature xmlns="http://www.w3.org/2000/09/xmldsig#" Id="idPackageSignature">'
    b'<SignedInfo><CanonicalizationMethod Algorithm="http://www.w3.org/TR/2001/REC-xml-c14n-20010315"/>'
    b'<SignatureMethod Algorithm="http://www.w3.org/2001/04/xmldsig-more#rsa-sha256"/></SignedInfo>'
    b"<SignatureValue>AAAA</SignatureValue></Signature>"
)
# Same XML content as lxml would write, but in a different serialization.
QUIRKY_XML = b"<?xml version='1.0'?><data b='1'><empty></empty><v>&#65;</v></data>"
