"""App subcommand for application operations."""

import json

import typer
from al.config import api_error_text
from al.config import (
    base_url_option,
    handle_connection_error,
    handle_timeout_error,
    httpx_client,
)
from al.app.install import install_agent
from al.app.target import app as target_app
from al.connectors.cli import app as connectors_app

app = typer.Typer()

app.add_typer(connectors_app, name="connectors")
app.command("install-agent")(install_agent)
app.add_typer(target_app, name="target")


@app.command("create")
def create(
    name: str = typer.Option(..., "--name", help="Application name"),
    code: str = typer.Option(
        ...,
        "--code",
        help="Short stable identifier (lowercase a-z0-9_-, 1-64 chars). Passed to PDP as target.application.",
    ),
    config: str = typer.Option("{}", "--config", help="Config as JSON object"),
    required_tags: str = typer.Option(
        "[]",
        "--required-tags",
        help='Tags used to select a connector instance, JSON array, e.g. \'["prod","hr"]\'',
    ),
    inactive: bool = typer.Option(
        False,
        "--inactive",
        help="Create application as inactive (default: active)",
    ),
    object_id: str | None = typer.Option(
        None,
        "--object-id",
        help="Make the system of an object found (see `al estate discovered`); "
        "its addresses become the hosts, unless --config names some",
    ),
    base_url: str = base_url_option(),
):
    """Create an application."""
    import httpx

    try:
        config_dict = json.loads(config) if config else {}
    except json.JSONDecodeError as err:
        typer.echo(f"Invalid --config JSON: {err}", err=True)
        raise typer.Exit(1)
    try:
        tags_list = json.loads(required_tags) if required_tags else []
    except json.JSONDecodeError as err:
        typer.echo(f"Invalid --required-tags JSON: {err}", err=True)
        raise typer.Exit(1)
    if not isinstance(tags_list, list):
        typer.echo("--required-tags must be a JSON array", err=True)
        raise typer.Exit(1)
    url = f"{base_url.rstrip('/')}/api/v0/applications"
    payload = {
        "name": name,
        "code": code,
        "config": config_dict,
        "required_connector_tags": tags_list,
        "is_active": not inactive,
    }
    if object_id:
        payload["object_id"] = object_id
    try:
        with httpx_client() as client:
            response = client.post(url, json=payload)
            try:
                response.raise_for_status()
            except httpx.HTTPStatusError as err:
                typer.echo(f"API error: {api_error_text(err.response)}", err=True)
                raise typer.Exit(1)
    except httpx.ConnectError:
        handle_connection_error(base_url)
    except httpx.TimeoutException:
        handle_timeout_error(base_url)
    result = response.json()
    typer.echo(f"Created application {result['id']}")
    typer.echo(f"  name: {result['name']}")
    typer.echo(f"  code: {result['code']}")
    typer.echo(f"  required_connector_tags: {result['required_connector_tags']}")
    typer.echo(f"  is_active: {result['is_active']}")
    if result.get("object_id"):
        typer.echo(f"  object_id: {result['object_id']}")
        typer.echo(f"  hosts: {result['config'].get('hosts', [])}")


@app.command("list")
def list_cmd(
    base_url: str = base_url_option(),
):
    """List applications."""
    import httpx

    url = f"{base_url.rstrip('/')}/api/v0/applications"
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
    apps = response.json()
    if not apps:
        typer.echo("No applications")
        return
    for a in apps:
        tags = ",".join(a.get("required_connector_tags") or [])
        typer.echo(
            f"{a['id']}  {a['name']}  [{tags}]  "
            f"{'active' if a['is_active'] else 'inactive'}"
        )


@app.command("delete")
def delete(
    app_id: str = typer.Option(..., "--app-id", help="Application ID to delete"),
    base_url: str = base_url_option(),
):
    """Delete an application."""
    import httpx

    url = f"{base_url.rstrip('/')}/api/v0/applications/{app_id}"
    try:
        with httpx_client() as client:
            response = client.delete(url)
            try:
                response.raise_for_status()
            except httpx.HTTPStatusError as err:
                typer.echo(f"API error: {api_error_text(err.response)}", err=True)
                raise typer.Exit(1)
    except httpx.ConnectError:
        handle_connection_error(base_url)
    except httpx.TimeoutException:
        handle_timeout_error(base_url)
    typer.echo("Application deleted")


@app.command("update")
def update(
    app_id: str = typer.Option(..., "--app-id", help="Application ID to change"),
    name: str | None = typer.Option(None, "--name", help="New name"),
    code: str | None = typer.Option(None, "--code", help="New code"),
    required_tags: str | None = typer.Option(
        None,
        "--required-tags",
        help="Tags that replace the current ones, JSON array; '[]' leaves none",
    ),
    active: bool | None = typer.Option(
        None, "--active/--inactive", help="Switch the application on or off"
    ),
    base_url: str = base_url_option(),
):
    """Change an application's name, code, connector tags or active flag."""
    import httpx

    payload: dict[str, object] = {}
    if name is not None:
        payload["name"] = name
    if code is not None:
        payload["code"] = code
    if required_tags is not None:
        try:
            tags_list = json.loads(required_tags)
        except json.JSONDecodeError as err:
            typer.echo(f"Invalid --required-tags JSON: {err}", err=True)
            raise typer.Exit(1)
        if not isinstance(tags_list, list):
            typer.echo("--required-tags must be a JSON array", err=True)
            raise typer.Exit(1)
        payload["required_connector_tags"] = tags_list
    if active is not None:
        payload["is_active"] = active
    if not payload:
        typer.echo(
            "Nothing to change: give --name, --code, --required-tags or --active/--inactive",
            err=True,
        )
        raise typer.Exit(1)

    url = f"{base_url.rstrip('/')}/api/v0/applications/{app_id}"
    try:
        with httpx_client() as client:
            response = client.patch(url, json=payload)
            try:
                response.raise_for_status()
            except httpx.HTTPStatusError as err:
                typer.echo(f"API error: {api_error_text(err.response)}", err=True)
                raise typer.Exit(1)
    except httpx.ConnectError:
        handle_connection_error(base_url)
    except httpx.TimeoutException:
        handle_timeout_error(base_url)
    result = response.json()
    typer.echo(f"Updated application {result['id']}")
    typer.echo(f"  name: {result['name']}")
    typer.echo(f"  code: {result['code']}")
    typer.echo(f"  required_connector_tags: {result['required_connector_tags']}")
    typer.echo(f"  is_active: {result['is_active']}")


@app.command("matching")
def matching(
    app_id: str = typer.Option(..., "--app-id", help="Application ID"),
    online_only: bool = typer.Option(
        False, "--online-only", help="Only connectors that are online now"
    ),
    base_url: str = base_url_option(),
):
    """List the connectors that carry every tag the application asks for."""
    import httpx

    url = f"{base_url.rstrip('/')}/api/v0/applications/{app_id}/matching-connector-instances"
    params = None if online_only else {"online_only": "false"}
    try:
        with httpx_client() as client:
            response = client.get(url, params=params)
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
    if not data:
        typer.echo("No matching connectors")
        return
    for r in data:
        tags = ",".join(r.get("tags") or [])
        online = "online" if r.get("is_online") else "offline"
        typer.echo(
            f"{r['instance_id']}\t{online}\t[{tags}]\tlast_seen={r.get('last_seen_at')}"
        )
