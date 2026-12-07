"""`al estate`: what the backplane knows of the infrastructure."""

import json

import httpx
import typer

from al.config import (
    api_error_text,
    base_url_option,
    handle_connection_error,
    handle_timeout_error,
    httpx_client,
)

app = typer.Typer(help="What the backplane knows of the infrastructure.")


@app.command("discovered")
def discovered(
    as_json: bool = typer.Option(False, "--json", help="Print the answer as JSON"),
    base_url: str = base_url_option(),
) -> None:
    """Objects found that no system is made of yet: VMs, hosts, devices.

    Make one a system with `al app create --object-id <id>`.
    """
    url = f"{base_url.rstrip('/')}/api/v0/estate/discovered"
    try:
        with httpx_client() as client:
            response = client.get(url)
            try:
                response.raise_for_status()
            except httpx.HTTPStatusError as err:
                typer.echo(f"API error: {api_error_text(err.response)}", err=True)
                raise typer.Exit(1)
    except httpx.ConnectError:
        handle_connection_error(base_url)
    except httpx.TimeoutException:
        handle_timeout_error(base_url)
    found = response.json()["discovered"]
    if as_json:
        typer.echo(json.dumps(found, indent=2))
        return
    if not found:
        typer.echo("Nothing found that is not a system already.")
        return
    for o in found:
        addresses = ", ".join(o["addresses"]) or "-"
        typer.echo(f"{o['id']}\t{o['kind']}\t{o['name']}\t{addresses}")
