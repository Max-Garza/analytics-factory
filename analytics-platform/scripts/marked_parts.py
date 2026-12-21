"""Remove the parts of shared files that only serve the task folders.

Such a part sits between two comments that each have a line to themselves, ``tasks:begin`` and
``tasks:end``, after ``#`` or inside an HTML comment. Pure functions only.
"""

import re

_MARKER = re.compile(r"\s*(?:#\s*tasks:(begin|end)|<!--\s*tasks:(begin|end)\s*-->)\s*")


def without_marked_parts(text: str) -> str:
    """Return the text without its marked parts and their markers.

    Args:
        text: Content of one file.

    Raises:
        ValueError: If a part is not closed, not opened or inside another, naming the line.
    """
    kept = []
    opened = None
    for number, line in enumerate(text.splitlines(keepends=True), start=1):
        match = _MARKER.fullmatch(line)
        marker = match and (match[1] or match[2])
        if marker == "begin":
            if opened:
                raise ValueError(f"line {number}: tasks:begin inside the part begun on {opened}")
            opened = number
        elif marker == "end":
            if not opened:
                raise ValueError(f"line {number}: tasks:end without a tasks:begin")
            opened = None
        elif not opened:
            kept.append(line)
    if opened:
        raise ValueError(f"line {opened}: tasks:begin is never ended")
    return "".join(kept)
