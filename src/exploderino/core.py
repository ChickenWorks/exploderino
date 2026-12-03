"""Explode document containers to directories and implode them back."""

from __future__ import annotations

import codecs
import hashlib
import io
import json
import os
import secrets
import shutil
import stat
import tempfile
import unicodedata
import zipfile
import zlib
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Any

from lxml import etree

from . import __version__, xmlfmt
from .formats import (
    CONTENT_TYPES_PART,
    is_nested_document,
    is_xml_content_type,
    is_xml_name,
    opc_content_types,
    sniff,
)
from .protection import is_signature_part, scan

MANIFEST_NAME = ".exploderino.json"
MANIFEST_VERSION = 1
DEFAULT_MAX_SIZE = 2 * 1024**3  # refuse documents that inflate beyond 2 GiB in total
MAX_NESTING = 8  # embedded documents deeper than this are kept as files
OOXML_EPOCH = (1980, 1, 1, 0, 0, 0)
UTF8_FLAG = 0x800

# The only compression methods OPC, ODF and EPUB packages use. Others (bzip2, LZMA) are
# refused: zipfile decompresses them in one unbounded call, whatever size they declare.
COMPRESSION_METHODS = frozenset({zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED})
NAME_ENCODINGS = ("utf-8", "cp437")
_READ_CHUNK = 1024 * 1024

# OS and editor clutter that implode never packs as a new part. Parts listed in the
# manifest are always packed, whatever their name.
IGNORED_NAMES = frozenset({".DS_Store", "Thumbs.db", "desktop.ini", MANIFEST_NAME})
IGNORED_DIRS = frozenset({".git", ".hg", ".svn"})

# What zipfile raises for damaged or unsupported archive data.
_ZIP_ERRORS = (zipfile.BadZipFile, zlib.error, NotImplementedError, EOFError, ValueError)


class ExploderinoError(Exception):
    """Raised for unsupported, unsafe or malformed input."""


class _SizeLimitError(ExploderinoError):
    """The document inflates beyond the size budget (never downgraded to a warning)."""


@dataclass
class ExplodeResult:
    """What :func:`explode` produced. See the README's Python API section for each field."""

    source: Path
    directory: Path
    format: str
    entries: int
    pretty_printed: int = 0
    nested: list[str] = field(default_factory=list)
    encrypted: list[str] = field(default_factory=list)
    signed: bool = False
    warnings: list[str] = field(default_factory=list)


@dataclass
class ImplodeResult:
    """What :func:`implode` produced. See the README's Python API section for each field."""

    directory: Path
    output: Path
    entries: int
    added: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)


@dataclass
class _Unpacked:
    """What exploding one ZIP package produced (nested packages are folded in)."""

    manifest: dict[str, Any]
    pretty_printed: int = 0
    nested: list[str] = field(default_factory=list)
    encrypted: list[str] = field(default_factory=list)
    signed: bool = False
    warnings: list[str] = field(default_factory=list)

    def absorb(self, name: str, child: _Unpacked) -> None:
        self.pretty_printed += child.pretty_printed
        self.nested += [name, *(f"{name}/{n}" for n in child.nested)]
        self.encrypted += [f"{name}/{n}" for n in child.encrypted]
        self.signed |= child.signed
        self.warnings += [f"{name}: {w}" for w in child.warnings]


class _Budget:
    """Bytes still allowed for the whole document, embedded documents included."""

    def __init__(self, limit: int):
        self.limit = self.remaining = limit

    def take(self, size: int) -> None:
        self.remaining -= size
        if self.remaining < 0:
            raise _SizeLimitError(f"document inflates beyond the {self.limit} byte limit (--max-size)")


class _RawNameInfo(zipfile.ZipInfo):
    """A ZipInfo that writes its name bytes as given, without the UTF-8 flag.

    Used to restore non-ASCII names of archives written without the UTF-8 flag (zipfile
    would otherwise re-encode them as flagged UTF-8). Relies on ZipInfo._encodeFilenameFlags,
    which zipfile uses for both the local and the central directory header.
    """

    __slots__ = ("raw_name",)
    raw_name: bytes

    def _encodeFilenameFlags(self) -> tuple[bytes, int]:
        return self.raw_name, self.flag_bits & ~UTF8_FLAG


