"""Tests for the Cube client, against a stand-in server."""

import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from analytics_data.cube import CubeError, load, server_url


class Reply(BaseHTTPRequestHandler):
    """Answer by the query: an error, a failure or rows."""

    def do_GET(self) -> None:  # noqa: N802
        """Send the reply the query asks for."""
        status, body = 200, b'{"data": [{"a": "1"}]}'
        if "broken" in self.path:
            status, body = 400, b'{"error": "no such member"}'
        elif "refused" in self.path:
            body = b'{"error": "not allowed"}'
        self.send_response(status)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        """Stay quiet."""


@pytest.fixture
def url() -> Iterator[str]:
    """A local server for one test."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), Reply)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def test_rows_are_returned(url: str) -> None:
    """The data of the reply."""
    assert load(url, {"measures": ["x"]}) == [{"a": "1"}]


@pytest.mark.parametrize(("query", "message"), [("broken", "no such member"), ("refused", "allow")])
def test_an_error_reply_keeps_cubes_message(url: str, query: str, message: str) -> None:
    """Whether it comes with an error status or not."""
    with pytest.raises(CubeError, match=message):
        load(url, {"measures": [query]})


def test_unreachable_server_is_reported() -> None:
    """Nothing listens on port 1."""
    with pytest.raises(CubeError, match="cannot reach Cube"):
        load("http://127.0.0.1:1", {})


def test_address_can_be_redirected() -> None:
    """The default is where the pipeline serves."""
    assert server_url({"ANALYTICS_CUBE_URL": "http://elsewhere"}) == "http://elsewhere"
    assert server_url({}) == "http://127.0.0.1:4000"
