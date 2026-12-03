"""Read-only explode of legacy OLE compound files (.doc, .xls, .ppt, ...)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

_UNSAFE = set('/\\:*?"<>|%')
_T = TypeVar("_T")


def _safe_component(name: str) -> str:
    """Make an OLE stream name filesystem-safe; control chars become %XX."""
    safe = "".join(f"%{ord(c):02X}" if ord(c) < 0x20 or c in _UNSAFE else c for c in name)
    return "%2E" + safe[1:] if safe in (".", "..") else safe


def _read_stream(ole: Any, parts: list[str]) -> bytes:
    with ole.openstream(parts) as stream:
        return stream.read()  # type: ignore[no-any-return]


def explode_ole(
    source: Path, out: Path, take: Callable[[int], None]
) -> tuple[dict[str, Any], list[str], list[str]]:
    """Write every stream to a file; return (manifest, encrypted streams, warnings).

    ``take(size)`` is called with each stream's size before it is read, and raises when the
    document exceeds its size budget. Streams can share sectors, so the output can be much
    larger than the file.
    """
    from .core import MANIFEST_NAME, ExploderinoError, _fold, _write_new

    try:
        import olefile
    except ImportError as exc:
        raise ExploderinoError(
            "legacy OLE files need the optional 'olefile' package: pip install 'exploderino[ole]'"
        ) from exc

    def parse(call: Callable[..., _T], *args: Any) -> _T:
        # olefile raises many exception types for damaged input
        try:
            return call(*args)
        except Exception as exc:
            raise ExploderinoError(f"damaged OLE file: {exc}") from exc

    warnings: list[str] = []
    encrypted: list[str] = []
    entries: list[dict[str, Any]] = []
    ole = parse(olefile.OleFileIO, str(source))
    with ole:
        for parts in parse(ole.listdir, True, False):
            rel = [_safe_component(p) for p in parts]
            if _fold(rel[0]) == _fold(MANIFEST_NAME):
                raise ExploderinoError(
                    f"OLE file contains a stream named {MANIFEST_NAME}, which exploderino reserves"
                )
            take(parse(ole.get_size, parts))
            data = parse(_read_stream, ole, parts)
            target = out.joinpath(*rel)
            target.parent.mkdir(parents=True, exist_ok=True)
            _write_new(target, data)
            entry: dict[str, Any] = {"stream": parts, "path": "/".join(rel)}
            if parts == ["EncryptedPackage"]:
                entry["encrypted"] = True
                encrypted.append("EncryptedPackage")
                warnings.append(
                    "password-protected Office file: the document is inside the encrypted "
                    "EncryptedPackage stream; remove the password to work with it"
                )
            entries.append(entry)
    return {"format": "ole", "entries": entries}, encrypted, warnings
