from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from exploderino import MANIFEST_NAME, ExploderinoError, explode, implode, verify
from exploderino.cli import main
from exploderino.core import compare_zips

from builders import write_zip

# --------------------------------------------------------------------------- round trips


@pytest.mark.parametrize("fixture", ["docx", "xlsx", "pptx"])
def test_real_documents_round_trip(fixture, request, tmp_path):
    path = request.getfixturevalue(fixture)
    assert verify(path) == []

    out = explode(path)
    assert out.directory == path.with_name(path.name + ".exploded")
    assert (out.directory / "[Content_Types].xml").is_file()
    assert b"\n  <Relationship " in (out.directory / "_rels" / ".rels").read_bytes()
    assert out.pretty_printed > 0

    rebuilt = tmp_path / f"rebuilt{path.suffix}"
    implode(out.directory, rebuilt)
    assert compare_zips(path.read_bytes(), rebuilt.read_bytes()) == []
    assert zipfile.ZipFile(rebuilt).namelist() == zipfile.ZipFile(path).namelist()


def test_rebuilt_docx_opens_and_keeps_whitespace(docx, tmp_path):
    import docx as python_docx

    out = explode(docx)
    rebuilt = implode(out.directory, tmp_path / "out.docx").output
    text = [p.text for p in python_docx.Document(rebuilt).paragraphs]
    assert "Leading and trailing   spaces matter" in text


def test_edit_exploded_xml(xlsx, tmp_path):
    import openpyxl

    out = explode(xlsx)
    sheet = out.directory / "xl" / "worksheets" / "sheet1.xml"
    sheet.write_text(sheet.read_text().replace("<v>42</v>", "<v>99</v>"))
    rebuilt = implode(out.directory, tmp_path / "edited.xlsx").output
    assert openpyxl.load_workbook(rebuilt)["Sheet"]["B2"].value == 99


def test_no_pretty_is_byte_identical(docx, tmp_path):
    out = explode(docx, tmp_path / "raw", pretty=False)
    original = zipfile.ZipFile(docx)
    for name in original.namelist():
        assert (out.directory / name).read_bytes() == original.read(name)


def test_odf_mimetype_stays_first_and_stored(tmp_path):
    src = write_zip(
        tmp_path / "doc.odt",
        [
            ("mimetype", b"application/vnd.oasis.opendocument.text", zipfile.ZIP_STORED),
            (
                "content.xml",
                b"<office:document-content xmlns:office='urn:o'><a/></office:document-content>",
                zipfile.ZIP_DEFLATED,
            ),
        ],
    )
    out = explode(src)
    rebuilt = implode(out.directory, tmp_path / "rebuilt.odt").output
    info = zipfile.ZipFile(rebuilt).infolist()[0]
    assert info.filename == "mimetype"
    assert info.compress_type == zipfile.ZIP_STORED
    assert info.date_time == (2020, 5, 17, 10, 30, 0)


def test_recursive_embedded_workbook(docx, xlsx, tmp_path):
    host = tmp_path / "host.docx"
    with zipfile.ZipFile(docx) as src, zipfile.ZipFile(host, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            dst.writestr(info, src.read(info))
        dst.write(xlsx, "word/embeddings/Microsoft_Excel_Worksheet.xlsx")

    out = explode(host, recursive=True)
    nested = out.directory / "word" / "embeddings" / "Microsoft_Excel_Worksheet.xlsx"
    assert nested.is_dir()
    assert (nested / MANIFEST_NAME).is_file()
    assert (nested / "xl" / "workbook.xml").is_file()
    assert out.nested == ["word/embeddings/Microsoft_Excel_Worksheet.xlsx"]

    rebuilt = implode(out.directory, tmp_path / "rebuilt.docx").output
    assert compare_zips(host.read_bytes(), rebuilt.read_bytes()) == []
    assert verify(host) == []


def test_added_and_deleted_parts(docx, tmp_path):
    out = explode(docx)
    (out.directory / "extra").mkdir()
    (out.directory / "extra" / "item1.xml").write_text("<root>\n  <x/>\n</root>\n")
    (out.directory / ".DS_Store").write_bytes(b"junk")
    (out.directory / "docProps" / "app.xml").unlink()

    res = implode(out.directory, tmp_path / "out.docx")
    assert res.added == ["extra/item1.xml"]
    assert res.missing == ["docProps/app.xml"]
    zf = zipfile.ZipFile(res.output)
    assert zf.read("extra/item1.xml") == b"<root><x/></root>\n"  # indentation removed
    assert ".DS_Store" not in zf.namelist()


# --------------------------------------------------------------------------- safety


def test_rejects_path_traversal(tmp_path):
    src = write_zip(tmp_path / "evil.docx", [("../../escape.txt", b"x", zipfile.ZIP_DEFLATED)])
    with pytest.raises(ExploderinoError, match="unsafe entry"):
        explode(src)
    assert not (tmp_path.parent / "escape.txt").exists()


def test_rejects_oversized_archive(docx):
    with pytest.raises(ExploderinoError, match="limit"):
        explode(docx, max_size=100)


def test_does_not_clobber_foreign_directory(docx, tmp_path):
    target = tmp_path / "mine"
    target.mkdir()
    (target / "important.txt").write_text("keep me")
    with pytest.raises(ExploderinoError, match="not empty"):
        explode(docx, target)
    with pytest.raises(ExploderinoError, match="not created by exploderino"):
        explode(docx, target, force=True)
    assert (target / "important.txt").read_text() == "keep me"

    explode(docx, tmp_path / "ours")
    explode(docx, tmp_path / "ours", force=True)  # replacing our own output is fine


def test_xml_entities_not_expanded(tmp_path):
    xxe = b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY e SYSTEM "file:///etc/passwd">]><r><a>&e;</a></r>'
    src = write_zip(tmp_path / "x.docx", [("word/document.xml", xxe, zipfile.ZIP_DEFLATED)])
    out = explode(src)
    assert b"root:" not in (out.directory / "word" / "document.xml").read_bytes()


