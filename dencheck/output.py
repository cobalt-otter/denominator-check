"""Publish complete HTML, JSON or group CSV files without replacing another file."""

import csv
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


_GROUPS_HEADER = ("group", "kind", "before_n", "before_d", "after_n", "after_d", "effect")


def _csv_group_text(value):
    text = str(value)
    bare = text.lstrip()
    if bare and bare[0] in "=+-@":
        return text[:len(text) - len(bare)] + "'" + bare
    return text


def write_report(destination: Path, html: str) -> None:
    """Stage privately next to the destination. Keep the final name exclusive."""
    # Inspect the entry itself, including dangling Windows symlinks.
    try:
        destination.lstat()
    except FileNotFoundError:
        pass
    else:
        raise FileExistsError

    staged = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", delete=False,
                                dir=destination.parent, prefix=".dencheck-",
                                suffix=".part") as stream:
            staged = Path(stream.name)
            stream.write(html)
            stream.flush()
            os.fsync(stream.fileno())

        # Both operations fail if a competing writer claimed the name.
        # POSIX rename would replace that file, so publish with a hard link.
        if os.name == "nt":
            os.rename(staged, destination)
            staged = None
        else:
            os.link(staged, destination)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


def write_json(destination: Path, result) -> None:
    """Write the full result as UTF-8 JSON with exclusive atomic publication."""
    if destination.suffix.lower() != ".json":
        raise ValueError("JSON destination requires a .json suffix")

    try:
        destination.lstat()
    except FileNotFoundError:
        pass
    else:
        raise FileExistsError

    staged = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                delete=False, dir=destination.parent,
                                prefix=".dencheck-", suffix=".part") as stream:
            staged = Path(stream.name)
            json.dump(result, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())

        if os.name == "nt":
            os.rename(staged, destination)
            staged = None
        else:
            os.link(staged, destination)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


def write_groups(destination: Path, groups) -> None:
    """Write group effects as UTF-8 BOM CSV with exclusive atomic publication."""
    if destination.suffix.lower() != ".csv":
        raise ValueError("groups CSV destination requires a .csv suffix")

    try:
        destination.lstat()
    except FileNotFoundError:
        pass
    else:
        raise FileExistsError

    staged = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8-sig", newline="",
                                delete=False, dir=destination.parent,
                                prefix=".dencheck-", suffix=".part") as stream:
            staged = Path(stream.name)
            writer = csv.writer(stream, lineterminator="\r\n")
            writer.writerow(_GROUPS_HEADER)
            for row in groups:
                before = row["before"]
                after = row["after"]
                writer.writerow((
                    _csv_group_text(row["key"]),
                    row["kind"],
                    "" if before is None else before[0],
                    "" if before is None else before[1],
                    "" if after is None else after[0],
                    "" if after is None else after[1],
                    row["effect"],
                ))
            stream.flush()
            os.fsync(stream.fileno())

        if os.name == "nt":
            os.rename(staged, destination)
            staged = None
        else:
            os.link(staged, destination)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)