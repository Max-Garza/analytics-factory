"""Query Cube, the semantic layer that defines the business metrics."""

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping

DEFAULT_PORT = 4000
URL_VARIABLE = "ANALYTICS_CUBE_URL"
QUERY_SECONDS = 120


class CubeError(RuntimeError):
    """Raised when Cube cannot run or cannot answer."""


def server_url(environment: Mapping[str, str] = os.environ) -> str:
    """Return Cube's base URL: ``ANALYTICS_CUBE_URL``, or where ``pipeline.py serve`` listens."""
    return environment.get(URL_VARIABLE) or f"http://127.0.0.1:{DEFAULT_PORT}"


def request(url: str, path: str, parameters: Mapping[str, str] | None = None) -> dict:
    """Call Cube's REST interface, waiting while it is still working on the answer.

    Args:
        url: The server's base URL.
        path: Path under ``/cubejs-api/v1/``.
        parameters: Query string values.

    Returns:
        The decoded reply.

    Raises:
        CubeError: With Cube's own message if it cannot answer.
    """
    address = f"{url}/cubejs-api/v1/{path}"
    if parameters:
        address += f"?{urllib.parse.urlencode(parameters)}"
    deadline = time.monotonic() + QUERY_SECONDS
    while True:
        try:
            with urllib.request.urlopen(address, timeout=QUERY_SECONDS) as reply:
                body = json.load(reply)
        except urllib.error.HTTPError as error:
            raise CubeError(error.read().decode("utf-8", errors="replace")) from error
        except OSError as error:
            raise CubeError(f"cannot reach Cube at {url}: {error}") from error
        if body.get("error") != "Continue wait":
            if "error" in body:
                raise CubeError(str(body["error"]))
            return body
        if time.monotonic() > deadline:
            raise CubeError("the query did not finish in time")


def load(url: str, query: Mapping) -> list[dict]:
    """Run one query and return its rows."""
    return request(url, "load", {"query": json.dumps(query)})["data"]


def meta(url: str) -> list[dict]:
    """Return every cube and view Cube serves, with its members."""
    return request(url, "meta")["cubes"]
