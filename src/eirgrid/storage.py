"""Write a new file, and leave an existing one alone.

Downloaded workbooks and the bronze copies are raw. I never replace them.
Silver and gold are derived tables, so a later run may rebuild those.
"""

from __future__ import annotations

import os
from pathlib import Path


def write_bytes_new(path: Path, body: bytes) -> bool:
    """Save body at path. If path already exists I leave those bytes as they are."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        return False
    temporary = path.parent / f".{path.name}.{os.getpid()}.partial"
    temporary.write_bytes(body)
    try:
        os.link(temporary, path)
    except FileExistsError:
        return False
    finally:
        temporary.unlink(missing_ok=True)
    return True


def write_text_new(path: Path, text: str) -> bool:
    return write_bytes_new(path, text.encode("utf-8"))
