"""Workflows: what there is, starting a run, and what became of it."""

from __future__ import annotations

import enum
import getpass
import json
import uuid
from typing import Any, Callable, NoReturn

import httpx
import typer
from al.auth import store
from al.config import api_error_text
from al.config import (
    base_url_option,
    handle_connection_error,
    handle_timeout_error,
    httpx_client,
)

app = typer.Typer(help="Workflows and their runs.")
runs_app = typer.Typer(help="Runs of workflows.")
app.add_typer(runs_app, name="runs")


class OutputFormat(str, enum.Enum):
    text = "text"
    json = "json"


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _print(
    payload: Any, fmt: OutputFormat, text_renderer: Callable[[Any], None]
) -> None:
    """Print payload either as JSON or via the supplied text renderer."""
    if fmt == OutputFormat.json:
        typer.echo(json.dumps(payload, indent=2, default=str))
    else:
        text_renderer(payload)


def _handle_http_error(
    err: httpx.HTTPStatusError,
    *,
    not_found_msg: str | None = None,
) -> NoReturn:
    """Translate HTTPStatusError to a user-facing message and exit 1."""
    if err.response.status_code == 404 and not_found_msg is not None:
        typer.echo(not_found_msg, err=True)
    else:
        typer.echo(
            f"API error {err.response.status_code}: {api_error_text(err.response)}",
            err=True,
        )
    raise typer.Exit(1)


def _get(
    base_url: str,
    path: str,
    params: list[tuple[str, str]] | dict[str, str] | None = None,
) -> httpx.Response:
    """Perform a GET request with shared error handling for connection/timeout."""
    url = f"{base_url.rstrip('/')}{path}"
    try:
        with httpx_client() as client:
            response = client.get(url, params=params)
            response.raise_for_status()
            return response
    except httpx.ConnectError:
        handle_connection_error(base_url)
    except httpx.TimeoutException:
        handle_timeout_error(base_url)


def _post(base_url: str, path: str, body: dict[str, Any]) -> httpx.Response:
    """Perform a POST request with shared error handling for connection/timeout."""
    url = f"{base_url.rstrip('/')}{path}"
    try:
        with httpx_client() as client:
            response = client.post(url, json=body)
            response.raise_for_status()
            return response
    except httpx.ConnectError:
        handle_connection_error(base_url)
    except httpx.TimeoutException:
        handle_timeout_error(base_url)


def _person(base_url: str) -> str:
    """Who asks: the one signed in to the backplane, else the user here."""
    login = store.load().backplanes.get(store.normalize(base_url))
    return login.username if login else getpass.getuser()


def _version(view: dict[str, Any]) -> str:
    """A workflow whose file does not read has no version."""
    return f"v{view['version']}" if view.get("version") else "-"


# ---------------------------------------------------------------------------
# Text renderers
# ---------------------------------------------------------------------------


def _render_workflows_list(payload: dict[str, Any]) -> None:
    items = payload["items"]
    if not items:
        typer.echo("No workflows.")
        return
    for w in items:
        last = w["last_run"]["status"] if w["last_run"] else "never"
        typer.echo(
            f"{w['name']:30}  {_version(w)}  steps={w['steps']}  "
            f"triggers={len(w['triggers'])}  last_run={last}"
        )
        if w["problem"]:
            typer.echo(f"  problem: {w['problem']}")


def _way_text(way: dict[str, Any]) -> str:
    if way["on"] == "if":
        return f"{way['to']} (if {way.get('if')})"
    if way["on"] == "else":
        return f"{way['to']} (else)"
    return way["to"]


def _render_workflow_detail(detail: dict[str, Any]) -> None:
    typer.echo(f"name:       {detail['name']}")
    typer.echo(f"version:    {_version(detail)}")
    typer.echo(f"cartridge:  {detail['cartridge']}")
    typer.echo(f"file:       {detail['file']}")
    typer.echo(f"products:   {', '.join(detail['products'] or [])}")
    if detail["problem"]:
        typer.echo(f"problem:    {detail['problem']}")

    if detail["triggers"]:
        typer.echo("triggers:")
        for t in detail["triggers"]:
            extra = {k: v for k, v in t.items() if k != "type"}
            typer.echo(f"  {t['type']}  {extra}")

    # A file that does not read has no definition.
    definition = detail["definition"]
    if definition is None:
        return
    typer.echo("steps:")
    for s in definition["steps"]:
        does = (
            f"waits for {s['event']}"
            if s["type"] == "wait_for_event"
            else f"{s['engine']}.{s['action']}"
        )
        ways = ", ".join(_way_text(way) for way in s["next"])
        typer.echo(f"  {s['name']}  {does}" + (f"  -> {ways}" if ways else ""))


def _render_runs_list(payload: dict[str, Any]) -> None:
    items = payload["items"]
    if not items:
        typer.echo("No workflow runs found.")
        return
    for r in items:
        typer.echo(
            f"{r['id']}  {r['workflow']}  v{r['version']}  {r['status']}  "
            f"created={r['created_at']}  finished={r['finished_at']}"
        )
    typer.echo(f"{len(items)} of {payload['total']}")
    if payload["next"]:
        typer.echo(f"next page: --before {payload['next']}")


def _render_run(run: dict[str, Any]) -> None:
    typer.echo(f"id:          {run['id']}")
    typer.echo(f"workflow:    {run['workflow']}")
    typer.echo(f"version:     v{run['version']}")
    typer.echo(f"status:      {run['status']}")
    typer.echo(f"trigger:     {run['trigger']}")
    if run["started_by"]:
        typer.echo(f"started_by:  {run['started_by']}")
    typer.echo(f"created_at:  {run['created_at']}")
    typer.echo(f"finished_at: {run['finished_at']}")
    if run["error"]:
        typer.echo(f"error:       {run['error']}")


