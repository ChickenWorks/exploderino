"""Damaged, hostile and unusual input."""

from __future__ import annotations

import json
import os
import re
import stat
import zipfile
from pathlib import Path

import pytest

from exploderino import MANIFEST_NAME, ExploderinoError, explode, implode, verify
from exploderino.cli import main
from exploderino.core import MAX_NESTING

from builders import (
    DEFLATED,
    SIGNATURE,
    STORED,
    add_entries,
    epub,
    epub_encryption,
    odf_package,
    write_zip,
)


def nest(inner: bytes, depth: int, tmp_path: Path) -> bytes:
    """Wrap a document in ``depth`` levels of host documents."""
    data = inner
    for level in range(depth):
        data = write_zip(
            tmp_path / f"level{level}.docx", [("word/embeddings/inner.docx", data, DEFLATED)]
        ).read_bytes()
    return data


# --------------------------------------------------------------------------- size budget and nesting


def test_size_limit_covers_embedded_documents(docx, tmp_path):
    inner = docx.read_bytes()
    inflated = sum(i.file_size for i in zipfile.ZipFile(docx).infolist())
    host = add_entries(
        docx, tmp_path / "host.docx", [(f"word/embeddings/d{i}.docx", inner, DEFLATED) for i in range(4)]
    )
    limit = sum(i.file_size for i in zipfile.ZipFile(host).infolist()) + inflated  # room for one, not four
    explode(host, tmp_path / "flat", max_size=limit)  # without --recursive it fits
    with pytest.raises(ExploderinoError, match="byte limit"):
        explode(host, tmp_path / "deep", recursive=True, max_size=limit)
    assert not (tmp_path / "deep").exists()
    with pytest.raises(ExploderinoError, match="byte limit"):
        verify(host, max_size=limit)


def test_nesting_depth_is_capped(docx, tmp_path):
    src = tmp_path / "deep.docx"
    src.write_bytes(nest(docx.read_bytes(), MAX_NESTING + 2, tmp_path))
    res = explode(src, tmp_path / "out", recursive=True)
    assert len(res.nested) == MAX_NESTING
    assert any("nested more than" in w for w in res.warnings)
    assert verify(src) == []


def test_damaged_embedded_document_is_kept_as_a_file(docx, tmp_path):
    broken = b"PK\x03\x04" + b"\x00" * 64
    host = add_entries(docx, tmp_path / "host.docx", [("word/embeddings/Book.xlsx", broken, DEFLATED)])
    res = explode(host, tmp_path / "out", recursive=True)
    assert (res.directory / "word/embeddings/Book.xlsx").read_bytes() == broken
    assert any("Book.xlsx: embedded document could not be exploded" in w for w in res.warnings)
    assert verify(host) == []


# --------------------------------------------------------------------------- damaged input


def _corrupt_crc(path: Path) -> Path:
    data = bytearray(path.read_bytes())
    info = zipfile.ZipFile(path).getinfo("word/document.xml")
    data[info.header_offset + 30 + len(info.filename) + 5] ^= 0xFF  # flip a byte of the compressed data
    path.write_bytes(bytes(data))
    return path


def test_damaged_entry_is_a_clean_error_and_the_batch_continues(docx, tmp_path, capsys):
    bad = _corrupt_crc(add_entries(docx, tmp_path / "bad.docx", []))
    with pytest.raises(ExploderinoError, match=re.escape("cannot read 'word/document.xml'")):
        explode(bad, tmp_path / "x")
    assert main(["--json", "explode", str(bad), str(docx)]) == 1
    results = json.loads(capsys.readouterr().out)
    assert "error" in results[0] and results[1]["format"] == "zip"


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        "{}",
        json.dumps({"manifest_version": 1, "format": "zip", "source": {"name": "x"}, "entries": [{}]}),
    ],
)
def test_damaged_manifest_is_a_clean_error(docx, tmp_path, content):
    out = explode(docx, tmp_path / "out").directory
    (out / MANIFEST_NAME).write_text(content)
    with pytest.raises(ExploderinoError, match="manifest"):
        implode(out, tmp_path / "x.docx")


def test_failed_force_explode_keeps_the_previous_directory(docx, tmp_path):
    out = explode(docx, tmp_path / "out").directory
    (out / "word" / "document.xml").write_text("edited")
    with pytest.raises(ExploderinoError):
        explode(docx, out, force=True, max_size=10)
    assert (out / "word" / "document.xml").read_text() == "edited"
    assert not [p for p in tmp_path.iterdir() if p.name.endswith(".tmp")]


# --------------------------------------------------------------------------- names


