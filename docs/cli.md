# Command reference

```
exploderino [--json] [--version] [{explode,implode,verify,auto}] ...
```

`--json` and `--version` are global options and go before everything else. `exploderino
--help`, and `--help` after any command, print the options.

- [Default: detect what to do](#default-detect-what-to-do)
- [`explode`](#explode)
- [`implode`](#implode)
- [`verify`](#verify)
- [Output, JSON and exit codes](#output-json-and-exit-codes)

## Default: detect what to do

```
exploderino [-o OUTPUT] [--no-pretty] [-r] [-f] [--max-size BYTES] PATH [PATH ...]
```

When the first argument isn't a command name, each path is handled by what it is (the same
as `exploderino auto …`):

| Path | Action |
|---|---|
| A file | Exploded, whatever its format |
| A directory containing `.exploderino.json` | Imploded |
| Any other directory | Error: not created by exploderino |

Documents and exploded directories can be mixed in one call. Each option applies to the
action that uses it: `-o` and `-f` to both, `--no-pretty`, `-r` and `--max-size` to explode.

```bash
exploderino report.docx deck.pptx                 # explode both
exploderino -f report.docx.exploded               # implode, overwriting report.docx
exploderino book.xlsx old.doc notes.odt.exploded  # mixed batch
```

Use the explicit commands below in scripts, when you want to be sure what happens. To explode
a file that is literally named like a command, write `exploderino auto explode`.

## `explode`

```
exploderino explode [-o OUTPUT] [--no-pretty] [-r] [-f] [--max-size BYTES] FILE [FILE ...]
```

| Option | Meaning |
|---|---|
| `FILE …` | Documents to unpack. Each goes to `<FILE>.exploded/` next to it. |
| `-o, --output DIR` | Output directory instead (single input only). |
| `--no-pretty` | Keep every part byte for byte as stored; don't indent XML. |
| `-r, --recursive` | Also explode embedded documents, up to 8 levels deep (see [Embedded documents](guide.md#embedded-documents---recursive)). |
| `-f, --force` | Replace an existing output directory, including anything you added to it. Only works on a directory with a valid exploderino manifest; any other non-empty directory is never deleted. |
| `--max-size BYTES` | Refuse documents that unpack to more than this in total, embedded documents and added indentation included. Default 2 GiB (2147483648). |

Explode works in a temporary directory next to the output and moves it into place only when
everything succeeded. A failure leaves no partial output (only the parent directories of `-o`,
if it had to create them), and a directory you asked it to replace with `--force` is untouched.

```bash
exploderino explode *.xlsx                     # batch: one .exploded directory per file
exploderino explode deck.pptx -o work/deck     # custom location
exploderino explode report.docx --force        # start again, discarding edits
exploderino explode report.docm --recursive    # include embedded workbooks
```

## `implode`

```
exploderino implode [-o OUTPUT] [-f] DIR [DIR ...]
```

| Option | Meaning |
|---|---|
| `DIR …` | Directories created by explode. |
| `-o, --output FILE` | Path of the rebuilt document (single input only). |
| `-f, --force` | Overwrite the output file if it exists. |

The default output is the directory name without `.exploded` (`deck.pptx.exploded` →
`deck.pptx`), which **is usually the original file**, so it needs `--force`. A directory with
any other name rebuilds to the original file name next to it (`work/deck` → `work/deck.pptx`).

The document is written to a temporary file and renamed into place, so a failed implode never
leaves a half-written document. A replaced file keeps its permissions; a new one gets the
usual permissions for your umask. Implode stops with an error if a pretty-printed or newly
added XML part is no longer well-formed, and it refuses symbolic links.

On stderr, implode reports `warning: … was deleted and is omitted` for parts you deleted and
`note: … added new part …` for files you added.

```bash
exploderino implode deck.pptx.exploded -o deck-v2.pptx
exploderino implode --force a.docx.exploded b.xlsx.exploded   # overwrites a.docx and b.xlsx
```

## `verify`

```
exploderino verify [--max-size BYTES] FILE [FILE ...]
```

Explodes each file (with `--recursive`) into a temporary directory, implodes it and compares
the result with the original: the parts and their order, the archive comment, each part's
compression method and timestamp, and each part's content. Binary parts must match byte for
byte. XML parts must have identical content (see [Round trips](how-it-works.md#round-trips)),
and in signed documents identical bytes. Your files are never modified.

Prints `OK` or `FAIL` with the differences. Useful as a sanity check before you build
automation on a new kind of document. Only works on ZIP-based files.

## Output, JSON and exit codes

Output paths go to stdout; warnings and notes go to stderr. With `--json`, stdout is a JSON
array with one object per input:

```bash
exploderino --json explode deck.pptx
```
```json
[
  {
    "source": "deck.pptx",
    "directory": "deck.pptx.exploded",
    "format": "zip",
    "entries": 48,
    "pretty_printed": 35,
    "nested": [],
    "encrypted": [],
    "signed": false,
    "warnings": []
  }
]
```

| Command | Fields |
|---|---|
| explode | `source`, `directory`, `format`, `entries`, `pretty_printed`, `nested`, `encrypted`, `signed`, `warnings` (see [`ExplodeResult`](python-api.md#explode-and-implode-results)) |
| implode | `directory`, `output`, `entries`, `added`, `missing` |
| verify | `file`, `ok`, `differences` |
| default / auto | The explode or implode fields, plus `action` (`"explode"` or `"implode"`) |
| any failed input | `input`, `error`; the remaining inputs are still processed |

Paths are reported as given, except that implode reports `directory`, and `output` when `-o`
isn't given, as absolute paths.

| Exit code | Meaning |
|---|---|
| `0` | Every input succeeded (and, for `verify`, round-tripped cleanly) |
| `1` | At least one input failed, or `verify` found differences |
| `2` | Invalid command-line usage |