def _render_run_detail(run: dict[str, Any]) -> None:
    _render_run(run)
    if not run["steps"]:
        return
    typer.echo("steps:")
    for s in run["steps"]:
        line = f"  {s['name']}  {s['status']}  attempt={s['attempt']}"
        if s["taken_by"]:
            line += f"  taken_by={s['taken_by']}"
        typer.echo(f"{line}  started={s['started_at']}  finished={s['finished_at']}")
        if s["error"]:
            typer.echo(f"    error: {s['error']}")


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


@app.command("list")
def workflows_list(
    fmt: OutputFormat = typer.Option(
        OutputFormat.text, "--format", help="Output format"
    ),
    base_url: str = base_url_option(),
) -> None:
    """List the workflows, with what keeps a broken one from running."""
    try:
        response = _get(base_url, "/api/v0/workflows")
    except httpx.HTTPStatusError as err:
        _handle_http_error(err)

    _print(response.json(), fmt, _render_workflows_list)


@app.command("show")
def workflows_show(
    name: str = typer.Argument(..., help="Workflow name"),
    fmt: OutputFormat = typer.Option(
        OutputFormat.text, "--format", help="Output format"
    ),
    base_url: str = base_url_option(),
) -> None:
    """Show one workflow: its triggers, its steps and where each leads."""
    try:
        response = _get(base_url, f"/api/v0/workflows/{name}")
    except httpx.HTTPStatusError as err:
        _handle_http_error(err, not_found_msg=f"No workflow {name!r}")

    _print(response.json(), fmt, _render_workflow_detail)


@app.command("run")
def workflows_run(
    name: str = typer.Argument(..., help="Workflow name"),
    args: str = typer.Option("{}", "--args", help="Args of the run as a JSON object"),
    fmt: OutputFormat = typer.Option(
        OutputFormat.text, "--format", help="Output format"
    ),
    base_url: str = base_url_option(),
) -> None:
    """Start a run of a workflow."""
    try:
        parsed_args = json.loads(args)
    except json.JSONDecodeError as exc:
        typer.echo(f"Invalid --args JSON: {exc}", err=True)
        raise typer.Exit(2)

    if not isinstance(parsed_args, dict):
        typer.echo("Invalid --args JSON: must be a JSON object (dict)", err=True)
        raise typer.Exit(2)

    body = {"args": parsed_args, "by": _person(base_url)}
    try:
        response = _post(base_url, f"/api/v0/workflows/{name}/runs", body)
    except httpx.HTTPStatusError as err:
        _handle_http_error(err, not_found_msg=f"No workflow {name!r}")

    _print(response.json(), fmt, _render_run)


@runs_app.command("list")
def runs_list(
    workflow: list[str] | None = typer.Option(
        None, "--workflow", help="Filter by workflow name (repeatable)"
    ),
    status: list[str] | None = typer.Option(
        None, "--status", help="Filter by status (repeatable)"
    ),
    limit: int = typer.Option(50, "--limit", help="Maximum number of results"),
    before: uuid.UUID | None = typer.Option(
        None, "--before", help="Runs older than this one: `next` of the page before"
    ),
    fmt: OutputFormat = typer.Option(
        OutputFormat.text, "--format", help="Output format"
    ),
    base_url: str = base_url_option(),
) -> None:
    """List runs, newest first."""
    params: list[tuple[str, str]] = [("limit", str(limit))]
    params.extend(("workflow", v) for v in workflow or [])
    params.extend(("status", v) for v in status or [])
    if before is not None:
        params.append(("before", str(before)))

    try:
        response = _get(base_url, "/api/v0/workflow-runs", params=params)
    except httpx.HTTPStatusError as err:
        _handle_http_error(err)

    _print(response.json(), fmt, _render_runs_list)


@runs_app.command("get")
def runs_get(
    run_id: uuid.UUID = typer.Argument(..., help="Run UUID"),
    fmt: OutputFormat = typer.Option(
        OutputFormat.text, "--format", help="Output format"
    ),
    base_url: str = base_url_option(),
) -> None:
    """Show one run with its steps."""
    try:
        response = _get(base_url, f"/api/v0/workflow-runs/{run_id}")
    except httpx.HTTPStatusError as err:
        _handle_http_error(err, not_found_msg="Workflow run not found")

    _print(response.json(), fmt, _render_run_detail)


@runs_app.command("cancel")
def runs_cancel(
    run_id: uuid.UUID = typer.Argument(..., help="Run UUID"),
    fmt: OutputFormat = typer.Option(
        OutputFormat.text, "--format", help="Output format"
    ),
    base_url: str = base_url_option(),
) -> None:
    """Stop a run."""
    try:
        response = _post(
            base_url,
            f"/api/v0/workflow-runs/{run_id}/cancel",
            {"by": _person(base_url)},
        )
    except httpx.HTTPStatusError as err:
        _handle_http_error(err, not_found_msg="Workflow run not found")

    _print(response.json(), fmt, _render_run)


@runs_app.command("again")
def runs_again(
    run_id: uuid.UUID = typer.Argument(..., help="Run UUID"),
    fmt: OutputFormat = typer.Option(
        OutputFormat.text, "--format", help="Output format"
    ),
    base_url: str = base_url_option(),
) -> None:
    """Start a new run of what this one was given."""
    try:
        response = _post(
            base_url,
            f"/api/v0/workflow-runs/{run_id}/again",
            {"by": _person(base_url)},
        )
    except httpx.HTTPStatusError as err:
        _handle_http_error(err, not_found_msg="Workflow run not found")

    _print(response.json(), fmt, _render_run)
