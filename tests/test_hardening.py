"""Hostile and malformed input: names, size limits, explode output, implode input, verify and the CLI."""

from __future__ import annotations

import io
import json
import os
import stat
import sys
import zipfile
from pathlib import Path

import pytest

from exploderino import (
    DEFAULT_MAX_SIZE,
    MANIFEST_NAME,
    ExploderinoError,
    explode,
    implode,
    read_manifest,
    xmlfmt,
)
from exploderino.cli import main
from exploderino.core import compare_zips

from builders import DEFLATED, STORED, add_entries, write_zip

# --------------------------------------------------------------------------- names


@pytest.mark.parametrize(
    "name",
    [
        "x/D:Users/Public/evil.txt",  # Windows: a path on drive D:
        "word/C:.git/hooks/post-checkout",  # Windows: relative to the current directory on C:
        "word/document.xml:stream",  # Windows: an NTFS alternate data stream
        "word/x\x1b]0;title\x07.xml",  # terminal escape sequence
        "word/a\x7f.xml",
    ],
)
def test_names_with_drive_letters_streams_or_control_characters_are_rejected(name, tmp_path):
    src = write_zip(tmp_path / "bad.docx", [(name, b"<a/>", DEFLATED)])
    with pytest.raises(ExploderinoError, match="unsafe entry name"):
        explode(src, tmp_path / "out")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["bad.docx"]


def test_unsafe_names_are_printed_escaped(tmp_path, capsys):
    src = write_zip(tmp_path / "bad.docx", [("word/x\x1b[2K.xml", b"<a/>", DEFLATED)])
    assert main(["explode", str(src)]) == 1
    err = capsys.readouterr().err
    assert "\x1b" not in err and "\\x1b" in err


# --------------------------------------------------------------------------- size budget


def test_compression_methods_other_than_stored_and_deflated_are_rejected(tmp_path):
    src = tmp_path / "bz.docx"
    with zipfile.ZipFile(src, "w") as zf:
        zf.writestr("word/a.bin", b"\0" * 1000, compress_type=zipfile.ZIP_BZIP2)
    with pytest.raises(ExploderinoError, match="unsupported compression method 12"):
        explode(src, tmp_path / "out")


def _declare_size(data: bytes, size: int) -> bytes:
    """Rewrite the uncompressed size of a one-entry archive in both of its headers."""
    buf = bytearray(data)
    buf[22:26] = size.to_bytes(4, "little")  # local file header
    central = buf.index(b"PK\x01\x02")
    buf[central + 24 : central + 28] = size.to_bytes(4, "little")
    return bytes(buf)


def test_entries_never_inflate_beyond_their_declared_size(tmp_path):
    honest = write_zip(tmp_path / "honest.docx", [("word/a.bin", b"\0" * 10_000_000, DEFLATED)])
    liar = tmp_path / "liar.docx"
    liar.write_bytes(_declare_size(honest.read_bytes(), 16))
    with pytest.raises(ExploderinoError, match="cannot read"):
        explode(liar, tmp_path / "out", max_size=1000)


def test_indentation_counts_towards_the_size_limit(docx, tmp_path):
    deep = b"<r>" + b"<a>" * 60 + b"<b/>" * 2000 + b"</a>" * 60 + b"</r>"
    src = add_entries(docx, tmp_path / "deep.docx", [("word/deep.xml", deep, DEFLATED)])
    inflated = sum(i.file_size for i in zipfile.ZipFile(src).infolist())
    explode(src, tmp_path / "plain", pretty=False, max_size=inflated)  # fits without indentation
    with pytest.raises(ExploderinoError, match="byte limit"):
        explode(src, tmp_path / "pretty", max_size=inflated + 1000)


def test_indentation_depth_is_capped_and_reversible():
    depth = xmlfmt.MAX_INDENT_DEPTH * 3
    data = b"<a>" * depth + b"<b/>" + b"</a>" * depth
    formatted, info = xmlfmt.pretty(data)
    widest = max(len(line) - len(line.lstrip(b" ")) for line in formatted.splitlines())
    assert widest == 2 * xmlfmt.MAX_INDENT_DEPTH
    assert xmlfmt.compact(formatted, info) == data


