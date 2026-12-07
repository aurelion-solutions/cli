"""`al app install-agent`: put the agent on the machine a system is, and show how it went."""

import json
import time

import httpx
import typer

from al.config import (
    api_error_text,
    base_url_option,
    handle_connection_error,
    handle_timeout_error,
    httpx_client,
)

# How often the task is read again, and for how long at most.
POLL_SECONDS = 2.0
WAIT_SECONDS = 600.0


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


def _steps(detail: dict) -> list[dict]:
    for r in detail.get("results") or []:
        report = r.get("report")
        if isinstance(report, dict) and isinstance(report.get("steps"), list):
            return report["steps"]
    return []


def install_agent(
    app_id: str = typer.Option(..., "--app-id", help="The system, by id or code"),
    wait: bool = typer.Option(
        True, "--wait/--no-wait", help="Wait for the connector to answer"
    ),
    as_json: bool = typer.Option(False, "--json", help="Print the task as JSON"),
    base_url: str = base_url_option(),
) -> None:
    """Install the agent on the system's machine.

    The agent is registered as agent.<code>; the system's connector gets
    every agent package kept and installs the one for the machine.
    """
    root = f"{base_url.rstrip('/')}/api/v0/connector-tasks"
    task = _call(base_url, "POST", f"{root}/install", {"application": app_id})
    typer.echo(f"Sent to {task['connector']}: task {task['id']}")
    if not wait:
        return
    deadline = time.monotonic() + WAIT_SECONDS
    detail = task
    while detail.get("finished_at") is None and time.monotonic() < deadline:
        time.sleep(POLL_SECONDS)
        detail = _call(base_url, "GET", f"{root}/{task['id']}")
    if as_json:
        typer.echo(json.dumps(detail, indent=2))
        return
    for step in _steps(detail):
        mark = "ok" if step.get("ok") else "FAILED"
        typer.echo(f"  [{mark}] {step['what']}")
        if not step.get("ok") and step.get("output"):
            typer.echo(f"         {step['output']}")
    if detail.get("finished_at") is None:
        typer.echo(f"No answer yet; the task is {detail['status']}.", err=True)
        raise typer.Exit(1)
    if detail["status"] != "ok":
        error = detail.get("error") or {}
        typer.echo(f"Not installed: {error.get('message', detail['status'])}", err=True)
        raise typer.Exit(1)
    typer.echo("Installed.")