def _fold(name: str) -> str:
    """Key under which two names collide on a case-insensitive file system (APFS, NTFS)."""
    return unicodedata.normalize("NFD", name).casefold()


def _check_name(name: str) -> list[str]:
    """Validate an archive entry name and return its path segments.

    Besides traversal (``..``, absolute paths, backslashes), this refuses ``:`` in any
    segment, because Windows reads ``x/D:y`` as a path on drive D:, and control characters,
    which could rewrite the terminal when a name is printed.
    """
    parts = name.split("/")
    if name.endswith("/"):
        parts.pop()  # explicit directory entry
    unsafe = (
        not parts
        or any(p in ("", ".", "..") or ":" in p for p in parts)
        or "\\" in name
        or any(ord(c) < 0x20 or c == "\x7f" for c in name)
    )
    if unsafe:
        raise ExploderinoError(f"unsafe entry name: {name!r}")
    if _fold(parts[0]) == _fold(MANIFEST_NAME):
        raise ExploderinoError(f"archive contains a part named {MANIFEST_NAME}, which exploderino reserves")
    return parts


def _target(root: Path, parts: list[str]) -> Path:
    """``root`` joined with checked segments, refusing anything that would land outside it."""
    target = root.joinpath(*parts)
    base = os.path.abspath(root)
    if os.path.commonpath([base, os.path.abspath(target)]) != base:
        raise ExploderinoError(f"unsafe entry name: {'/'.join(parts)!r}")
    return target


def _write_new(target: Path, data: bytes) -> None:
    """Create ``target``, failing if a file the file system considers the same already exists."""
    try:
        with open(target, "xb") as fh:
            fh.write(data)
    except (FileExistsError, IsADirectoryError) as exc:
        raise ExploderinoError(f"entry {target.name!r} collides with another entry on disk") from exc


def _decoded_name(info: zipfile.ZipInfo) -> tuple[str, str | None]:
    """The entry's real name, plus the legacy encoding of its bytes if the UTF-8 flag is unset."""
    if info.flag_bits & UTF8_FLAG:
        return info.filename, None
    raw = info.orig_filename.encode("cp437")  # zipfile decoded unflagged names as cp437
    if raw.isascii():
        return info.filename, None
    try:
        return raw.decode("utf-8"), "utf-8"  # what most tools actually wrote
    except UnicodeDecodeError:
        return info.filename, "cp437"


def _make_sibling_dir(path: Path, suffix: str) -> Path:
    """Create a new, uniquely named hidden directory next to ``path``, honoring the umask."""
    while True:
        candidate = path.with_name(f".{path.name}.{secrets.token_hex(4)}{suffix}")
        try:
            os.mkdir(candidate, 0o777)
            return candidate
        except FileExistsError:
            continue


# --------------------------------------------------------------------------- explode


