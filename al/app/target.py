"""`al app target`: a system's connection block, as its connector describes it.

Open fields are shown with their values; secret fields only as set or not.
"""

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

app = typer.Typer(help="A system's connection block: what its connector is sent.")


def _url(base_url: str, app_id: str) -> str:
    return f"{base_url.rstrip('/')}/api/v0/applications/{app_id}/target"


def _call(base_url: str, method: str, url: str, body: dict | None = None) -> dict:
    try:
        with httpx_client() as client:
            response = client.request(method, url, json=body)
            try:
                response.raise_for_status()
            except httpx.HTTPStatusError as err:
                typer.echo(f"API error: {api_error_text(err.response)}", err=True)
                raise typer.Exit(1)
    except httpx.ConnectError:
        handle_connection_error(base_url)
    except httpx.TimeoutException:
        handle_timeout_error(base_url)
    return response.json()


def _print(view: dict, as_json: bool) -> None:
    if as_json:
        typer.echo(json.dumps(view, indent=2))
        return
    typer.echo(f"kind: {view['kind']}")
    for f in view["fields"]:
        marks = ",".join(m for m in ("secret", "required") if f.get(m)) or "-"
        if f.get("secret"):
            value = "set" if f.get("set") else "not set"
        elif f.get("set"):
            value = json.dumps(f.get("value"))
        else:
            value = "not set"
        typer.echo(f"{f['name']}\t{f['type']}\t{marks}\t{value}")


@app.command("show")
def show(
    app_id: str = typer.Option(..., "--app-id", help="Application ID"),
    as_json: bool = typer.Option(False, "--json", help="Print the raw JSON response"),
    base_url: str = base_url_option(),
):
    """Show the block: open fields with values, secret ones as set or not."""
    _print(_call(base_url, "GET", _url(base_url, app_id)), as_json)


@app.command("set")
def set_cmd(
    app_id: str = typer.Option(..., "--app-id", help="Application ID"),
    file: Path = typer.Option(
        ...,
        "--file",
        help=(
            "JSON object with the block. Open fields left out are cleared; "
            "a secret left out is kept, null clears it. Read from a file so "
            "secrets stay out of the shell history."
        ),
    ),
    as_json: bool = typer.Option(False, "--json", help="Print the raw JSON response"),
    base_url: str = base_url_option(),
):
    """Write the block; the backend keeps secret fields in the secret store."""
    try:
        block = json.loads(file.read_text(encoding="utf-8"))
    except OSError as err:
        typer.echo(f"Cannot read {file}: {err.strerror}", err=True)
        raise typer.Exit(1)
    except json.JSONDecodeError as err:
        typer.echo(f"{file} is not JSON: {err.msg} (line {err.lineno})", err=True)
        raise typer.Exit(1)
    if not isinstance(block, dict):
        typer.echo(f"{file} must hold a JSON object", err=True)
        raise typer.Exit(1)
    _print(_call(base_url, "PUT", _url(base_url, app_id), block), as_json)
