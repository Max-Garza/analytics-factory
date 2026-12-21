"""Decide which source documents have changed since someone last reviewed them.

Pure functions only. A document is known by a fingerprint of its content, recorded per entry
when a person has reviewed it.
"""

import difflib
import hashlib
import io
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from registry import Registry
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

REVIEWED_FILE = "reviewed.yml"
_HEADER = (
    "# Written by analytics-platform/scripts/source_documents.py record. Do not edit.\n"
    "# yamllint disable rule:line-length\n"
)
_HEX = frozenset("0123456789abcdef")


@dataclass(frozen=True)
class Change:
    """One document that awaits review.

    ``kind`` is ``new``, ``changed`` or ``removed``.
    """

    path: str
    kind: str


def listings(registry: Registry) -> dict[str, tuple[str, ...]]:
    """Return what each entry lists, keyed by owner: ``domains/<slug>`` or ``tasks/<slug>``."""
    owners = {f"domains/{slug}": item.source_documents for slug, item in registry.domains.items()}
    owners |= {f"tasks/{slug}": item.source_documents for slug, item in registry.tasks.items()}
    return owners


def record_path(owner: str) -> str:
    """Return where an owner's review record is kept: beside its documentation."""
    return f"{owner}/{REVIEWED_FILE}"


def is_under(path: str, folders: Collection[str]) -> bool:
    """Say whether a path is one of some paths, or inside one of them."""
    return any(path == folder or path.startswith(f"{folder}/") for folder in folders)


def listed_files(paths: Collection[str], listed: Sequence[str]) -> list[str]:
    """Return the files an entry's list stands for.

    Args:
        paths: Every file in the repository.
        listed: Listed files and folders.

    Returns:
        The listed files and every file under a listed folder, sorted.
    """
    return sorted(path for path in paths if is_under(path, listed))


def normalize(content: bytes) -> bytes:
    """Give text LF line endings, so a Windows checkout matches. Binary content is kept."""
    return content if b"\0" in content else content.replace(b"\r\n", b"\n")


def fingerprint(content: bytes) -> str:
    """Return the id git would give this content, with LF line endings.

    Matching git means the reviewed version can later be read back from the repository.
    """
    data = normalize(content)
    return hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()


def compare(current: Mapping[str, str], reviewed: Mapping[str, str]) -> list[Change]:
    """Compare documents as they are now with what was reviewed.

    Args:
        current: Fingerprint of each listed file.
        reviewed: Fingerprint recorded for each file at its last review.

    Returns:
        The documents that differ, sorted by path.
    """
    changes = []
    for path in sorted({*current, *reviewed}):
        if path not in reviewed:
            changes.append(Change(path, "new"))
        elif path not in current:
            changes.append(Change(path, "removed"))
        elif current[path] != reviewed[path]:
            changes.append(Change(path, "changed"))
    return changes


def parse_record(path: str, text: str) -> tuple[dict[str, str], list[str]]:
    """Read one review record.

    Args:
        path: Where it is, for messages.
        text: Its content.

    Returns:
        Fingerprint by document path, and the problems found. A record with problems is empty.
    """
    try:
        data = YAML(typ="safe", pure=True).load(text)
    except YAMLError as error:
        return {}, [f"{path}: invalid YAML: {' '.join(str(error).split())}"]
    if not isinstance(data, dict) or not all(
        isinstance(key, str) and isinstance(value, str) and len(value) == 40 and set(value) <= _HEX
        for key, value in data.items()
    ):
        return {}, [f"{path}: must map document paths to fingerprints"]
    return data, []


def render_record(reviewed: Mapping[str, str]) -> str:
    """Build a review record's content."""
    yaml = YAML(typ="safe", pure=True)
    yaml.default_flow_style = False
    yaml.width = 4096
    output = io.StringIO()
    yaml.dump(dict(sorted(reviewed.items())), output)
    return _HEADER + output.getvalue()


def unified_diff(path: str, before: str, after: str) -> str:
    """Show how a document's text differs from the version reviewed."""
    lines = difflib.unified_diff(
        before.splitlines(), after.splitlines(), f"reviewed/{path}", path, lineterm=""
    )
    return "\n".join(lines)
