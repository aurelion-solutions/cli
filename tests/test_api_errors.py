"""What the CLI prints for a failed API call: a short sentence, never raw internals."""

from pathlib import Path

import httpx
import pytest

from al.config import api_error_text


def _response(status: int, body: str) -> httpx.Response:
    request = httpx.Request("GET", "http://localhost:8000/api/v0/applications")
    return httpx.Response(status, text=body, request=request)


@pytest.mark.parametrize(
    ("status", "body", "shown", "hidden"),
    [
        (500, '{"detail":"dial tcp [::1]:5432: connect refused"}', "failed", "5432"),
        (409, '{"detail":"application code already exists"}', "already exists", "{"),
        (400, "tags must be strings", "tags must be strings", "rejected"),
        (422, '{"errors":[{"loc":"name"}]}', "rejected", "loc"),
    ],
    ids=["5xx-hidden", "4xx-detail", "4xx-plain-text", "4xx-raw-json-hidden"],
)
def test_api_error_text(
    status: int, body: str, shown: str, hidden: str, cli_log: Path
) -> None:
    text = api_error_text(_response(status, body))
    assert shown in text
    assert hidden not in text
    assert body in cli_log.read_text()