def explode(
    source: Path | str,
    out_dir: Path | str | None = None,
    *,
    pretty: bool = True,
    recursive: bool = False,
    force: bool = False,
    max_size: int = DEFAULT_MAX_SIZE,
) -> ExplodeResult:
    """Unpack ``source`` into ``out_dir`` (default: ``<source>.exploded``).

    The document is exploded into a temporary directory next to ``out_dir`` and moved into
    place only when everything succeeded, so a failure never touches an existing directory.

    Raises:
        ExploderinoError: the input is unsupported, unsafe, malformed or too large, or the
            output directory can't be used.
        OSError: a file-system operation failed, e.g. for lack of permission.
    """
    source = Path(source)
    if not source.is_file():
        raise ExploderinoError(f"{source}: not a file")
    out = Path(out_dir) if out_dir else default_exploded_dir(source)
    # Work with the absolute path, so that "-o ." has a parent to build the result in
    final = Path(os.path.abspath(out))
    kind = sniff(source)
    if kind not in ("zip", "ole"):
        raise ExploderinoError(f"{source}: not a ZIP-based or OLE document")
    _check_out_dir(final, force)

    data = source.read_bytes()
    final.parent.mkdir(parents=True, exist_ok=True)
    staging = _make_sibling_dir(final, ".tmp")
    try:
        budget = _Budget(max_size)
        if kind == "zip":
            unpacked = _explode_zip(data, staging, pretty=pretty, recursive=recursive, budget=budget, depth=0)
        else:
            from .ole import explode_ole

            manifest, encrypted, warnings = explode_ole(source, staging, budget.take)
            unpacked = _Unpacked(manifest, encrypted=encrypted, warnings=warnings)
        _write_manifest(staging, unpacked.manifest, source.name, data)
        leftover = _move_into_place(staging, final)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    if leftover:
        unpacked.warnings.append(leftover)
    return ExplodeResult(
        source=source,
        directory=out,
        format=kind,
        entries=len(unpacked.manifest["entries"]),
        pretty_printed=unpacked.pretty_printed,
        nested=unpacked.nested,
        encrypted=unpacked.encrypted,
        signed=unpacked.signed,
        warnings=unpacked.warnings,
    )


def default_exploded_dir(source: Path) -> Path:
    """Where :func:`explode` writes by default: ``<source>.exploded`` next to the source."""
    return source.with_name(source.name + ".exploded")


def _check_out_dir(out: Path, force: bool) -> None:
    if out.is_symlink():
        raise ExploderinoError(f"{out}: is a symbolic link; choose another output directory")
    if not out.exists():
        return
    if not out.is_dir():
        raise ExploderinoError(f"{out}: exists and is not a directory")
    if any(out.iterdir()):
        if not force:
            raise ExploderinoError(f"{out}: directory is not empty (use --force to replace it)")
        try:
            read_manifest(out)
        except ExploderinoError:
            raise ExploderinoError(
                f"{out}: refusing to replace a directory that was not created by exploderino"
            ) from None


def _move_into_place(staging: Path, out: Path) -> str | None:
    """Replace ``out`` with ``staging``. If that fails, ``out`` is left as it was.

    An existing ``out`` keeps its identity: its contents are swapped, not the directory itself,
    so it keeps its permissions and can be the current directory. Returns a warning if the
    replaced contents could not be deleted completely.
    """
    if not out.exists():
        os.replace(staging, out)
        return None
    backup = _make_sibling_dir(out, ".old")
    moved_out: list[str] = []
    moved_in: list[str] = []
    try:
        for child in list(out.iterdir()):
            os.replace(child, backup / child.name)
            moved_out.append(child.name)
        for child in list(staging.iterdir()):
            os.replace(child, out / child.name)
            moved_in.append(child.name)
    except BaseException:
        try:
            for name in moved_in:
                os.replace(out / name, staging / name)
            for name in moved_out:
                os.replace(backup / name, out / name)
            os.rmdir(backup)
        except OSError as exc:
            raise ExploderinoError(
                f"{out}: replacing the directory failed, and so did restoring it; "
                f"the previous contents are in {backup}"
            ) from exc
        raise
    os.rmdir(staging)
    shutil.rmtree(backup, ignore_errors=True)
    if backup.exists():
        return f"the replaced directory could not be deleted completely; it was left at {backup}"
    return None


