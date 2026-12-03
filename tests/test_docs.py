"""Keep the README and docs/ in step with the code, and the links between them working."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from exploderino.cli import _build_parser
from exploderino.formats import FAMILIES, XML_EXTENSIONS

ROOT = Path(__file__).parents[1]
README = ROOT / "README.md"
# The user documentation: every format and option must be described somewhere in it
USER_DOCS = [README, *sorted((ROOT / "docs").glob("*.md"))]
DOCS = "\n".join(path.read_text(encoding="utf-8") for path in USER_DOCS)
# The README links to the repository by absolute URL, so that its links also work on PyPI
REPO_URL = "https://github.com/ChickenWorks/exploderino/blob/main/"


def _prose(path: Path) -> str:
    """The file without its fenced code blocks, which hold examples rather than links."""
    return re.sub(r"```.*?```", "", path.read_text(encoding="utf-8"), flags=re.S)


def _slug(heading: str) -> str:
    """GitHub's anchor for a heading."""
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def _anchors(path: Path) -> set[str]:
    return {_slug(h) for h in re.findall(r"^#{1,6} (.+)$", _prose(path), flags=re.M)}


def _links(path: Path) -> list[str]:
    """Targets of inline links and of reference-style link definitions."""
    text = _prose(path)
    return re.findall(r"\]\(([^)\s]+)\)", text) + re.findall(r"^\[[^\]]+\]:\s*(\S+)", text, flags=re.M)


def test_every_supported_extension_is_documented():
    missing = [e for f in FAMILIES for e in f.extensions if f"`{e}`" not in DOCS]
    assert missing == []


def test_every_pretty_printed_extension_is_documented():
    assert [e for e in XML_EXTENSIONS if f"`{e}`" not in DOCS] == []


@pytest.mark.parametrize(
    "path",
    [*USER_DOCS, ROOT / "CONTRIBUTING.md", ROOT / "SECURITY.md"],
    ids=lambda path: path.relative_to(ROOT).as_posix(),
)
def test_links_to_markdown_files_and_headings_resolve(path):
    broken = []
    for link in _links(path):
        if link.startswith(REPO_URL):
            target, base = link[len(REPO_URL) :], ROOT
        elif re.match(r"[a-z]+:", link):
            continue  # other URLs aren't checked
        else:
            target, base = link, path.parent
        name, _, anchor = target.partition("#")
        dest = (base / name).resolve() if name else path
        if dest.suffix != ".md":
            continue  # only Markdown files, and the headings in them, are checked
        if not dest.is_file() or (anchor and anchor not in _anchors(dest)):
            broken.append(link)
    assert broken == []


def test_readme_links_are_absolute():
    """PyPI shows the README too, and resolves neither relative links nor heading anchors."""
    assert [link for link in _links(README) if not link.startswith("https://")] == []


def test_every_cli_option_is_documented():
    parser = _build_parser()
    options = {opt for action in parser._actions for opt in action.option_strings}
    for sub in parser._subparsers._group_actions[0].choices.values():
        options |= {opt for action in sub._actions for opt in action.option_strings}
    undocumented = [o for o in options - {"-h", "--help"} if not re.search(rf"(?<![\w-]){o}(?![\w-])", DOCS)]
    assert sorted(undocumented) == []
