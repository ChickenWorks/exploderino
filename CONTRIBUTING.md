# Contributing to exploderino

Thanks for helping improve exploderino. This guide covers reporting problems, setting up a
checkout, the checks a change must pass, and how releases are made. Everyone taking part is
expected to follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## Reporting bugs and requesting features

Search the [issues](https://github.com/ChickenWorks/exploderino/issues) first, then open a new
one with the bug report or feature request template. Don't attach confidential documents: a
small file you can share, or a description of the document's structure, is enough.

Report security problems privately, as described in [SECURITY.md](SECURITY.md), not in an
issue.

## Getting started

You need [uv](https://docs.astral.sh/uv/) and GNU Make. Docker is only needed for the image and
SBOM targets.

Fork the repository on GitHub, then:

```bash
git clone https://github.com/<your-account>/exploderino.git
cd exploderino
uv sync          # creates .venv with the dev dependencies
make check       # lint, format check and tests
```

`make help` lists every target, and [docs/makefile.md](docs/makefile.md) describes them.

## Making a change

1. Create a branch from `main`. For a large change, open an issue first to agree on the
   approach.
2. Make the change, with tests. Most behavior is covered by `tests/test_roundtrip.py`,
   `tests/test_formats.py` and `tests/test_safety.py`; hostile or malformed input belongs in
   `test_safety.py`.
3. Run `make check`. CI runs the same checks on Python 3.9 to 3.15, builds the package and the
   Docker image, and must pass before merging.
4. Update the docs:
   - `README.md` or the pages in `docs/` for any change to behavior, options, output or
     messages. `tests/test_docs.py` fails if a CLI option or supported extension is
     undocumented, or a link between the Markdown files breaks.
   - `CHANGELOG.md`, under **Unreleased**, in [Keep a Changelog](https://keepachangelog.com/)
     style.
5. Open a pull request and fill in the template.

### Style

- Code is formatted and linted with ruff (`make format`, `make lint`); the rules are in
  `pyproject.toml`.
- The code must run on Python 3.9, so use `from __future__ import annotations` for newer type
  syntax, and avoid newer standard-library features. `make test-oldest` checks this.
- Keep the only required runtime dependency `lxml`. Anything else must be optional, like the
  `[ole]` extra.
- Treat every input as untrusted: documents being exploded and directories being imploded.
  Errors a user can cause should raise `ExploderinoError` with a message that names the file.
- Commit messages: a short imperative summary line, a blank line, then what changed and why.

### Test documents

Don't commit real documents. They may be confidential, and the tests generate everything they
need with python-docx, python-pptx, openpyxl and odfpy, or build packages from the specs in
`tests/builders.py`. To check against your own documents locally, use the opt-in corpus test.

### Dependencies

After changing dependencies in `pyproject.toml`, run `uv lock` and `make sbom`, and commit
`uv.lock` and `sbom/exploderino.cdx.json` together with the change. Dependabot proposes
updates monthly.

## Development

```bash
uv sync                        # .venv with the dev dependencies
uv run pytest                  # test suite
uv run --isolated --python 3.9 pytest  # oldest supported Python, in a throwaway environment
uv run ruff check .            # lint
uv run ruff format --check .   # formatting (drop --check to apply)
make check                     # all three, through the Makefile

# Optional: round-trip every document in a directory, or listed in a file (one path per line)
EXPLODERINO_CORPUS=~/Documents uv run pytest tests/test_corpus.py
```

The dev dependencies (python-docx, python-pptx, openpyxl, odfpy, msoffcrypto-tool, olefile)
generate real Word, PowerPoint, Excel, OpenDocument and password-protected test files. EPUB,
XPS, `.xlsb` and signed packages are built from the specs in `tests/builders.py`.

| Path | Purpose |
|---|---|
| `src/exploderino/cli.py` | Argument parsing, auto-detection, output |
| `src/exploderino/core.py` | Explode, implode and verify for ZIP containers; manifest; safety checks |
| `src/exploderino/xmlfmt.py` | Reversible indent and condense, the round-trip check, declarations |
| `src/exploderino/formats.py` | Format registry, detection, content types |
| `src/exploderino/protection.py` | Encrypted, obfuscated and signed parts |
| `src/exploderino/ole.py` | Read-only OLE stream extraction |
| `tests/test_xmlfmt.py` | Pretty-printing, whitespace rules, the round-trip check |
| `tests/test_roundtrip.py` | Generated Word, Excel and PowerPoint round trips; CLI |
| `tests/test_formats.py` | OpenDocument, EPUB, XPS, `.xlsb`, encryption, signatures |
| `tests/test_safety.py` | Damaged, hostile and unusual input |
| `tests/test_hardening.py` | Hostile and malformed input: names, size limits, implode input, verify, CLI |
| `tests/test_docs.py` | Keeps the README and `docs/` in sync with the code (formats, options, links) |
| `tests/test_corpus.py` | Optional round trip of real documents |
| `tests/builders.py` | Spec-based builders for test packages |
| `docs/` | User documentation |
| `Dockerfile`, `Makefile` | Container image; build, run, test and SBOM targets |
| `sbom/exploderino.cdx.json` | CycloneDX SBOM, regenerated by `make sbom` |
| `.github/workflows/ci.yml` | CI: lint, tests on Python 3.9 to 3.15, package and Docker builds |
| `.github/workflows/release.yml` | Publishes a tagged release to PyPI, GHCR and GitHub Releases |

## Licensing of contributions

exploderino is licensed under the [Apache License 2.0](LICENSE). Unless you state otherwise,
any contribution you submit is licensed under the same terms, as section 5 of the license
describes.

## Releasing

Versions follow [Semantic Versioning](https://semver.org/), and [CHANGELOG.md](CHANGELOG.md)
lists the changes in each release. The version is set in `pyproject.toml` and
`src/exploderino/__init__.py`, and each release is a Git tag `vX.Y.Z`.

### One-time setup

1. On PyPI, add a [trusted publisher](https://docs.pypi.org/trusted-publishers/) for the
   project `exploderino` (before the first release, a "pending publisher"): owner
   `ChickenWorks`, repository `exploderino`, workflow `release.yml`, environment `pypi`.
   PyPI then accepts uploads from that workflow without an API token.
2. Optionally, in the repository's **Settings → Environments**, add required reviewers to the
   `pypi` environment, so that each release waits for approval before it is published.
3. After the first release, check in the package settings on GitHub that the
   `exploderino` container image is public and linked to the repository.

### Each release

1. Update the version in both files, and run `uv lock`, `make sbom` and
   `make rebuild sbom-image` (the image SBOMs record the version).
2. In `CHANGELOG.md`, rename the Unreleased section to the new version and date, start a new
   empty Unreleased section, and update the comparison links at the bottom.
3. Commit, then tag and push:

   ```bash
   git tag -a vX.Y.Z -m "exploderino X.Y.Z"
   git push origin main --follow-tags
   ```

4. The tag starts the [Release workflow](.github/workflows/release.yml). It runs CI, then
   publishes the package to PyPI and the Docker image to `ghcr.io`, and creates a GitHub
   release whose notes are the version's changelog section. While the repository is private,
   the PyPI step is skipped, because PyPI is always public; the image and the GitHub release
   are private like the repository.

If the workflow fails before the PyPI upload, fix the problem, move the tag to the fixed
commit and push it again. PyPI never accepts the same version twice, so after a successful
upload, release a new patch version instead.