def _open_zip(
    data: bytes, budget: _Budget
) -> tuple[zipfile.ZipFile, dict[str, zipfile.ZipInfo], dict[str, str]]:
    """Open an archive and reject anything unsafe before a single file is written.

    Returns the archive, its members by real name, and the legacy name encoding of members
    whose non-ASCII names were stored without the UTF-8 flag.
    """
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
        infos = zf.infolist()
    except (*_ZIP_ERRORS, UnicodeDecodeError) as exc:
        raise ExploderinoError(f"corrupt ZIP container: {exc}") from exc
    budget.take(sum(i.file_size for i in infos))

    members: dict[str, zipfile.ZipInfo] = {}
    legacy: dict[str, str] = {}
    files: set[str] = set()
    dirs: set[str] = set()
    for info in infos:
        name, encoding = _decoded_name(info)
        parts = _check_name(name)
        key = _fold("/".join(parts))
        if key in files or (key in dirs and not info.is_dir()):
            raise ExploderinoError(f"duplicate entry in archive (names collide on disk): {name!r}")
        if info.flag_bits & 0x1:
            raise ExploderinoError(f"entry is encrypted: {name!r}")
        if info.compress_type not in COMPRESSION_METHODS:
            raise ExploderinoError(f"unsupported compression method {info.compress_type}: {name!r}")
        (dirs if info.is_dir() else files).add(key)
        dirs.update(_fold("/".join(parts[:i])) for i in range(1, len(parts)))
        members[name] = info
        if encoding:
            legacy[name] = encoding
    clash = files & dirs
    if clash:
        raise ExploderinoError(f"entry is both a file and a directory: {sorted(clash)[0]!r}")
    return zf, members, legacy


def _read(zf: zipfile.ZipFile, info: zipfile.ZipInfo, name: str) -> bytes:
    """Read an entry in chunks, so it never inflates beyond its declared (budgeted) size."""
    chunks = []
    try:
        with zf.open(info) as fh:
            while True:
                chunk = fh.read(_READ_CHUNK)
                if not chunk:
                    break
                chunks.append(chunk)
    except _ZIP_ERRORS as exc:
        raise ExploderinoError(f"cannot read {name!r}: {exc}") from exc
    return b"".join(chunks)


def _explode_zip(
    data: bytes, out: Path, *, pretty: bool, recursive: bool, budget: _Budget, depth: int
) -> _Unpacked:
    zf, members, legacy = _open_zip(data, budget)

    def read(name: str) -> bytes:
        return _read(zf, members[name], name)

    types = opc_content_types(read(CONTENT_TYPES_PART), members) if CONTENT_TYPES_PART in members else {}
    protection = scan(read, members, types)
    exact = bool(protection.signatures)  # signatures cover raw bytes
    unpacked = _Unpacked(
        {"format": "zip", "comment": zf.comment.decode("latin-1"), "entries": []},
        encrypted=sorted(protection.encrypted),
        signed=exact,
        warnings=list(protection.warnings),
    )
    kept_nested = []

    for name, info in members.items():
        entry: dict[str, Any] = {
            "name": name,
            "compress_type": info.compress_type,
            "date_time": list(info.date_time),
        }
        if name in legacy:
            entry["name_encoding"] = legacy[name]
        unpacked.manifest["entries"].append(entry)
        target = _target(out, _check_name(name))
        if info.is_dir():
            entry["is_dir"] = True
            target.mkdir(parents=True, exist_ok=True)
            continue

        payload = read(name)
        target.parent.mkdir(parents=True, exist_ok=True)
        nested = recursive and is_nested_document(name, payload)
        if name in protection.encrypted:
            entry["encrypted"] = True  # opaque bytes: never parse
            _write_new(target, payload)
        elif nested and (exact or depth >= MAX_NESTING):
            kept_nested.append(name)
            _write_new(target, payload)
        elif nested:
            if _explode_nested(name, payload, target, unpacked, pretty=pretty, budget=budget, depth=depth):
                entry["nested"] = True
        elif (
            pretty
            and (is_xml_name(name) or is_xml_content_type(types.get(name)))
            and (formatted := _pretty(name, payload, exact, unpacked.warnings))
        ):
            budget.take(max(0, len(formatted[0]) - len(payload)))  # indentation counts too
            entry["xml"] = formatted[1].to_json()
            _write_new(target, formatted[0])
            unpacked.pretty_printed += 1
        else:
            _write_new(target, payload)
        if name in protection.obfuscated:
            entry["obfuscated"] = True

    if kept_nested:
        why = "the document is signed" if exact else f"they are nested more than {MAX_NESTING} levels deep"
        unpacked.warnings.append(f"{len(kept_nested)} embedded documents were kept as files because {why}")
    return unpacked


