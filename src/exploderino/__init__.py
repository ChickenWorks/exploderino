"""Turn Office, OpenDocument, EPUB and XPS documents into directories of readable XML, and back again."""

__version__ = "1.0.1"

from .core import (
    DEFAULT_MAX_SIZE,
    MANIFEST_NAME,
    ExplodeResult,
    ExploderinoError,
    ImplodeResult,
    explode,
    implode,
    read_manifest,
    verify,
)

__all__ = [
    "DEFAULT_MAX_SIZE",
    "MANIFEST_NAME",
    "ExplodeResult",
    "ExploderinoError",
    "ImplodeResult",
    "explode",
    "implode",
    "read_manifest",
    "verify",
]
