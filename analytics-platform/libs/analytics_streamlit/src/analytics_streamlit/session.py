"""The two rules every app follows: load once per session, and save in bulk."""

from collections.abc import Callable

import pandas as pd
import streamlit as st

from analytics_streamlit.storage import SaveError


def load_once[Loaded](key: str, load: Callable[[], Loaded]) -> Loaded:
    """Load something the first time a session asks and keep it in memory.

    Not ``st.cache_data``, which every session shares: reloading the page must show new data.

    Args:
        key: Name of the value within the session.
        load: Reads it. A failure is not kept, so the next run tries again.

    Returns:
        The loaded value.
    """
    if key not in st.session_state:
        st.session_state[key] = load()
    return st.session_state[key]


def bulk_editor(
    frame: pd.DataFrame,
    *,
    key: str,
    save: Callable[[pd.DataFrame], str],
    **options: object,
) -> None:
    """Show an editable table that writes only when its Save button is pressed.

    Args:
        frame: Rows to edit. Pass what was last saved, so the table restarts from it.
        key: Name of the form within the session.
        save: Writes the edited rows and returns a message saying so. A ``SaveError`` or
            ``OSError`` it raises is shown instead.
        **options: Passed to ``st.data_editor``.
    """
    message_key = f"{key}-saved"
    if message := st.session_state.pop(message_key, None):
        st.success(message)
    with st.form(key):
        edited = st.data_editor(frame, key=f"{key}-editor", hide_index=True, **options)
        submitted = st.form_submit_button("Save")
    if not submitted:
        return
    try:
        st.session_state[message_key] = save(edited)
    except (SaveError, OSError) as error:
        st.error(str(error))
        return
    # Draw the table from the saved rows now; otherwise the next edits would be discarded.
    st.rerun()