def test_rejects_non_office_file(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("hello")
    with pytest.raises(ExploderinoError, match="not a ZIP-based or OLE"):
        explode(path)


# --------------------------------------------------------------------------- OLE


def test_ole_stream_names_are_made_safe():
    from exploderino.ole import _safe_component

    assert _safe_component("\x05SummaryInformation") == "%05SummaryInformation"
    assert _safe_component("a/b") == "a%2Fb"
    assert _safe_component("..") == "%2E."


# --------------------------------------------------------------------------- CLI


def test_cli(docx, tmp_path, capsys):
    assert main(["explode", str(docx)]) == 0
    exploded = Path(capsys.readouterr().out.strip())
    assert exploded.is_dir()

    assert main(["implode", str(exploded)]) == 1  # original exists, no --force
    assert "already exists" in capsys.readouterr().err

    assert main(["--json", "implode", str(exploded), "-o", str(tmp_path / "x.docx")]) == 0
    assert json.loads(capsys.readouterr().out)[0]["output"] == str(tmp_path / "x.docx")

    assert main(["verify", str(docx)]) == 0
    assert capsys.readouterr().out.startswith("OK")


def test_cli_exit_codes_and_json(docx, tmp_path, capsys, monkeypatch):
    assert main(["explode", str(docx), str(docx), "-o", str(tmp_path / "x")]) == 2  # -o needs one input
    capsys.readouterr()

    assert main(["--json", "verify", str(docx)]) == 0
    assert json.loads(capsys.readouterr().out) == [{"file": str(docx), "ok": True, "differences": []}]

    monkeypatch.setattr(
        "exploderino.cli.verify", lambda path, max_size: ["word/document.xml: content differs"]
    )
    assert main(["verify", str(docx)]) == 1
    assert "FAIL" in capsys.readouterr().out

    assert main(["--json", "explode", str(tmp_path / "missing.docx")]) == 1
    assert json.loads(capsys.readouterr().out)[0]["input"].endswith("missing.docx")


def test_implode_default_output_without_exploded_suffix(docx, tmp_path):
    out = explode(docx, tmp_path / "work" / "deck").directory
    assert implode(out).output == tmp_path / "work" / "report.docx"
    with pytest.raises(ExploderinoError, match="already exists"):
        implode(out)
    assert implode(out, force=True).output == tmp_path / "work" / "report.docx"


def test_cli_detects_what_to_do(docx, xlsx, tmp_path, capsys):
    # A document is exploded, an exploded directory is imploded: no command needed.
    assert main([str(docx), str(xlsx)]) == 0
    exploded = [Path(line) for line in capsys.readouterr().out.split()]
    assert exploded == [docx.with_name("report.docx.exploded"), xlsx.with_name("book.xlsx.exploded")]

    (exploded[0] / "word" / "document.xml").write_text(
        (exploded[0] / "word" / "document.xml").read_text().replace("Quarterly", "Annual")
    )
    assert main(["--json", str(exploded[0]), "-o", str(tmp_path / "annual.docx")]) == 0
    result = json.loads(capsys.readouterr().out)[0]
    assert result["action"] == "implode" and result["output"] == str(tmp_path / "annual.docx")
    import docx as python_docx

    assert python_docx.Document(tmp_path / "annual.docx").paragraphs[0].text == "Annual report"

    # Mixed batch, flags before the paths, and an unrelated directory is refused.
    stranger = tmp_path / "stranger"
    stranger.mkdir()
    assert main(["-f", str(docx), str(exploded[1]), str(stranger)]) == 1
    captured = capsys.readouterr()
    assert captured.out.split() == [str(exploded[0]), str(xlsx)]
    assert "was not created by exploderino" in captured.err

    assert main(["auto", str(docx), "--force"]) == 0  # the explicit form works too
    assert main(["verify", str(docx)]) == 0
