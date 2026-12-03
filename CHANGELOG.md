# Changelog

All notable changes to exploderino are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this
project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.0.2] - 2026-12-03

### Changed

- The README introduction explains why rebuilding a document is the hard part, and what
  exploderino doesn't do.
- The package description, `exploderino --help` and `make help` describe exploderino in the
  same words: "Turn Office, OpenDocument, EPUB and XPS documents into directories of readable
  XML, and back again."

## [1.0.1] - 2026-12-03

### Security

- The Docker image installs lxml 6.2.1 (was 6.2.0), which fixes crashes in `iterparse()` and
  `XMLPullParser` that the security fixes in lxml 6.2.0 missed. exploderino parses with
  `etree.fromstring()` and uses neither, so this is a precaution.

## [1.0.0] - 2026-12-02

First release.

### Added

- `exploderino` command with `explode`, `implode`, `verify` and `auto`. With no command, each
  path decides the action: documents are exploded and exploded directories are imploded.
- Support for Word, Excel, PowerPoint, Visio, OpenDocument, EPUB and XPS files, with the format
  detected from file content. Legacy OLE files (`.doc`, `.xls`, `.ppt` and others) can be
  exploded read-only with the `[ole]` extra.
- Reversible pretty-printing of XML parts, and exact round trips of unedited documents,
  including part order, compression methods, timestamps and the archive comment.
- `--recursive` to explode embedded documents in place.
- Detection of encrypted, DRM-protected, obfuscated and digitally signed content. Signed
  documents keep a valid signature through an unedited round trip.
- Protection against hostile input: path traversal, decompression bombs, name collisions, XML
  entity attacks, symbolic links, special files and crafted manifests, and a `--max-size` limit
  on how much a document may unpack to.
- `--json` output and a typed Python API: `explode`, `implode`, `verify`, `read_manifest` and
  `DEFAULT_MAX_SIZE`.
- Docker image, built from `uv.lock`, that runs as a non-root user.
- Makefile with help, run, Docker, SBOM and development targets.
- CycloneDX SBOM of the runtime dependencies, also shipped in the Docker image, and SPDX and
  CycloneDX SBOMs of the whole image.
- A release workflow, started by pushing a version tag, that publishes a Docker image for
  linux/amd64 and linux/arm64 at `ghcr.io/chickenworks/exploderino` with an SBOM and build
  provenance, publishes the package on PyPI once the repository is public, and creates the
  GitHub release.

[Unreleased]: https://github.com/ChickenWorks/exploderino/compare/v1.0.2...HEAD
[1.0.2]: https://github.com/ChickenWorks/exploderino/compare/v1.0.1...v1.0.2
[1.0.1]: https://github.com/ChickenWorks/exploderino/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/ChickenWorks/exploderino/releases/tag/v1.0.0
