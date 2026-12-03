"""Explode documents into directories of readable files and implode them back."""

__version__ = "1.0.0"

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
