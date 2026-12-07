"""Connector instance subcommands (instances registered with the platform API)."""

import json

import typer

from al.config import api_error_text
from al.connectors.packages import app as packages_app
from al.config import (
    base_url_option,
    handle_connection_error,
    handle_timeout_error,
    httpx_client,
)

app = typer.Typer(
    help="Connector instances registered with the API: list, inspect, retag, remove."
)
app.add_typer(packages_app, name="packages")


@app.command("list")
def list_cmd(
    base_url: str = base_url_option(),
    as_json: bool = typer.Option(False, "--json", help="Print raw JSON response"),
):
    """List all connector instances."""
    import httpx

    url = f"{base_url.rstrip('/')}/api/v0/connector-instances"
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

    data = response.json()
    if as_json:
        typer.echo(json.dumps(data, indent=2, default=str))
        return

    if not data:
        typer.echo("No connector instances")
        return

    for r in data:
        tags = ",".join(r.get("tags") or [])
        online = "online" if r.get("is_online") else "offline"
        typer.echo(
            f"{r['instance_id']}\t{online}\t[{tags}]\tlast_seen={r.get('last_seen_at')}"
        )


@app.command("get")
def get_cmd(
    instance_id: str = typer.Argument(..., help="Instance id (e.g. runtime-a)"),
    base_url: str = base_url_option(),
    as_json: bool = typer.Option(False, "--json", help="Print raw JSON response"),
):
    """Show one connector instance by id."""
    import httpx

    rid = instance_id.strip()
    url = f"{base_url.rstrip('/')}/api/v0/connector-instances/{rid}"
    try:
        with httpx_client() as client:
            response = client.get(url)
            try:
                response.raise_for_status()
            except httpx.HTTPStatusError as err:
                if err.response.status_code == 404:
                    typer.echo(f"Connector instance not found: {rid}", err=True)
                    raise typer.Exit(1)
                typer.echo(f"API error: {api_error_text(err.response)}", err=True)
                raise typer.Exit(1)
    except httpx.ConnectError:
        handle_connection_error(base_url)
    except httpx.TimeoutException:
        handle_timeout_error(base_url)

    r = response.json()
    if as_json:
        typer.echo(json.dumps(r, indent=2, default=str))
        return

    tags = ", ".join(r.get("tags") or [])
    online = "online" if r.get("is_online") else "offline"
    typer.echo(f"instance_id:  {r['instance_id']}")
    typer.echo(f"id:           {r['id']}")
    typer.echo(f"status:       {online}")
    typer.echo(f"tags:         [{tags}]")
    typer.echo(f"last_seen:    {r.get('last_seen_at')}")
    typer.echo(f"created_at:   {r.get('created_at')}")
    typer.echo(f"updated_at:   {r.get('updated_at')}")


@app.command("tags")
def tags_cmd(
    instance_id: str = typer.Argument(..., help="Instance id (e.g. runtime-a)"),
    tags: str = typer.Option(
        ...,
        "--tags",
        help="Tags that replace the current ones, JSON array; '[]' leaves none",
    ),
    base_url: str = base_url_option(),
):
    """Replace a connector instance's tags."""
    import httpx

    try:
        tags_list = json.loads(tags)
    except json.JSONDecodeError as err:
        typer.echo(f"Invalid --tags JSON: {err}", err=True)
        raise typer.Exit(1)
    if not isinstance(tags_list, list):
        typer.echo("--tags must be a JSON array", err=True)
        raise typer.Exit(1)

    rid = instance_id.strip()
    url = f"{base_url.rstrip('/')}/api/v0/connector-instances/{rid}"
    try:
        with httpx_client() as client:
            response = client.patch(url, json={"tags": tags_list})
            try:
                response.raise_for_status()
            except httpx.HTTPStatusError as err:
                if err.response.status_code == 404:
                    typer.echo(f"Connector instance not found: {rid}", err=True)
                    raise typer.Exit(1)
                typer.echo(f"API error: {api_error_text(err.response)}", err=True)
                raise typer.Exit(1)
    except httpx.ConnectError:
        handle_connection_error(base_url)
    except httpx.TimeoutException:
        handle_timeout_error(base_url)
    r = response.json()
    typer.echo(f"{r['instance_id']}: [{', '.join(r.get('tags') or [])}]")


@app.command("remove")
def remove_cmd(
    instance_id: str = typer.Argument(..., help="Instance id (e.g. runtime-a)"),
    base_url: str = base_url_option(),
):
    """Delete a connector instance's registration; its heartbeats are refused from then on."""
    import httpx

    rid = instance_id.strip()
    url = f"{base_url.rstrip('/')}/api/v0/connector-instances/{rid}"
    try:
        with httpx_client() as client:
            response = client.delete(url)
            try:
                response.raise_for_status()
            except httpx.HTTPStatusError as err:
                if err.response.status_code == 404:
                    typer.echo(f"Connector instance not found: {rid}", err=True)
                    raise typer.Exit(1)
                typer.echo(f"API error: {api_error_text(err.response)}", err=True)
                raise typer.Exit(1)
    except httpx.ConnectError:
        handle_connection_error(base_url)
    except httpx.TimeoutException:
        handle_timeout_error(base_url)
    typer.echo(f"Connector instance removed: {rid}")
