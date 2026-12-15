"""Publish a complete HTML file without replacing another report."""

import os
from pathlib import Path
from tempfile import NamedTemporaryFile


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
