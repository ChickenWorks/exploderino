"""OpenDocument, EPUB, XPS, Excel binary, encryption and signature handling."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from exploderino import MANIFEST_NAME, ExploderinoError, explode, implode, verify
from exploderino.core import compare_zips
from exploderino.formats import FAMILIES

from builders import (
    DEFLATED,
    EPUB2_CHAPTER,
    EPUB3_CHAPTER,
    ODF_MIMETYPES,
    OPAQUE,
    QUIRKY_XML,
    SIGNATURE,
    STORED,
    add_entries,
    epub,
    epub_encryption,
    odf_package,
    write_zip,
    xlsb,
    xps,
)

AES = "http://www.w3.org/2001/04/xmlenc#aes128-cbc"
IDPF_FONT = "http://www.idpf.org/2008/embedding"


def manifest_entries(directory: Path) -> dict[str, dict]:
    manifest = json.loads((directory / MANIFEST_NAME).read_text())
    return {e["name"]: e for e in manifest["entries"]}


def rebuild(src: Path, tmp_path: Path, **kwargs) -> tuple[Path, object]:
    res = explode(src, tmp_path / f"{src.name}.out", **kwargs)
    return implode(res.directory, tmp_path / f"rebuilt-{src.name}").output, res


# --------------------------------------------------------------------------- OpenDocument


def _odfpy_documents(tmp_path: Path) -> list[Path]:
    from odf.draw import Page
    from odf.opendocument import (
        OpenDocumentDrawing,
        OpenDocumentPresentation,
        OpenDocumentSpreadsheet,
        OpenDocumentText,
    )
    from odf.style import MasterPage, PageLayout, Style, TextProperties
    from odf.table import Table, TableCell, TableRow
    from odf.text import P, Span

    def paragraph(doc) -> P:
        bold = Style(name="B", family="text")
        bold.addElement(TextProperties(fontweight="bold"))
        doc.automaticstyles.addElement(bold)
        p = P()
        p.addElement(Span(stylename=bold, text="a"))
        p.addText(" ")  # a space between two spans: content, not formatting
        p.addElement(Span(stylename=bold, text="b"))
        return p

    text = OpenDocumentText()
    text.text.addElement(paragraph(text))

    sheet = OpenDocumentSpreadsheet()
    table = Table(name="Sheet1")
    row = TableRow()
    cell = TableCell()
    cell.addElement(paragraph(sheet))
    row.addElement(cell)
    table.addElement(row)
    sheet.spreadsheet.addElement(table)

    docs = [(text, "doc.odt"), (sheet, "book.ods")]
    for cls, name, attr in (
        (OpenDocumentPresentation, "deck.odp", "presentation"),
        (OpenDocumentDrawing, "drawing.odg", "drawing"),
    ):
        doc = cls()
        layout = PageLayout(name="L")
        doc.automaticstyles.addElement(layout)
        master = MasterPage(name="M", pagelayoutname=layout)
        doc.masterstyles.addElement(master)
        getattr(doc, attr).addElement(Page(masterpagename=master))
        docs.append((doc, name))

    paths = []
    for doc, name in docs:
        doc.save(str(tmp_path / name))
        paths.append(tmp_path / name)
    return paths


def test_odfpy_documents_round_trip(tmp_path):
    from odf import teletype
    from odf.opendocument import load
    from odf.text import P

    for path in _odfpy_documents(tmp_path):
        assert verify(path) == [], path.name
        rebuilt, res = rebuild(path, tmp_path)
        entries = manifest_entries(res.directory)
        assert next(iter(entries)) == "mimetype" and entries["mimetype"]["compress_type"] == STORED
        assert "xml" in entries["content.xml"], "content.xml should be pretty-printed"
        doc = load(str(rebuilt))  # odfpy can read the rebuilt package
        paragraphs = [teletype.extractText(p) for p in doc.getElementsByType(P)]
        if path.suffix in (".odt", ".ods"):
            assert paragraphs == ["a b"]
            exploded = (res.directory / "content.xml").read_text()
            assert "</text:span> <text:span" in exploded  # the exploded view keeps the space too


@pytest.mark.parametrize("ext", sorted(ODF_MIMETYPES))
def test_every_odf_type(ext, tmp_path, docx):
    src = odf_package(tmp_path / f"x{ext}")
    assert verify(src) == []
    # Recognised as an embedded document by --recursive.
    host = add_entries(
        docx, tmp_path / "host.docx", [(f"word/embeddings/obj{ext}", src.read_bytes(), DEFLATED)]
    )
    res = explode(host, tmp_path / "host", recursive=True)
    assert res.nested == [f"word/embeddings/obj{ext}"]
    assert verify(host) == []


def test_password_protected_odf(tmp_path):
    src = odf_package(tmp_path / "secret.odt", encrypted=("content.xml", "styles.xml"))
    res = explode(src, tmp_path / "out")
    assert res.encrypted == ["content.xml", "styles.xml"]
    assert len(res.warnings) == 1 and "password-protected" in res.warnings[0]
    entries = manifest_entries(res.directory)
    assert entries["content.xml"].get("encrypted") and "xml" not in entries["content.xml"]
    assert "encrypted" not in entries["meta.xml"] and "xml" in entries["meta.xml"]
    assert "xml" in entries["META-INF/manifest.xml"]  # still readable
    assert (res.directory / "content.xml").read_bytes() == OPAQUE
    rebuilt = implode(res.directory, tmp_path / "rebuilt.odt").output
    assert zipfile.ZipFile(rebuilt).read("content.xml") == OPAQUE
    assert verify(src) == []


# --------------------------------------------------------------------------- EPUB


@pytest.mark.parametrize("version", [2, 3])
def test_epub_round_trip(version, tmp_path):
    src = epub(tmp_path / f"book{version}.epub", version=version)
    assert verify(src) == []
    res = explode(src, tmp_path / "out")
    assert res.warnings == [] and res.encrypted == []
    entries = manifest_entries(res.directory)
    assert next(iter(entries)) == "mimetype" and entries["mimetype"]["compress_type"] == STORED
    assert "xml" in entries["OEBPS/content.opf"] and "xml" in entries["META-INF/container.xml"]
    chapter = "OEBPS/chapter1.xhtml" if version == 3 else "OEBPS/chapter1.html"
    exploded = (res.directory / chapter).read_bytes()
    original = EPUB3_CHAPTER if version == 3 else EPUB2_CHAPTER
    body = original[original.index(b"<body>") :]
    assert body.replace(b"</html>", b"") in exploded  # body text exactly as written
    if version == 3:
        assert b"\n  <head>" in exploded
    rebuilt = implode(res.directory, tmp_path / "rebuilt.epub").output
    assert zipfile.ZipFile(rebuilt).read(chapter) == original


def test_drm_epub(tmp_path):
    enc = epub_encryption((AES, "OEBPS/chapter1.xhtml"), (IDPF_FONT, "OEBPS/fonts/My%20Font.otf"))
    src = epub(tmp_path / "drm.epub", encryption=enc, font="OEBPS/fonts/My Font.otf")
    res = explode(src, tmp_path / "out")
    assert res.encrypted == ["OEBPS/chapter1.xhtml"]
    assert len(res.warnings) == 1 and "DRM" in res.warnings[0]
    entries = manifest_entries(res.directory)
    assert entries["OEBPS/chapter1.xhtml"]["encrypted"] is True
    assert entries["OEBPS/fonts/My Font.otf"]["obfuscated"] is True
    assert "encrypted" not in entries["OEBPS/fonts/My Font.otf"]
    assert verify(src) == []


def test_obfuscated_fonts_are_not_a_warning(tmp_path):
    enc = epub_encryption((IDPF_FONT, "OEBPS/font.otf"))
    res = explode(epub(tmp_path / "fonts.epub", encryption=enc, font="OEBPS/font.otf"), tmp_path / "out")
    assert res.warnings == [] and res.encrypted == []
    assert manifest_entries(res.directory)["OEBPS/font.otf"]["obfuscated"] is True


# --------------------------------------------------------------------------- XPS and Excel binary


@pytest.mark.parametrize("flavor", ["xps", "oxps"])
def test_xps(flavor, tmp_path):
    src = xps(tmp_path / f"doc.{flavor}", flavor)
    assert verify(src) == []
    res = explode(src, tmp_path / "out")
    entries = manifest_entries(res.directory)
    for name in (
        "FixedDocSeq.fdseq",
        "Documents/1/FixedDoc.fdoc",
        "Documents/1/Pages/1.fpage",
        "package/services/metadata/core-properties/1.psmdcp",
    ):
        assert "xml" in entries[name], name
    piece = "Documents/1/Pages/2.fpage/[0].piece"  # fragments of an interleaved part stay raw
    assert "xml" not in entries[piece]
    assert (res.directory / piece).read_bytes() == zipfile.ZipFile(src).read(piece)
    page = (res.directory / "Documents/1/Pages/1.fpage").read_text()
    assert '\n    <Glyphs FontUri="/Resources/font.odttf"' in page and 'UnicodeString="Hello  world"' in page


def test_xlsb(tmp_path, docx):
    src = xlsb(tmp_path / "book.xlsb")
    assert verify(src) == []
    res = explode(src, tmp_path / "out")
    assert (res.directory / "xl" / "workbook.bin").read_bytes() == OPAQUE
    host = add_entries(
        docx, tmp_path / "host.docx", [("word/embeddings/Book.xlsb", src.read_bytes(), DEFLATED)]
    )
    assert explode(host, tmp_path / "host", recursive=True).nested == ["word/embeddings/Book.xlsb"]


# --------------------------------------------------------------------------- digital signatures


def test_signed_package_keeps_exact_bytes(docx, tmp_path):
    unsigned = add_entries(docx, tmp_path / "unsigned.docx", [("customXml/item9.xml", QUIRKY_XML, DEFLATED)])
    signed = add_entries(
        unsigned,
        tmp_path / "signed.docx",
        [("_xmlsignatures/origin.sigs", b"", DEFLATED), ("_xmlsignatures/sig1.xml", SIGNATURE, DEFLATED)],
    )

    res = explode(unsigned, tmp_path / "u")
    assert not res.signed and "xml" in manifest_entries(res.directory)["customXml/item9.xml"]

    res = explode(signed, tmp_path / "s")
    assert res.signed and any("digitally signed" in w for w in res.warnings)
    entries = manifest_entries(res.directory)
    assert "xml" not in entries["customXml/item9.xml"]  # lxml can't reproduce its bytes
    assert "xml" in entries["word/document.xml"]  # byte-exact, so still pretty-printed
    rebuilt = implode(res.directory, tmp_path / "signed-rebuilt.docx").output
    original, again = zipfile.ZipFile(signed), zipfile.ZipFile(rebuilt)
    assert all(original.read(n) == again.read(n) for n in original.namelist())
    assert verify(signed) == [] and verify(unsigned) == []


def test_verify_is_strict_about_signed_packages(tmp_path):
    def pkg(name: str, data: bytes, signed: bool) -> bytes:
        entries = [("a.xml", data, DEFLATED)]
        if signed:
            entries.append(("_xmlsignatures/sig1.xml", SIGNATURE, DEFLATED))
        return write_zip(tmp_path / name, entries).read_bytes()

    same_content = b'<?xml version="1.0"?><data b="1"><empty/><v>A</v></data>'
    assert compare_zips(pkg("1", QUIRKY_XML, False), pkg("2", same_content, False)) == []
    diffs = compare_zips(pkg("3", QUIRKY_XML, True), pkg("4", same_content, True))
    assert diffs == ["a.xml: bytes differ in a signed package (the signature would break)"]
    whitespace = compare_zips(pkg("5", b"<a><b/> <b/></a>", False), pkg("6", b"<a><b/><b/></a>", False))
    assert whitespace == ["a.xml: content differs"]


# --------------------------------------------------------------------------- legacy password protection


def test_password_protected_ooxml(docx, tmp_path):
    pytest.importorskip("olefile")
    from msoffcrypto.format.ooxml import OOXMLFile

    encrypted = tmp_path / "secret.docx"
    with open(docx, "rb") as fh, open(encrypted, "wb") as out:
        OOXMLFile(fh).encrypt("password", out)
    res = explode(encrypted, tmp_path / "out")
    assert res.format == "ole" and res.encrypted == ["EncryptedPackage"]
    assert json.loads((res.directory / MANIFEST_NAME).read_text())["format"] == "ole"
    assert (res.directory / "EncryptedPackage").is_file()
    assert (res.directory / "%06DataSpaces").is_dir()  # control characters escaped
    assert any("password-protected" in w for w in res.warnings)
    with pytest.raises(ExploderinoError, match="read-only"):
        implode(res.directory, tmp_path / "x.docx")


# --------------------------------------------------------------------------- registry


def test_registry_has_no_duplicates():
    extensions = [e for f in FAMILIES for e in f.extensions]
    assert len(extensions) == len(set(extensions))
    assert all(e == e.lower() and e.startswith(".") for e in extensions)


def test_failed_explode_cleans_up(tmp_path):
    src = write_zip(
        tmp_path / "evil.docx", [("ok.xml", b"<a/>", DEFLATED), ("../escape.txt", b"x", DEFLATED)]
    )
    with pytest.raises(ExploderinoError):
        explode(src, tmp_path / "new")
    assert not (tmp_path / "new").exists()
    (tmp_path / "mine").mkdir()
    with pytest.raises(ExploderinoError):
        explode(src, tmp_path / "mine")
    assert (tmp_path / "mine").is_dir() and not any((tmp_path / "mine").iterdir())
