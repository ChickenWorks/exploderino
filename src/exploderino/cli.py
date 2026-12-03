"""Command-line interface: exploderino [explode|implode|verify|auto] ...

Without a command, each path is handled by what it is: a document is exploded, and a
directory created by explode is imploded.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

from . import __version__
from .core import (
    DEFAULT_MAX_SIZE,
    MANIFEST_NAME,
    ExplodeResult,
    ExploderinoError,
    ImplodeResult,
    explode,
    implode,
    verify,
)

COMMANDS = ("explode", "implode", "verify", "auto")
GLOBAL_OPTIONS = ("--json", "--version", "-h", "--help")


def _size(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid number of bytes: {text!r}") from None
    if value <= 0:
        raise argparse.ArgumentTypeError("must be a positive number of bytes")
    return value


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="exploderino",
        description="Turn Office, OpenDocument, EPUB and XPS documents into directories of readable "
        "XML, and back again. Without a command, documents are exploded and exploded directories "
        "imploded.",
        # Abbreviations like --js would stop the default command from being inserted
        allow_abbrev=False,
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--json", action="store_true", help="print machine-readable results")
    sub = parser.add_subparsers(dest="command", required=True)
    size_help = "max total inflated bytes (default: 2 GiB)"

    p = sub.add_parser("explode", help="unpack documents into directories")
    p.add_argument("files", nargs="+", type=Path, help="documents to explode")
    p.add_argument("-o", "--output", type=Path, help="output directory (single input only)")
    p.add_argument("--no-pretty", action="store_true", help="keep XML parts byte-for-byte as stored")
    p.add_argument("-r", "--recursive", action="store_true", help="also explode embedded documents")
    p.add_argument("-f", "--force", action="store_true", help="replace an existing exploded directory")
    p.add_argument("--max-size", type=_size, default=DEFAULT_MAX_SIZE, help=size_help)

    p = sub.add_parser("implode", help="rebuild documents from exploded directories")
    p.add_argument("dirs", nargs="+", type=Path, help="directories created by explode")
    p.add_argument("-o", "--output", type=Path, help="output file (single input only)")
    p.add_argument("-f", "--force", action="store_true", help="overwrite an existing output file")

    p = sub.add_parser("verify", help="check that explode -> implode round-trips without changes")
    p.add_argument("files", nargs="+", type=Path, help="ZIP-based documents to check")
    p.add_argument("--max-size", type=_size, default=DEFAULT_MAX_SIZE, help=size_help)

    p = sub.add_parser(
        "auto",
        help="explode documents and implode exploded directories (the default when no command is given)",
    )
    p.add_argument("paths", nargs="+", type=Path, help="documents and/or directories created by explode")
    p.add_argument("-o", "--output", type=Path, help="output directory or file (single input only)")
    p.add_argument("--no-pretty", action="store_true", help="explode: keep XML parts byte-for-byte as stored")
    p.add_argument("-r", "--recursive", action="store_true", help="explode: also explode embedded documents")
    p.add_argument("-f", "--force", action="store_true", help="replace an existing output directory or file")
    p.add_argument("--max-size", type=_size, default=DEFAULT_MAX_SIZE, help=f"explode: {size_help}")
    return parser


def _with_default_command(argv: list[str]) -> list[str]:
    """Insert "auto" after the global options unless a command is given."""
    for i, arg in enumerate(argv):
        if arg not in GLOBAL_OPTIONS:
            return argv if arg in COMMANDS else [*argv[:i], "auto", *argv[i:]]
    return argv


def _action(command: str, path: Path) -> str:
    """The action for one input: explicit, or (for auto) decided by what the path is."""
    if command != "auto":
        return command
    if path.is_dir():
        if not (path / MANIFEST_NAME).is_file():
            raise ExploderinoError(f"{path}: directory was not created by exploderino (no {MANIFEST_NAME})")
        return "implode"
    return "explode"


def _jsonable(result: ExplodeResult | ImplodeResult) -> dict[str, Any]:
    return {k: str(v) if isinstance(v, Path) else v for k, v in asdict(result).items()}


def _run(action: str, item: Path, args: argparse.Namespace) -> tuple[str, dict[str, Any], bool]:
    """Run one action on one input; return its text output, its JSON result and success."""
    if action == "explode":
        exploded = explode(
            item,
            args.output,
            pretty=not args.no_pretty,
            recursive=args.recursive,
            force=args.force,
            max_size=args.max_size,
        )
        for warning in exploded.warnings:
            print(f"warning: {item}: {warning}", file=sys.stderr)
        return str(exploded.directory), _jsonable(exploded), True
    if action == "implode":
        imploded = implode(item, args.output, force=args.force)
        for name in imploded.missing:
            print(f"warning: {item}: {name} was deleted and is omitted", file=sys.stderr)
        for name in imploded.added:
            print(f"note: {item}: added new part {name}", file=sys.stderr)
        return str(imploded.output), _jsonable(imploded), True
    diffs = verify(item, max_size=args.max_size)
    lines = [f"{'FAIL' if diffs else 'OK  '} {item}", *(f"     {d}" for d in diffs)]
    return "\n".join(lines), {"file": str(item), "ok": not diffs, "differences": diffs}, not diffs


def _error_message(item: Path, exc: BaseException) -> str:
    """The exception's message, starting with the input it concerns."""
    message = str(exc)
    if message.startswith((f"{item}:", f"{os.path.abspath(item)}:")):
        return message
    return f"{item}: {message}"


def _tolerant_output() -> None:
    """Escape characters the console can't encode (e.g. Windows code pages) instead of failing."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="backslashreplace")


def main(argv: list[str] | None = None) -> int:
    """Run the command line; return the exit status (0 ok, 1 an input failed, 2 usage error)."""
    argv = sys.argv[1:] if argv is None else argv
    parser = _build_parser()
    args = parser.parse_args(_with_default_command(argv))
    inputs: list[Path] = getattr(args, {"implode": "dirs", "auto": "paths"}.get(args.command, "files"))
    if getattr(args, "output", None) and len(inputs) > 1:
        parser.print_usage(sys.stderr)
        print("exploderino: error: -o/--output only works with a single input", file=sys.stderr)
        return 2
    _tolerant_output()

    status = 0
    results: list[dict[str, Any]] = []
    for item in inputs:
        try:
            action = _action(args.command, item)
            output, result, ok = _run(action, item, args)
        except (ExploderinoError, OSError) as exc:
            message = _error_message(item, exc)
        except Exception as exc:  # keep going: one bad input must not end a batch
            message = f"{item}: unexpected {type(exc).__name__}: {exc}"
        else:
            if args.command == "auto":
                result = {"action": action, **result}
            results.append(result)
            if not ok:
                status = 1
            if not args.json:
                print(output)
            continue
        print(f"error: {message}", file=sys.stderr)
        results.append({"input": str(item), "error": message})
        status = 1

    if args.json:
        print(json.dumps(results, indent=2))
    return status
