"""`al app connectors packages`: the agent packages the backplane keeps for connectors to install."""

import json
from pathlib import Path

import httpx
import typer

from al.config import (
    api_error_text,
    base_url_option,
    handle_connection_error,
    handle_timeout_error,
    httpx_client,
)

app = typer.Typer(
    help="Agent packages kept for connectors to install: list, add, remove."
)


def _call(base_url: str, method: str, url: str, **kwargs: object) -> httpx.Response:
    try:
        with httpx_client() as client:
            response = client.request(method, url, **kwargs)  # type: ignore[arg-type]  # files/json pass through
            try:
                response.raise_for_status()
            except httpx.HTTPStatusError as err:
                typer.echo(f"API error: {api_error_text(err.response)}", err=True)
                raise typer.Exit(1)
    except httpx.ConnectError:
        handle_connection_error(base_url)
    except httpx.TimeoutException:
        handle_timeout_error(base_url)
    return response


def _url(base_url: str) -> str:
    return f"{base_url.rstrip('/')}/api/v0/connector-packages"


def _machine(p: dict) -> str:
    if p.get("format") is None:
        return "not an agent package"
    return f"{p['format']} {p['arch']} {p['version']}"


@app.command("list")
def list_cmd(
    as_json: bool = typer.Option(False, "--json", help="Print the answer as JSON"),
    base_url: str = base_url_option(),
) -> None:
    """The packages kept, newest first: name, what machine it is for, size, hash."""
    kept = _call(base_url, "GET", _url(base_url)).json()
    if as_json:
        typer.echo(json.dumps(kept, indent=2))
        return
    if not kept:
        typer.echo("No packages kept.")
        return
    for p in kept:
        typer.echo(f"{p['name']}\t{_machine(p)}\t{p['size']}\t{p['sha256']}")


@app.command("add")
def add_cmd(
    file: Path = typer.Option(
        ..., "--file", exists=True, dir_okay=False, help="The package file"
    ),
    base_url: str = base_url_option(),
) -> None:
    """Upload a package. Its name says the machine it is for: agent_0.2.0-1_amd64.deb."""
    with file.open("rb") as f:
        added = _call(
            base_url, "POST", _url(base_url), files={"file": (file.name, f)}
        ).json()
    typer.echo(f"Added {added['name']} ({_machine(added)}), sha256 {added['sha256']}")


@app.command("remove")
def remove_cmd(
    sha256: str = typer.Option(
        ..., "--sha256", help="The package's hash, as list shows it"
    ),
    base_url: str = base_url_option(),
) -> None:
    """Forget a package."""
    _call(base_url, "DELETE", f"{_url(base_url)}/{sha256}")
    typer.echo("Removed.")
