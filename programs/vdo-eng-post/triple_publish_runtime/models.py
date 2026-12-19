"""Schedule parser extracted unchanged from Triple Bot models.py."""
from __future__ import annotations

from datetime import datetime


_SCHEDULE_AT_FORMATS = ("%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S")


def parse_schedule_at(value: str) -> datetime | None:
    """Parse the form's ``datetime-local`` string into a naive local datetime, or None
    when it's blank/malformed. Used to VALIDATE the SCHEDULE mode at the boundary and to
    split the value into date + time for the TikTok schedule pickers."""
    text = (value or "").strip()
    for fmt in _SCHEDULE_AT_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None