def test_legacy_ole_files_respect_the_size_limit(docx, tmp_path):
    pytest.importorskip("olefile")
    from msoffcrypto.format.ooxml import OOXMLFile

    encrypted = tmp_path / "secret.docx"
    with open(docx, "rb") as fh, open(encrypted, "wb") as out:
        OOXMLFile(fh).encrypt("password", out)
    with pytest.raises(ExploderinoError, match="byte limit"):
        explode(encrypted, tmp_path / "out", max_size=1000)
    res = explode(encrypted, tmp_path / "ok")
    entry = next(e for e in read_manifest(res.directory)["entries"] if e["path"] == "EncryptedPackage")
    assert entry["encrypted"] is True


def test_damaged_ole_file_is_a_clean_error(tmp_path):
    pytest.importorskip("olefile")
    bad = tmp_path / "bad.doc"
    bad.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 600)
    with pytest.raises(ExploderinoError, match="damaged OLE file"):
        explode(bad, tmp_path / "out")


# --------------------------------------------------------------------------- explode output


def test_failed_force_swap_restores_the_old_directory(docx, tmp_path):
    if os.name == "nt" or os.geteuid() == 0:
        pytest.skip("relies on POSIX directory permissions")
    out = explode(docx, tmp_path / "out").directory
    (out / "word" / "notes.txt").write_text("my edits")
    os.chmod(out / "word", 0o555)  # a directory can't move to another parent without write access
    try:
        with pytest.raises(PermissionError):
            explode(docx, out, force=True)
    finally:
        os.chmod(out / "word", 0o755)
    assert (out / "word" / "notes.txt").read_text() == "my edits"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["out", "report.docx"]


def test_force_keeps_the_directory_itself(docx, tmp_path):
    out = explode(docx, tmp_path / "out").directory
    (out / "word" / "notes.txt").write_text("my edits")
    before = out.stat().st_ino
    explode(docx, out, force=True)
    assert out.stat().st_ino == before
    assert not (out / "word" / "notes.txt").exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["out", "report.docx"]


def test_force_never_replaces_a_directory_with_a_fake_manifest(docx, tmp_path):
    victim = tmp_path / "victim"
    victim.mkdir()
    (victim / MANIFEST_NAME).write_text("")
    (victim / "keep.txt").write_text("precious")
    with pytest.raises(ExploderinoError, match="not created by exploderino"):
        explode(docx, victim, force=True)
    assert (victim / "keep.txt").read_text() == "precious"


def test_explode_into_the_current_directory(docx, tmp_path, monkeypatch):
    here = tmp_path / "here"
    here.mkdir()
    monkeypatch.chdir(here)
    res = explode(docx, ".")
    assert res.directory == Path(".")
    assert Path(os.getcwd()) == here and MANIFEST_NAME in os.listdir(".")
    explode(docx, ".", force=True)  # replacing it keeps the current directory usable
    assert MANIFEST_NAME in os.listdir(".")


def test_manifest_uses_unix_line_endings(docx, tmp_path):
    out = explode(docx, tmp_path / "out").directory
    assert b"\r\n" not in (out / MANIFEST_NAME).read_bytes()


# --------------------------------------------------------------------------- implode input


def _edit_manifest(directory: Path, change) -> None:
    path = directory / MANIFEST_NAME
    manifest = json.loads(path.read_text())
    change(manifest)
    path.write_text(json.dumps(manifest))


@pytest.mark.parametrize(
    "change",
    [
        lambda m: m["entries"].append(dict(m["entries"][0])),  # duplicate entry
        lambda m: m["entries"][0].update(date_time=[1970, 1, 1, 0, 0, 0]),
        lambda m: m["entries"][0].update(compress_type=12),
        lambda m: m["entries"][0].update(compress_type=8.0),
        lambda m: m["entries"][0].update(name_encoding="utf-16-le"),
        lambda m: m["entries"][0].update(xml={}),
        lambda m: m.update(comment="€"),
    ],
)
def test_manifest_values_that_cannot_be_packed_are_rejected(change, docx, tmp_path):
    out = explode(docx, tmp_path / "out").directory
    _edit_manifest(out, change)
    with pytest.raises(ExploderinoError, match="damaged manifest"):
        implode(out, tmp_path / "x.docx")


@pytest.mark.parametrize("name", [".bashrc", "../x.docx", "a/b.docx", " deck.pptx"])
def test_default_output_name_from_the_manifest_must_be_plain(name, docx, tmp_path):
    out = explode(docx, tmp_path / "proposal").directory
    _edit_manifest(out, lambda m: m["source"].update(name=name))
    with pytest.raises(ExploderinoError, match="plain document name"):
        implode(out)
    implode(out, tmp_path / "chosen.docx")  # an explicit output is fine