def _explode_nested(
    name: str, payload: bytes, target: Path, unpacked: _Unpacked, *, pretty: bool, budget: _Budget, depth: int
) -> bool:
    """Explode an embedded document in place; keep it as a file (with a warning) if it is damaged."""
    try:
        target.mkdir()
    except FileExistsError as exc:
        raise ExploderinoError(f"entry {name!r} collides with another entry on disk") from exc
    try:
        child = _explode_zip(payload, target, pretty=pretty, recursive=True, budget=budget, depth=depth + 1)
    except _SizeLimitError:
        raise
    except ExploderinoError as exc:
        shutil.rmtree(target)
        _write_new(target, payload)
        unpacked.warnings.append(
            f"{name}: embedded document could not be exploded and was kept as a file ({exc})"
        )
        return False
    _write_manifest(target, child.manifest, target.name, payload)
    unpacked.absorb(name, child)
    return True


def _pretty(
    name: str, payload: bytes, exact: bool, warnings: list[str]
) -> tuple[bytes, xmlfmt.XmlInfo] | None:
    try:
        return xmlfmt.pretty(payload, exact=exact)
    except etree.XMLSyntaxError:
        warnings.append(f"{name}: not well-formed XML, left as-is")
        return None


def _write_manifest(out: Path, manifest: dict[str, Any], source_name: str, data: bytes) -> None:
    full = {
        "tool": "exploderino",
        "tool_version": __version__,
        "manifest_version": MANIFEST_VERSION,
        "source": {
            "name": source_name,
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        },
        **manifest,
    }
    text = json.dumps(full, indent=2) + "\n"
    try:
        # newline="\n": the same bytes on every platform, so manifests diff cleanly in git
        with open(out / MANIFEST_NAME, "x", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
    except FileExistsError as exc:
        raise ExploderinoError(f"an entry collides on disk with {MANIFEST_NAME}") from exc


def read_manifest(directory: Path | str) -> dict[str, Any]:
    """Read and validate the manifest of an exploded directory.

    Raises:
        ExploderinoError: there is no manifest, or it is damaged or from an unsupported version.
    """
    path = Path(directory) / MANIFEST_NAME
    if not path.is_file():
        raise ExploderinoError(f"{directory}: no {MANIFEST_NAME} found; not an exploded document")
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ExploderinoError(f"{path}: damaged manifest: {exc}") from exc
    if not isinstance(manifest, dict) or manifest.get("manifest_version") != MANIFEST_VERSION:
        raise ExploderinoError(f"{path}: unsupported or damaged manifest")
    if not _valid_manifest(manifest):
        raise ExploderinoError(f"{path}: damaged manifest (missing or invalid fields)")
    return manifest


# Largest value of each MS-DOS date and time field (year, month, day, hour, minute, second)
_DOS_DATE_TIME_MAX = (2107, 15, 31, 31, 63, 62)


def _valid_manifest(m: dict[str, Any]) -> bool:
    if m.get("format") == "ole":
        return isinstance(m.get("entries"), list)
    if not (
        m.get("format") == "zip"
        and isinstance(m.get("source"), dict)
        and isinstance(m["source"].get("name"), str)
        and isinstance(m.get("comment", ""), str)
        and _encodable(m.get("comment", ""), "latin-1")
        and isinstance(m.get("entries"), list)
    ):
        return False
    names = set()
    for e in m["entries"]:
        if not _valid_entry(e):
            return False
        key = _fold(e["name"].rstrip("/"))
        if key in names:
            return False  # a duplicate would pack the same file twice
        names.add(key)
    return True


def _valid_entry(e: Any) -> bool:
    if not (
        isinstance(e, dict)
        and isinstance(e.get("name"), str)
        and type(e.get("compress_type")) is int
        and e["compress_type"] in COMPRESSION_METHODS
        and isinstance(e.get("date_time"), list)
        and len(e["date_time"]) == 6
        and all(type(x) is int for x in e["date_time"])
        and e["date_time"][0] >= 1980
        and all(0 <= x <= hi for x, hi in zip(e["date_time"], _DOS_DATE_TIME_MAX))
    ):
        return False
    encoding = e.get("name_encoding")
    if encoding is not None and not (encoding in NAME_ENCODINGS and _encodable(e["name"], encoding)):
        return False
    return "xml" not in e or _valid_xml_info(e["xml"])


def _valid_xml_info(x: Any) -> bool:
    if not (
        isinstance(x, dict)
        and (x.get("declaration") is None or isinstance(x.get("declaration"), str))
        and isinstance(x.get("encoding"), str)
        and isinstance(x.get("bom"), bool)
        and isinstance(x.get("trailer"), str)
    ):
        return False
    try:
        codecs.lookup(x["encoding"])
    except LookupError:
        return False
    return (x["declaration"] or "").isascii() and not x["trailer"].strip(" \t\r\n")


def _encodable(text: str, encoding: str) -> bool:
    try:
        text.encode(encoding)
    except UnicodeEncodeError:
        return False
    return True


# --------------------------------------------------------------------------- implode


def implode(directory: Path | str, output: Path | str | None = None, *, force: bool = False) -> ImplodeResult:
    """Rebuild a document from a directory produced by :func:`explode`.

    The default ``output`` is the directory name without ``.exploded``, or else the original
    file name next to the directory.

    Raises:
        ExploderinoError: the directory or its manifest is unusable, an edited part is no
            longer well-formed XML, or ``output`` exists and ``force`` is not set.
        OSError: a file-system operation failed, e.g. for lack of permission.
    """
    directory = Path(directory).absolute()
    manifest = read_manifest(directory)
    if manifest["format"] != "zip":
        kind = manifest["format"].upper()
        raise ExploderinoError(
            f"{directory}: {kind} containers are exploded read-only and cannot be imploded"
        )
    out = Path(output) if output else default_imploded_path(directory, manifest)
    if out.is_dir():
        raise ExploderinoError(f"{out}: is a directory; choose an output file with -o")
    if out.exists() and not force:
        raise ExploderinoError(f"{out}: already exists (use --force to overwrite)")

    out.parent.mkdir(parents=True, exist_ok=True)
    mode = (out.stat().st_mode & 0o7777) if out.exists() else None
    tmp = _create_temp_file(out)
    try:
        with open(tmp, "wb") as fh:
            count, added, missing = _implode_zip(fh, directory, manifest, directory.resolve(), depth=0)
        if mode is not None:
            os.chmod(tmp, mode)  # a replaced file keeps its permissions
        os.replace(tmp, out)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return ImplodeResult(directory=directory, output=out, entries=count, added=added, missing=missing)


def _create_temp_file(out: Path) -> Path:
    """Create an empty, uniquely named file next to ``out``, with permissions from the umask."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    while True:
        tmp = out.with_name(f".{out.name}.{secrets.token_hex(4)}.tmp")
        try:
            os.close(os.open(tmp, flags, 0o666))
            return tmp
        except FileExistsError:
            continue


def default_imploded_path(directory: Path, manifest: dict[str, Any]) -> Path:
    """Where :func:`implode` writes by default (see :func:`implode`)."""
    if directory.name.endswith(".exploded"):
        return directory.with_name(directory.name[: -len(".exploded")])
    name = manifest["source"]["name"]
    # The manifest may come from someone else: never let it pick a path or a dotfile
    if not name or name.startswith(".") or any(c in name for c in "/\\:") or name != name.strip():
        raise ExploderinoError(
            f"{directory}: the manifest's source name {name!r} isn't a plain document name; "
            "choose an output file with -o"
        )
    return directory.with_name(name)


def _inside(root: Path, path: Path) -> Path:
    """Refuse symlinks and anything resolving outside the exploded directory."""
    if path.is_symlink():
        raise ExploderinoError(f"{path}: refusing to pack a symbolic link")
    resolved = path.resolve()
    if resolved != root and root not in resolved.parents:
        raise ExploderinoError(f"{path}: resolves outside the exploded directory")
    return path


def _read_regular(path: Path) -> bytes:
    """Read a part's file, refusing FIFOs, devices and sockets (reading could block forever)."""
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ExploderinoError(f"{path}: not a regular file")
    return path.read_bytes()


def _implode_zip(
    fh: IO[bytes], directory: Path, manifest: dict[str, Any], root: Path, depth: int
) -> tuple[int, list[str], list[str]]:
    known: set[str] = set()
    nested_dirs: set[Path] = set()
    added: list[str] = []
    missing: list[str] = []
    count = 0

    with zipfile.ZipFile(fh, "w") as zf:
        for entry in manifest["entries"]:
            name = entry["name"]
            known.add(_fold(name.rstrip("/")))
            path = _inside(root, _target(directory, _check_name(name)))
            info = _zip_info(name, tuple(entry["date_time"]), entry.get("name_encoding"))
            info.compress_type = entry["compress_type"]

            if entry.get("is_dir"):
                zf.writestr(info, b"")
                count += 1
                continue
            if entry.get("nested") and path.is_dir():
                payload = _implode_nested(path, name, root, depth, added, missing)
                nested_dirs.add(path.resolve())
            elif not path.exists():
                missing.append(name)
                continue
            elif "xml" in entry:
                payload = _compact_xml(path, xmlfmt.XmlInfo.from_json(entry["xml"]))
            else:
                payload = _read_regular(path)
            zf.writestr(info, payload)
            count += 1

        for path in sorted(_iter_new_files(directory, nested_dirs, root)):
            name = path.relative_to(directory).as_posix()
            if _fold(name) in known:  # the same part, spelled differently by the file system
                continue
            _check_name(name)
            info = _zip_info(name, OOXML_EPOCH, None)
            info.compress_type = zipfile.ZIP_DEFLATED
            payload = _read_regular(path)
            if is_xml_name(name):
                try:
                    payload = xmlfmt.compact_new(payload)
                except (etree.XMLSyntaxError, xmlfmt.XmlEncodingError) as exc:
                    raise ExploderinoError(f"{path}: new part is not well-formed XML: {exc}") from exc
            zf.writestr(info, payload)
            added.append(name)
            count += 1

        zf.comment = manifest.get("comment", "").encode("latin-1")
    return count, added, missing


def _implode_nested(
    path: Path, name: str, root: Path, depth: int, added: list[str], missing: list[str]
) -> bytes:
    """Rebuild an embedded document that explode exploded in place."""
    if depth >= MAX_NESTING:
        raise ExploderinoError(f"{path}: embedded documents are nested more than {MAX_NESTING} levels deep")
    manifest = read_manifest(path)
    if manifest["format"] != "zip":
        raise ExploderinoError(f"{path}: embedded document has an unsupported manifest")
    buf = io.BytesIO()
    _, child_added, child_missing = _implode_zip(buf, path, manifest, root, depth + 1)
    added.extend(f"{name}/{n}" for n in child_added)
    missing.extend(f"{name}/{n}" for n in child_missing)
    return buf.getvalue()


def _zip_info(name: str, date_time: tuple[int, ...], name_encoding: str | None) -> zipfile.ZipInfo:
    if not name_encoding:
        return zipfile.ZipInfo(name, date_time=date_time)  # type: ignore[arg-type]
    info = _RawNameInfo(name, date_time=date_time)  # type: ignore[arg-type]
    info.raw_name = name.encode(name_encoding)
    return info


def _compact_xml(path: Path, info: xmlfmt.XmlInfo) -> bytes:
    data = _read_regular(path)
    try:
        return xmlfmt.compact(data, info)
    except etree.XMLSyntaxError as exc:
        raise ExploderinoError(f"{path}: XML is no longer well-formed: {exc}") from exc
    except xmlfmt.XmlEncodingError as exc:
        raise ExploderinoError(f"{path}: {exc}") from exc


def _ignored_file(name: str) -> bool:
    """OS clutter, and editor swap and backup files."""
    return name in IGNORED_NAMES or name.startswith(("._", ".#")) or name.endswith(("~", ".swp", ".swo"))


def _iter_new_files(directory: Path, skip_dirs: set[Path], root: Path) -> Iterator[Path]:
    for parent, dirs, files in os.walk(directory):
        parent_path = Path(parent)
        dirs[:] = [d for d in dirs if d not in IGNORED_DIRS]
        for d in dirs:
            _inside(root, parent_path / d)
        dirs[:] = [d for d in dirs if (parent_path / d).resolve() not in skip_dirs]
        for fname in files:
            if _ignored_file(fname):
                continue
            yield _inside(root, parent_path / fname)


# --------------------------------------------------------------------------- verify


def verify(source: Path | str, *, recursive: bool = True, max_size: int = DEFAULT_MAX_SIZE) -> list[str]:
    """Explode and implode ``source`` in a temporary directory; return a list of differences.

    An empty list means a clean round trip. Only ZIP-based documents can be verified.

    Raises:
        ExploderinoError: the input can't be exploded or imploded.
    """
    source = Path(source)
    if not source.is_file():
        raise ExploderinoError(f"{source}: not a file")
    if sniff(source) != "zip":
        raise ExploderinoError(f"{source}: only ZIP-based documents can be round-tripped")
    with tempfile.TemporaryDirectory(prefix="exploderino-") as tmp:
        exploded = Path(tmp) / "exploded"
        rebuilt = Path(tmp) / "rebuilt" / source.name
        explode(source, exploded, recursive=recursive, max_size=max_size)
        implode(exploded, rebuilt)
        try:
            return compare_zips(source.read_bytes(), rebuilt.read_bytes())
        except (*_ZIP_ERRORS, UnicodeDecodeError) as exc:
            raise ExploderinoError(f"{source}: cannot compare: {exc}") from exc


def compare_zips(original: bytes, rebuilt: bytes, prefix: str = "") -> list[str]:
    """Differences between two archives: entry names, order, compression, timestamps and content.

    XML parts count as unchanged when they have the same XML content (canonical form, which
    includes all whitespace text, plus the DOCTYPE), except in digitally signed packages,
    where every part must keep its exact bytes.
    """
    a = zipfile.ZipFile(io.BytesIO(original))
    b = zipfile.ZipFile(io.BytesIO(rebuilt))
    a_names = [i.filename for i in a.infolist()]
    b_names = [i.filename for i in b.infolist()]
    if a_names != b_names:
        return [f"{prefix}entry list differs: {a_names} != {b_names}"]

    types = opc_content_types(a.read(CONTENT_TYPES_PART), a_names) if CONTENT_TYPES_PART in a_names else {}
    exact = any(is_signature_part(n, types.get(n)) for n in a_names)
    diffs = []
    if a.comment != b.comment:
        diffs.append(f"{prefix}archive comment differs")
    for name in a_names:
        ia, ib = a.getinfo(name), b.getinfo(name)
        if (ia.flag_bits ^ ib.flag_bits) & UTF8_FLAG:
            diffs.append(f"{prefix}{name}: name encoding differs")
        if ia.compress_type != ib.compress_type:
            diffs.append(f"{prefix}{name}: compression {ia.compress_type} != {ib.compress_type}")
        if ia.date_time != ib.date_time:
            diffs.append(f"{prefix}{name}: timestamp {ia.date_time} != {ib.date_time}")
        da, db = a.read(name), b.read(name)
        if da == db:
            continue
        if exact:
            diffs.append(f"{prefix}{name}: bytes differ in a signed package (the signature would break)")
        elif is_nested_document(name, da) and db.startswith(b"PK"):
            # Embedded documents are re-compressed, so compare their parts instead.
            diffs.extend(compare_zips(da, db, prefix=f"{prefix}{name}/"))
        elif not xmlfmt.same_content(da, db):
            diffs.append(f"{prefix}{name}: content differs")
    return diffs
