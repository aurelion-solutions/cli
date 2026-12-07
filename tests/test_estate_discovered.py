"""`al estate discovered` and making a system of what was found."""

from unittest.mock import MagicMock, patch

from typer.testing import CliRunner

from main import app

runner = CliRunner()

FOUND = {
    "discovered": [
        {
            "id": "snmpv3:80001f88",
            "kind": "netdevice",
            "name": "Huawei 10.0.0.1",
            "site": None,
            "addresses": ["10.0.0.1", "10.0.1.1"],
            "first_seen_at": "2026-12-07T10:00:00Z",
            "last_seen_at": "2026-12-07T10:00:00Z",
        }
    ]
}


def _client(body: dict, method: str) -> MagicMock:
    response = MagicMock()
    response.json.return_value = body
    response.raise_for_status = MagicMock()
    client = MagicMock()
    getattr(client, method).return_value = response
    client.__enter__ = MagicMock(return_value=client)
    client.__exit__ = MagicMock(return_value=False)
    return client


@patch("al.estate.cli.httpx_client")
def test_discovered_lists_each_object_with_where_it_answers(factory: MagicMock) -> None:
    factory.return_value = _client(FOUND, "get")
    result = runner.invoke(app, ["estate", "discovered"])
    assert result.exit_code == 0, result.output
    assert (
        "snmpv3:80001f88\tnetdevice\tHuawei 10.0.0.1\t10.0.0.1, 10.0.1.1"
        in result.output
    )


@patch("al.app.cli.httpx_client")
def test_create_with_an_object_sends_it(factory: MagicMock) -> None:
    created = {
        "id": "a1",
        "name": "Core",
        "code": "core",
        "required_connector_tags": [],
        "is_active": True,
        "object_id": "snmpv3:80001f88",
        "config": {"hosts": ["10.0.0.1"]},
    }
    client = _client(created, "post")
    factory.return_value = client
    result = runner.invoke(
        app,
        [
            "app",
            "create",
            "--name",
            "Core",
            "--code",
            "core",
            "--object-id",
            "snmpv3:80001f88",
        ],
    )
    assert result.exit_code == 0, result.output
    assert client.post.call_args.kwargs["json"]["object_id"] == "snmpv3:80001f88"
    assert "hosts: ['10.0.0.1']" in result.output
