"""Save app files. Nothing here needs a running app."""

from pathlib import Path

import pandas as pd


class SaveError(RuntimeError):
    """Raised when an app must not save; the message is shown to the user."""


class FileChangedError(SaveError):
    """Raised when a file is no longer what the app loaded, so saving would lose work."""


def read_text(path: Path) -> str:
    """Return a file's content, or nothing if it does not exist."""
    return path.read_bytes().decode("utf-8") if path.is_file() else ""


def save_csv(path: Path, frame: pd.DataFrame, loaded: str) -> str:
    """Replace a CSV file in one step, unless it changed since it was loaded.

    Args:
        path: File to write.
        frame: New content, written without its index.
        loaded: What ``read_text`` returned when the app loaded the file.

    Returns:
        The new content, to pass as ``loaded`` next time.

    Raises:
        FileChangedError: If the file changed. Nothing is written.
        OSError: If the file cannot be written. The old content is kept.
    """
    if read_text(path) != loaded:
        raise FileChangedError(
            f"{path.name} changed after it was loaded. Nothing was saved: "
            "reload the page and make the edits again."
        )
    text = frame.to_csv(index=False, lineterminator="\n")
    draft = path.with_name(f"{path.name}.tmp")
    try:
        draft.write_bytes(text.encode("utf-8"))
        draft.replace(path)
    finally:
        draft.unlink(missing_ok=True)
    return text
