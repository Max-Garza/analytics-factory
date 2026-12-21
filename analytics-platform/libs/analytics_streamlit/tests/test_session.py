"""Tests that apps load once and write only on save, run without a browser."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

# Streamlit compiles on its first run after installing, which takes a while.
TIMEOUT = 60


def app(folder: str) -> None:
    """An app that records each load and each save in a folder."""
    from pathlib import Path

    import pandas as pd
    import streamlit as st
    from analytics_streamlit.session import bulk_editor, load_once
    from analytics_streamlit.storage import FileChangedError

    log = Path(folder) / "log"

    def note(line: str) -> None:
        with log.open("a", encoding="utf-8") as file:
            file.write(f"{line}\n")

    def load() -> pd.DataFrame:
        note("load")
        return pd.DataFrame({"a": ["x"]})

    def save(edited: pd.DataFrame) -> str:
        if (Path(folder) / "conflict").exists():
            raise FileChangedError("changed underneath")
        note("save")
        return "Saved."

    st.selectbox("Filter", ["one", "two"])
    bulk_editor(load_once("rows", load), key="rows-form", save=save)


def run(folder: Path) -> AppTest:
    """Start the app over a folder."""
    return AppTest.from_function(app, args=(str(folder),), default_timeout=TIMEOUT).run()


def lines(folder: Path) -> list[str]:
    """What the app did so far."""
    return (folder / "log").read_text(encoding="utf-8").split()


def test_interaction_does_not_reload_or_save(tmp_path: Path) -> None:
    """Changing a filter reuses the data and writes nothing."""
    at = run(tmp_path)

    at.selectbox[0].select("two").run()

    assert lines(tmp_path) == ["load"]
    assert not at.exception


def test_save_button_writes_once_and_confirms(tmp_path: Path) -> None:
    """The message survives the redraw, and goes on the next run."""
    at = run(tmp_path)

    at.button[0].click().run()

    assert lines(tmp_path) == ["load", "save"]
    assert [item.value for item in at.success] == ["Saved."]
    assert not at.run().success


def test_refused_save_is_explained(tmp_path: Path) -> None:
    """Nothing is claimed to be saved."""
    (tmp_path / "conflict").touch()
    at = run(tmp_path)

    at.button[0].click().run()

    assert [item.value for item in at.error] == ["changed underneath"]
    assert not at.success


def test_a_new_session_loads_again(tmp_path: Path) -> None:
    """Reloading the page shows new data."""
    run(tmp_path)
    run(tmp_path)

    assert lines(tmp_path) == ["load", "load"]
