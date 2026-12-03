"""Opt-in round trip of real documents.

Set EXPLODERINO_CORPUS to a directory (searched recursively for supported ZIP-based
formats) or to a text file listing one document path per line:

    EXPLODERINO_CORPUS=~/Documents uv run pytest tests/test_corpus.py
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from exploderino import verify
from exploderino.formats import ZIP_DOCUMENT_EXTENSIONS, sniff

CORPUS = os.environ.get("EXPLODERINO_CORPUS")


def _documents() -> list[Path]:
    if not CORPUS:
        return []
    root = Path(CORPUS).expanduser()
    if root.is_file():
        candidates = [Path(line.strip()) for line in root.read_text().splitlines() if line.strip()]
    else:
        candidates = sorted(p for p in root.rglob("*") if p.suffix.lower() in ZIP_DOCUMENT_EXTENSIONS)
    return [p for p in candidates if p.is_file() and sniff(p) == "zip"]


@pytest.mark.skipif(not CORPUS, reason="set EXPLODERINO_CORPUS to run against real documents")
@pytest.mark.parametrize("path", _documents(), ids=str)
def test_real_document_round_trips(path):
    assert verify(path) == []
