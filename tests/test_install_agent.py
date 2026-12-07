"""`al app install-agent` and `al connectors packages`."""

from unittest.mock import MagicMock, patch

from typer.testing import CliRunner

from main import app

runner = CliRunner()

SENT = {"id": "t1", "connector": "linux.msk-1", "status": "sent", "finished_at": None}


def _client(*answers: dict) -> MagicMock:
    responses = []
    for a in answers:
        r = MagicMock()
        r.json.return_value = a
        r.raise_for_status = MagicMock()
        responses.append(r)
    client = MagicMock()
    client.request.side_effect = responses
    client.__enter__ = MagicMock(return_value=client)
    client.__exit__ = MagicMock(return_value=False)
    return client


@patch("al.app.install.time.sleep")
@patch("al.app.install.httpx_client")
def test_install_waits_for_the_answer_and_shows_where_it_failed(
    factory: MagicMock, _sleep: MagicMock
) -> None:
    failed = {
        **SENT,
        "status": "failed",
        "finished_at": "2026-12-07T10:00:00Z",
        "error": {"code": "failed", "message": "The machine refused the key."},
        "results": [
            {
                "report": {
                    "steps": [
                        {"what": "Connecting to 10.0.0.5", "ok": True},
                        {
                            "what": "Copying the package",
                            "ok": False,
                            "output": "permission denied",
                        },
                    ]
                }
            }
        ],
    }
    factory.side_effect = [
        _client(SENT),
        _client({**SENT, "status": "taken"}),
        _client(failed),
    ]
    result = runner.invoke(app, ["app", "install-agent", "--app-id", "web1"])
    assert result.exit_code == 1, result.output
    assert "[ok] Connecting to 10.0.0.5" in result.output
    assert "[FAILED] Copying the package" in result.output
    assert "permission denied" in result.output
    assert "Not installed: The machine refused the key." in result.output


@patch("al.connectors.packages.httpx_client")
def test_packages_list_says_what_machine_each_is_for(factory: MagicMock) -> None:
    factory.return_value = _client(
        [
            {
                "name": "agent_0.2.0-1_amd64.deb",
                "format": "deb",
                "arch": "amd64",
                "version": "0.2.0",
                "size": 9,
                "sha256": "ab",
            },
            {
                "name": "notes.txt",
                "format": None,
                "arch": None,
                "version": None,
                "size": 1,
                "sha256": "cd",
            },
        ]
    )
    result = runner.invoke(app, ["app", "connectors", "packages", "list"])
    assert result.exit_code == 0, result.output
    assert "agent_0.2.0-1_amd64.deb\tdeb amd64 0.2.0\t9\tab" in result.output
    assert "notes.txt\tnot an agent package" in result.output
