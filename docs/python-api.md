# Python API

```python
from exploderino import explode, implode, verify, read_manifest, ExploderinoError
```

## Functions

| Function | Returns |
|---|---|
| `explode(source, out_dir=None, *, pretty=True, recursive=False, force=False, max_size=DEFAULT_MAX_SIZE)` | `ExplodeResult` |
| `implode(directory, output=None, *, force=False)` | `ImplodeResult` |
| `verify(source, *, recursive=True, max_size=DEFAULT_MAX_SIZE)` | `list[str]` of differences; empty means a clean round trip |
| `read_manifest(directory)` | The validated manifest as a `dict` |

Each function behaves like its [command](cli.md). Paths can be `str` or `pathlib.Path`.
`DEFAULT_MAX_SIZE` is 2 GiB (`2 * 1024**3` bytes). The package is typed (it ships `py.typed`).

## Errors

A problem with the input raises `ExploderinoError` with a message fit to show a user; a
file-system problem, such as a missing permission, raises `OSError`.

## Explode and implode results

| `ExplodeResult` field | Meaning |
|---|---|
| `source`, `directory` | Input file and output directory (`Path`) |
| `format` | `"zip"` or `"ole"` |
| `entries` | Number of top-level parts |
| `pretty_printed` | XML parts indented, including embedded documents |
| `nested` | Embedded documents exploded (with `recursive=True`) |
| `encrypted` | Parts encrypted by the format; embedded documents' parts are prefixed with their path |
| `signed` | The document, or an embedded one, has digital signature parts |
| `warnings` | Non-fatal issues: malformed XML, protection, signatures, kept embedded documents |

| `ImplodeResult` field | Meaning |
|---|---|
| `directory`, `output` | Input directory and the document written (`Path`) |
| `entries` | Number of parts packed |
| `added`, `missing` | New parts that were packed; original parts that were deleted |

## Other names

The package also exports `ExplodeResult`, `ImplodeResult`, `DEFAULT_MAX_SIZE` and
`MANIFEST_NAME` (`".exploderino.json"`), and `exploderino.__version__` is the installed
version.

## Example

Replace a year in every slide of a folder of decks, writing each result to a new file:

```python
from pathlib import Path
from exploderino import explode, implode, ExploderinoError

for deck in Path("decks").glob("*.pptx"):
    try:
        res = explode(deck, force=True)
        if res.encrypted:
            print(f"skipped {deck}: password-protected")
            continue
        for slide in (res.directory / "ppt" / "slides").glob("slide*.xml"):
            slide.write_text(slide.read_text(encoding="utf-8").replace("2025", "2026"), encoding="utf-8")
        implode(res.directory, deck.with_name(deck.stem + "-2026.pptx"), force=True)
    except (ExploderinoError, OSError) as exc:
        print(f"skipped {deck}: {exc}")
```
