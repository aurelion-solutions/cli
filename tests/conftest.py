"""Pytest configuration."""

import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import httpx
import pytest

# Keep the user's backplanes and tokens out of the tests: commands read the
# current backplane when they are imported, so this comes first.
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp(prefix="al-tests-")
os.environ.pop("AURELION_API_URL", None)

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def make_mock_http_client(
    method: str,
    *,
    return_value: Any | None = None,
    status_code: int = 200,
    raise_for_status_exc: Exception | None = None,
) -> MagicMock:
    """Return a MagicMock wired as an httpx context manager.

    The named HTTP method (get/post/patch/delete) is pre-configured to return
    a response mock with .json(), .text, .status_code, and .raise_for_status.
    The factory does NOT import httpx — callers construct exceptions themselves.
    """
    body = return_value if return_value is not None else {}
    mock_response = MagicMock()
    mock_response.status_code = status_code
    mock_response.json.return_value = body
    mock_response.text = json.dumps(body, default=str)
    if raise_for_status_exc is not None:
        mock_response.raise_for_status = MagicMock(side_effect=raise_for_status_exc)
    else:
        mock_response.raise_for_status = MagicMock()

    mock_client = MagicMock()
    getattr(mock_client, method).return_value = mock_response
    mock_client.__enter__ = MagicMock(return_value=mock_client)
    mock_client.__exit__ = MagicMock(return_value=False)
    return mock_client


@pytest.fixture
def mock_http_client():
    """Yield the make_mock_http_client factory for use in tests.

    Explicit (not autouse). Tests call:
        mock_http_client("get", return_value=[...])
    """
    yield make_mock_http_client


@pytest.fixture(autouse=True)
def cli_log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Keep the CLI error log out of the real user directory."""
    path = tmp_path / "cli.log"
    monkeypatch.setattr("al.config.log_path", lambda: path)
    return path


WORKFLOW_RUN = {
    "id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
    "workflow": "smoke.echo",
    "version": 1,
    "args": {},
    "status": "running",
    "trigger": "manual",
    "started_by": "ann",
    "error": "",
    "created_at": "2026-12-16T10:00:00Z",
    "finished_at": None,
}


@pytest.fixture
def backplane(monkeypatch: pytest.MonkeyPatch):
    """Answers every request with what the test set; keeps what was asked."""

    class Backplane:
        status = 200
        body: object = {}
        asked: list[httpx.Request] = []

    fake = Backplane()
    fake.asked = []

    def answer(request: httpx.Request) -> httpx.Response:
        fake.asked.append(request)
        return httpx.Response(fake.status, json=fake.body)

    monkeypatch.setattr(
        "al.workflows.cli.httpx_client",
        lambda: httpx.Client(transport=httpx.MockTransport(answer)),
    )
    monkeypatch.setattr("getpass.getuser", lambda: "ann")
    return fake