def test_implode_skips_version_control_and_editor_files(docx, tmp_path):
    out = explode(docx, tmp_path / "out").directory
    (out / ".git" / "hooks").mkdir(parents=True)
    (out / ".git" / "HEAD").write_text("ref: refs/heads/main")
    (out / "word" / ".document.xml.swp").write_bytes(b"swap")
    (out / "word" / "document.xml~").write_bytes(b"backup")
    (out / "word" / ".#document.xml").write_bytes(b"lock")
    assert implode(out, tmp_path / "x.docx").added == []


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs named pipes")
def test_implode_refuses_special_files(docx, tmp_path):
    out = explode(docx, tmp_path / "out").directory
    os.mkfifo(out / "word" / "pipe.bin")
    with pytest.raises(ExploderinoError, match="not a regular file"):
        implode(out, tmp_path / "x.docx")


def test_implode_new_file_permissions_follow_the_umask(docx, tmp_path):
    if os.name == "nt":
        pytest.skip("POSIX permissions")
    out = explode(docx, tmp_path / "out").directory
    old = os.umask(0o027)
    try:
        rebuilt = implode(out, tmp_path / "x.docx").output
    finally:
        os.umask(old)
    assert stat.S_IMODE(rebuilt.stat().st_mode) == 0o640


# --------------------------------------------------------------------------- verify


def _zip(entries, comment=b"") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data, compress, when in entries:
            info = zipfile.ZipInfo(name, date_time=when)
            info.compress_type = compress
            zf.writestr(info, data)
        zf.comment = comment
    return buf.getvalue()


T1, T2 = (2020, 1, 1, 0, 0, 0), (2021, 1, 1, 0, 0, 0)


@pytest.mark.parametrize(
    ("rebuilt", "difference"),
    [
        (_zip([("b", b"2", STORED, T1), ("a", b"1", STORED, T1)]), "entry list differs"),
        (_zip([("a", b"1", STORED, T1), ("b", b"2", STORED, T1)], b"c"), "archive comment differs"),
        (_zip([("a", b"1", DEFLATED, T1), ("b", b"2", STORED, T1)]), "a: compression 0 != 8"),
        (_zip([("a", b"1", STORED, T2), ("b", b"2", STORED, T1)]), "a: timestamp"),
        (_zip([("a", b"1", STORED, T1), ("b", b"3", STORED, T1)]), "b: content differs"),
    ],
)
def test_verify_reports_each_kind_of_difference(rebuilt, difference):
    original = _zip([("a", b"1", STORED, T1), ("b", b"2", STORED, T1)])
    assert compare_zips(original, original) == []
    diffs = compare_zips(original, rebuilt)
    assert len(diffs) == 1 and diffs[0].startswith(difference)


# --------------------------------------------------------------------------- CLI


def test_batch_errors_name_the_input(tmp_path, capsys):
    bad = tmp_path / "bad.docx"
    bad.write_bytes(b"PK\x03\x04 not really")
    assert main(["explode", str(bad)]) == 1
    assert f"error: {bad}: corrupt ZIP container" in capsys.readouterr().err


def test_file_system_errors_start_with_the_input(docx, tmp_path, capsys):
    blocker = tmp_path / "blocker"
    blocker.write_text("a file, not a directory")
    assert main(["explode", str(docx), "-o", str(blocker / "out")]) == 1
    assert capsys.readouterr().err.startswith(f"error: {docx}: ")


@pytest.mark.parametrize("value", ["0", "-1", "lots"])
def test_max_size_must_be_a_positive_number(value, docx):
    with pytest.raises(SystemExit) as exc:
        main(["explode", "--max-size", value, str(docx)])
    assert exc.value.code == 2


def test_abbreviated_global_options_are_not_accepted(docx):
    with pytest.raises(SystemExit) as exc:
        main(["--js", str(docx)])
    assert exc.value.code == 2


def test_default_max_size_is_exported():
    assert DEFAULT_MAX_SIZE == 2 * 1024**3


def test_python_m_entry_point(docx, tmp_path):
    import subprocess

    out = subprocess.run(
        [sys.executable, "-m", "exploderino", "--version"], capture_output=True, text=True, check=True
    )
    assert out.stdout.startswith("exploderino ")