@pytest.mark.parametrize(
    "names",
    [
        ["./a.xml"],
        ["w//a.xml"],
        ["./"],
        ["café.xml", "café.xml"],  # NFC and NFD spell the same file on macOS
        ["Straße.xml", "STRASSE.xml"],  # full case folding
        ["a.xml", "A.XML"],
        [MANIFEST_NAME],
        ["x", "x/y.xml"],  # a file and a directory with the same path
    ],
)
def test_names_that_would_collide_or_escape_are_rejected(names, tmp_path):
    src = write_zip(tmp_path / "x.docx", [(n, b"<a/>", DEFLATED) for n in names])
    with pytest.raises(ExploderinoError):
        explode(src, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_directories_differing_only_in_case_round_trip(tmp_path):
    src = write_zip(
        tmp_path / "book.epub",
        [("OEBPS/Text/ch1.xhtml", b"<a/>", DEFLATED), ("OEBPS/text/ch2.xhtml", b"<b/>", DEFLATED)],
    )
    assert verify(src) == []


def test_unflagged_utf8_names_keep_their_bytes(tmp_path):
    src = write_zip(
        tmp_path / "book.epub",
        [("mimetype", b"application/epub+zip", STORED), ("cafXX.xhtml", b"<a/>", DEFLATED)],
    )
    src.write_bytes(src.read_bytes().replace(b"cafXX", "café".encode()))  # same length, UTF-8 flag unset
    res = explode(src, tmp_path / "out")
    assert (res.directory / "café.xhtml").is_file()
    rebuilt = implode(res.directory, tmp_path / "rebuilt.epub").output
    assert "café".encode() in rebuilt.read_bytes()
    info = zipfile.ZipFile(rebuilt).infolist()[1]
    assert not info.flag_bits & 0x800
    assert verify(src) == []


# --------------------------------------------------------------------------- implode safety


def test_implode_refuses_symlinks(docx, tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("private")
    out = explode(docx, tmp_path / "out").directory
    (out / "stolen.txt").symlink_to(secret)
    with pytest.raises(ExploderinoError, match="symbolic link"):
        implode(out, tmp_path / "a.docx")
    (out / "stolen.txt").unlink()
    part = out / "docProps" / "app.xml"
    part.unlink()
    part.symlink_to(secret)
    with pytest.raises(ExploderinoError, match="symbolic link"):
        implode(out, tmp_path / "b.docx")
    assert not (tmp_path / "a.docx").exists() and not (tmp_path / "b.docx").exists()


def test_implode_keeps_permissions(docx, tmp_path):
    out = explode(docx, tmp_path / "out").directory
    target = tmp_path / "doc.docx"
    target.write_bytes(b"")
    os.chmod(target, 0o640)
    implode(out, target, force=True)
    assert stat.S_IMODE(target.stat().st_mode) == 0o640
    fresh = implode(out, tmp_path / "fresh.docx").output
    mask = os.umask(0)
    os.umask(mask)
    assert stat.S_IMODE(fresh.stat().st_mode) == 0o666 & ~mask


def test_implode_from_inside_the_directory(docx, tmp_path, monkeypatch):
    out = explode(docx, tmp_path / "copy.docx.exploded").directory
    monkeypatch.chdir(out)
    assert implode(".").output == tmp_path / "copy.docx"


def test_default_output_that_is_a_directory(docx, tmp_path):
    out = explode(docx, tmp_path / "sub" / "work").directory
    (tmp_path / "sub" / "report.docx").mkdir()
    with pytest.raises(ExploderinoError, match="is a directory"):
        implode(out)


def test_broken_xml_fails_implode_without_leaving_files(docx, tmp_path):
    out = explode(docx, tmp_path / "out").directory
    (out / "word" / "document.xml").write_text("<w:document>")
    with pytest.raises(ExploderinoError, match="no longer well-formed"):
        implode(out, tmp_path / "x.docx")
    (out / "word" / "document.xml").unlink()
    (out / "new.xml").write_text("<oops>")
    with pytest.raises(ExploderinoError, match="new part is not well-formed"):
        implode(out, tmp_path / "x.docx")
    assert [p.name for p in tmp_path.iterdir()] == ["out"] or not (tmp_path / "x.docx").exists()
    assert not [p for p in tmp_path.iterdir() if p.suffix == ".tmp"]


# --------------------------------------------------------------------------- protection details


def test_whole_package_encrypted_odf(tmp_path):
    manifest = (
        b'<?xml version="1.0" encoding="UTF-8"?>\n<manifest:manifest '
        b'xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.3">'
        b'<manifest:file-entry manifest:full-path="encrypted-package" '
        b'manifest:media-type="application/vnd.oasis.opendocument.text" manifest:size="9000">'
        b"<manifest:encryption-data><manifest:algorithm "
        b'manifest:algorithm-name="http://www.w3.org/2009/xmlenc11#aes256-gcm" '
        b'manifest:initialisation-vector="AAAA"/>'
        b"</manifest:encryption-data></manifest:file-entry></manifest:manifest>"
    )
    src = write_zip(
        tmp_path / "secret.odt",
        [
            ("mimetype", b"application/vnd.oasis.opendocument.text", STORED),
            ("encrypted-package", b"\x00\x01" * 500, STORED),
            ("META-INF/manifest.xml", manifest, DEFLATED),
        ],
    )
    res = explode(src, tmp_path / "out")
    assert res.encrypted == ["encrypted-package"]
    assert verify(src) == []


def test_openoffice_1_manifest_namespace(tmp_path):
    src = odf_package(tmp_path / "old.odt", encrypted=("content.xml",))
    data = (
        zipfile.ZipFile(src)
        .read("META-INF/manifest.xml")
        .replace(
            b"urn:oasis:names:tc:opendocument:xmlns:manifest:1.0", b"http://openoffice.org/2001/manifest"
        )
    )
    old = tmp_path / "old2.odt"
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(old, "w") as zout:
        for info in zin.infolist():
            zout.writestr(info, data if info.filename == "META-INF/manifest.xml" else zin.read(info))
    assert explode(old, tmp_path / "out").encrypted == ["content.xml"]


@pytest.mark.parametrize(
    "uri", ["/OEBPS/chapter1.xhtml", "../OEBPS/chapter1.xhtml", "OEBPS/chapter%31.xhtml"]
)
def test_epub_encryption_uris_resolve_against_the_root(uri, tmp_path):
    enc = epub_encryption(("http://www.w3.org/2001/04/xmlenc#aes128-cbc", uri))
    assert explode(epub(tmp_path / "b.epub", encryption=enc), tmp_path / "out").encrypted == [
        "OEBPS/chapter1.xhtml"
    ]


def test_drm_marker_without_encrypted_parts_warns(tmp_path):
    src = add_entries(
        epub(tmp_path / "a.epub"), tmp_path / "kobo.epub", [("rights.xml", b"<kdrm/>", DEFLATED)]
    )
    res = explode(src, tmp_path / "out")
    assert any("possibly DRM-protected: rights.xml" in w for w in res.warnings)


def test_unreadable_protection_manifest_warns(tmp_path):
    src = epub(tmp_path / "b.epub", encryption=b"<encryption>&</encryption>")
    res = explode(src, tmp_path / "out")
    assert any("could not read META-INF/encryption.xml" in w for w in res.warnings)


def test_signed_document_keeps_embedded_documents_as_files(docx, tmp_path):
    host = add_entries(
        docx,
        tmp_path / "signed.docx",
        [
            ("word/embeddings/Book.docx", docx.read_bytes(), DEFLATED),
            ("_xmlsignatures/sig1.xml", SIGNATURE, DEFLATED),
        ],
    )
    res = explode(host, tmp_path / "out", recursive=True)
    assert res.nested == [] and (res.directory / "word/embeddings/Book.docx").is_file()
    assert any("kept as files because the document is signed" in w for w in res.warnings)
    assert verify(host) == []


def test_signed_embedded_document_marks_the_result_signed(docx, tmp_path):
    signed = add_entries(docx, tmp_path / "signed.docx", [("_xmlsignatures/sig1.xml", SIGNATURE, DEFLATED)])
    host = add_entries(
        docx, tmp_path / "host.docx", [("word/embeddings/Signed.docx", signed.read_bytes(), DEFLATED)]
    )
    assert explode(host, tmp_path / "out", recursive=True).signed


def test_parts_declared_xml_or_signature_by_content_type(tmp_path):
    types = (
        b'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        b'<Override PartName="/Pages/page1.xaml" ContentType="application/vnd.ms-package.xps-fixedpage+xml"/>'
        b'<Override PartName="/Sigs/S1.bin" '
        b'ContentType="application/vnd.openxmlformats-package.digital-signature-xmlsignature+xml"/></Types>'
    )
    src = write_zip(
        tmp_path / "doc.xps",
        [("[Content_Types].xml", types, DEFLATED), ("Pages/page1.xaml", b"<a><b/></a>", DEFLATED)],
    )
    res = explode(src, tmp_path / "out")
    assert (res.directory / "Pages/page1.xaml").read_bytes().count(b"\n") > 1  # pretty-printed
    signed = write_zip(
        tmp_path / "s.xps", [("[Content_Types].xml", types, DEFLATED), ("Sigs/S1.bin", SIGNATURE, DEFLATED)]
    )
    assert explode(signed, tmp_path / "s").signed


def test_zip_level_encryption_is_rejected(tmp_path):
    src = write_zip(tmp_path / "x.docx", [("a.xml", b"<a/>", DEFLATED)])
    data = bytearray(src.read_bytes())
    data[6] |= 1  # general purpose flag of the local header
    central = data.rfind(b"PK\x01\x02")
    data[central + 8] |= 1
    src.write_bytes(bytes(data))
    with pytest.raises(ExploderinoError, match="encrypted"):
        explode(src, tmp_path / "out")


def test_malformed_vml_is_left_as_is_with_a_warning(docx, tmp_path):
    host = add_entries(
        docx, tmp_path / "v.docx", [("word/drawing.vml", b"<xml><o:shapelayout></xml>", DEFLATED)]
    )
    res = explode(host, tmp_path / "out")
    assert "word/drawing.vml: not well-formed XML, left as-is" in res.warnings
    assert verify(host) == []
