# Using the Makefile

The `Makefile` in a checkout runs exploderino for you, in the Docker image or with uv, and
wraps the image, SBOM and development tasks. Run `make` or `make help` to list every target,
variable and example.

You need GNU Make (on macOS it comes with the Xcode Command Line Tools), plus Docker for the
default `RUNNER=docker` or [uv](https://docs.astral.sh/uv/) for `RUNNER=local` and the
development targets. Any Docker-compatible engine works, such as Docker Desktop or Rancher
Desktop. Run the targets from the root of a checkout.

## Running exploderino

Each command has a target, and each option a variable:

| Target | Runs | Needs | Also takes |
|---|---|---|---|
| `explode` | `exploderino explode` | `FILE` | `OUT` `FORCE` `RECURSIVE` `NO_PRETTY` `MAX_SIZE` `JSON` |
| `implode` | `exploderino implode` | `DIR` | `OUT` `FORCE` `JSON` |
| `verify` | `exploderino verify` | `FILE` | `MAX_SIZE` `JSON` |
| `auto` | `exploderino auto` | `PATHS` | The same as `explode` |
| `run` | `exploderino` with your arguments | `ARGS` | |
| `version` | `exploderino --version` | | |

| Variable | Meaning |
|---|---|
| `FILE`, `DIR`, `PATHS` | One or more paths. Quote several: `FILE='a.docx b.xlsx'` |
| `OUT=path` | `-o`: output directory (explode) or file (implode); single input only |
| `FORCE=1` | `-f`: replace existing output |
| `RECURSIVE=1` | `-r`: also explode embedded documents |
| `NO_PRETTY=1` | `--no-pretty`: keep XML parts byte for byte |
| `MAX_SIZE=bytes` | `--max-size`: limit on the total unpacked size |
| `JSON=1` | `--json`: machine-readable results |

`FORCE`, `RECURSIVE`, `NO_PRETTY` and `JSON` are on for any value except empty, `0`, `no`,
`false` and `off`. A target stops with an error if a required variable is missing.

```bash
make explode FILE=deck.pptx                         # -> deck.pptx.exploded/
make explode FILE='a.docx b.xlsx' RECURSIVE=1       # several files, embedded documents too
make explode FILE=deck.pptx OUT=work/deck FORCE=1   # custom location, replacing it
make implode DIR=deck.pptx.exploded OUT=deck-edited.pptx
make implode DIR=deck.pptx.exploded FORCE=1         # overwrites deck.pptx
make verify FILE=deck.pptx JSON=1
make auto PATHS='new.docx old.odt.exploded'         # explode or implode each, by what it is
make run ARGS='explode --help'                      # anything the CLI accepts
make -n explode FILE=deck.pptx                      # print the command without running it
```

Paths in `FILE`, `DIR` and `PATHS` are split at spaces, so a file name with spaces needs a
second layer of quotes: `FILE='"my deck.pptx"'`. `OUT` is quoted for you, so it doesn't.

## Docker or local

`RUNNER` chooses how exploderino runs:

- **`RUNNER=docker`** (the default) runs the `exploderino` image, building it from the checkout
  first if it doesn't exist; `IMAGE=name` uses another. Only the `MOUNT` directory is visible
  inside the container. It defaults to the current directory, so **paths must be relative to
  `MOUNT`**: an absolute path or `../` reaches nothing. `MOUNT` may be relative or start with
  `~`, and must exist. Files the container writes belong to you.
- **`RUNNER=local`** runs `uv run --extra ole exploderino` from the checkout, with no Docker
  needed, and paths can be anywhere.

```bash
make explode FILE=report.docx MOUNT=~/Documents           # ~/Documents/report.docx, in Docker
make explode FILE=~/Documents/report.docx RUNNER=local    # the same, without Docker
```

## Other targets

| Target | Does |
|---|---|
| `build` | Build the Docker image, labelled with the version from `pyproject.toml` |
| `rebuild` | Rebuild it from scratch, pulling fresh base images |
| `shell` | Open a shell in the container, with `MOUNT` at `/work` |
| `docker-clean` | Remove the image |
| `sbom`, `sbom-show`, `sbom-image` | Write, print and scan SBOMs; see [SBOM](sbom.md) |
| `sync` | Create or update `.venv` with the dev dependencies |
| `test`, `test-oldest` | Run the tests, or run them on Python 3.9 |
| `lint`, `format`, `format-check` | Lint, format, or check formatting with ruff |
| `check` | `lint`, `format-check` and `test` |
| `smoke` | Round-trip a generated `.docx` through the current `RUNNER` |
| `clean` | Remove caches and build output; never touches `*.exploded` directories |
