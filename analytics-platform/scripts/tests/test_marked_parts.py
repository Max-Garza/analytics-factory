"""Tests for removing the marked parts of shared files."""

import pytest
from marked_parts import without_marked_parts


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("a\n# tasks:begin\nb\n# tasks:end\nc\n", "a\nc\n"),
        ("a\n  # tasks:begin\n  b\n  # tasks:end\n", "a\n"),
        ("a\n<!-- tasks:begin -->\nb\n\n<!-- tasks:end -->\nc\n", "a\nc\n"),
        ("# tasks:begin\na\n# tasks:end\nb\n# tasks:begin\nc\n# tasks:end", "b\n"),
        ("no markers\n", "no markers\n"),
        ("says # tasks:begin in passing\n", "says # tasks:begin in passing\n"),
        ("", ""),
    ],
)
def test_marked_parts_go_and_the_rest_stays(text: str, expected: str) -> None:
    """Either comment style counts, but only when it has the line to itself."""
    assert without_marked_parts(text) == expected


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("a\n# tasks:begin\nb\n", "line 2: tasks:begin is never ended"),
        ("a\n# tasks:end\n", "line 2: tasks:end without"),
        ("# tasks:begin\n# tasks:begin\n# tasks:end\n", "line 2: tasks:begin inside"),
    ],
)
def test_unbalanced_markers_are_an_error(text: str, reason: str) -> None:
    """Guessing what was meant could delete too much."""
    with pytest.raises(ValueError, match=reason):
        without_marked_parts(text)
