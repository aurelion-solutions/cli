"""`al app target`: a system's connection block."""

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from typer.testing import CliRunner

from main import app

runner = CliRunner()

VIEW = {
    "kind": "linux",
    "fields": [
        {
            "name": "hosts",
            "type": "list",
            "secret": False,
            "required": True,
            "set": True,
            "value": ["10.0.0.5"],
        },
        {
            "name": "key",
            "type": "string",
            "secret": True,
            "required": False,
            "set": True,
        },
        {
            "name": "port",
            "type": "integer",
            "secret": False,
            "required": False,
            "set": False,
        },
    ],
}


def _client(view: dict) -> MagicMock:
    response = MagicMock()
    response.json.return_value = view
    response.raise_for_status = MagicMock()
    client = MagicMock()
    client.request.return_value = response
    client.__enter__ = MagicMock(return_value=client)
    client.__exit__ = MagicMock(return_value=False)
    return client


@patch("al.app.target.httpx_client")
def test_show_gives_open_values_and_secrets_only_as_set(factory: MagicMock) -> None:
    factory.return_value = _client(VIEW)
    result = runner.invoke(app, ["app", "target", "show", "--app-id", "a1"])
    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert "kind: linux" in lines
    assert 'hosts\tlist\trequired\t["10.0.0.5"]' in lines
    assert "key\tstring\tsecret\tset" in lines
    assert "port\tinteger\t-\tnot set" in lines


@patch("al.app.target.httpx_client")
def test_set_sends_the_file_as_the_block(factory: MagicMock, tmp_path: Path) -> None:
    client = _client(VIEW)
    factory.return_value = client
    block = {"hosts": ["10.0.0.5"], "username": "reader", "key": None}
    path = tmp_path / "block.json"
    path.write_text(json.dumps(block))

    result = runner.invoke(
        app, ["app", "target", "set", "--app-id", "a1", "--file", str(path)]
    )

    assert result.exit_code == 0, result.output
    method, url = client.request.call_args.args
    assert method == "PUT"
    assert url.endswith("/api/v0/applications/a1/target")
    assert client.request.call_args.kwargs["json"] == block


@patch("al.app.target.httpx_client")
def test_set_refuses_a_file_that_is_not_an_object(
    factory: MagicMock, tmp_path: Path
) -> None:
    path = tmp_path / "block.json"
    path.write_text('["10.0.0.5"]')
    result = runner.invoke(
        app, ["app", "target", "set", "--app-id", "a1", "--file", str(path)]
    )
    assert result.exit_code == 1
    assert "JSON object" in result.output
    factory.assert_not_called()
