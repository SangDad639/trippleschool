"""File names that come from a page or a project file, and must stay inside one folder."""
from pathlib import Path


def inside(base, rel):
    """The resolved file base/rel, or None when the name leads out of base.

    Names of drives, streams and other computers are refused as text: on Windows only looking at \\\\server\\share
    already signs in there with this user's name.
    """
    rel = str(rel).replace("\\", "/")
    if rel.startswith("/") or "//" in rel or ":" in rel or "\0" in rel:
        return None
    base = Path(base).resolve()
    path = (base / rel).resolve()
    return path if path.is_relative_to(base) else None
