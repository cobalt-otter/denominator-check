"""Command-line interface for dencheck."""

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__
from .core import InputError, compare
from .display import text_report
from .report import render


def _parser():
    parser = argparse.ArgumentParser(
        prog="dencheck",
        description="Explain a rate change from two CSV summaries and a JSON contract.",
        epilog="Exit codes: 0 comparable, 1 review, 2 invalid input or I/O error.",
        allow_abbrev=False,
    )
    parser.add_argument("before", type=Path, metavar="BEFORE.csv")
    parser.add_argument("after", type=Path, metavar="AFTER.csv")
    parser.add_argument("--contract", type=Path, required=True, metavar="FILE.json")
    parser.add_argument("--html", type=Path, metavar="FILE.html",
                        help="also create a new local HTML report (no overwrite)")
    parser.add_argument("--format", choices=["text", "json"], default="text",
                        help="stdout format (default: text)")
    parser.add_argument("--lang", choices=["en", "zh"], default="en",
                        help="language for text and HTML (default: en)")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def _private_file(path, flags):
    return os.open(path, flags, 0o600)


def _write_report(destination, html):
    # Windows can follow a dangling final symlink even with mode "x".
    # Inspect the entry itself, then keep exclusive creation for new files.
    try:
        destination.lstat()
    except FileNotFoundError:
        pass
    else:
        raise FileExistsError
    with open(destination, "x", encoding="utf-8", opener=_private_file) as file:
        file.write(html)


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")

    args = _parser().parse_args(argv)
    operation = "read the CSV files or contract"
    try:
        if args.html and args.html.suffix.lower() not in {".html", ".htm"}:
            raise InputError("--html requires a .html or .htm extension.")
        result = compare(args.before, args.after, args.contract)
        if args.format == "json":
            output = json.dumps(result, ensure_ascii=False, indent=2)
        else:
            output = text_report(result, args.lang)
        if args.html:
            operation = "create the HTML report"
            _write_report(args.html, render(result, args.lang))
        operation = "write standard output"
        print(output, flush=True)
    except InputError as exc:
        print(f"dencheck: {exc}", file=sys.stderr)
        return 2
    except UnicodeError:
        print("dencheck: check that the CSV files and contract use valid UTF-8.", file=sys.stderr)
        return 2
    except FileExistsError:
        print("dencheck: HTML destination already exists. Choose a new name.", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"dencheck: cannot {operation} ({exc.strerror or 'I/O error'}).", file=sys.stderr)
        return 2
    return 1 if result["status"] == "review" else 0


if __name__ == "__main__":
    sys.exit(main())
