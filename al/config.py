"""Shared CLI configuration options."""

import json
import ssl
from datetime import UTC, datetime
from pathlib import Path

import httpx
import truststore
import typer

from al.auth.store import SessionAuth, config_dir
from al.auth.store import load as load_config

# Prevent indefinite hangs when the host is down, DNS stalls, or TCP connects but nothing responds.
DEFAULT_HTTP_TIMEOUT = httpx.Timeout(30.0, connect=5.0)


def httpx_client(**kwargs) -> httpx.Client:
    """``httpx.Client`` with sane defaults; extra kwargs are passed through (e.g. ``base_url``).

    Certificates are checked against the system's trusted ones, so a CA
    added there (the test environment's ``aurelion-ca``) is trusted too.
    Requests to the backplane signed in to with ``al auth login`` carry
    its token.
    """
    defaults = {
        "timeout": DEFAULT_HTTP_TIMEOUT,
        "verify": truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT),
        "auth": SessionAuth(),
    }
    return httpx.Client(**{**defaults, **kwargs})


def base_url_option():
    """Typer Option for API base URL."""
    return typer.Option(
        load_config().current or "http://localhost:8000",
        "--base-url",
        envvar="AURELION_API_URL",
        help="API base URL (default: the current backplane of `al auth`)",
    )


def handle_connection_error(base_url: str) -> None:
    """Echo connection error and exit with code 1."""
    typer.echo(
        f"Couldn't reach the backend at {base_url} (connection refused).", err=True
    )
    raise typer.Exit(1)


def handle_timeout_error(base_url: str) -> None:
    """Echo timeout and exit with code 1."""
    typer.echo(
        f"Couldn't reach the backend at {base_url} (request timed out).", err=True
    )
    raise typer.Exit(1)


def log_path() -> Path:
    """Where the CLI keeps full error details: never shown, always kept."""
    return config_dir() / "cli.log"


def _log_failure(response: httpx.Response) -> None:
    path = log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).isoformat(timespec="seconds")
    request = response.request
    with path.open("a", encoding="utf-8") as fh:
        fh.write(f"{stamp} {request.method} {request.url} -> {response.status_code}\n")
        fh.write(f"{response.text}\n\n")


def api_error_text(response: httpx.Response) -> str:
    """A short sentence for a failed API call; the raw body goes to the log.

    5xx bodies are internal (stack text, database addresses) and never
    shown. A 4xx ``detail`` is written by the backend for the caller,
    so it is shown as is.
    """
    _log_failure(response)
    status = response.status_code
    if status == 401:
        return (
            "not signed in to the backplane, or the sign-in ended: run `al auth login`"
        )
    if status >= 500:
        return f"the backend failed to handle the request (details in {log_path()})"
    try:
        body = response.json()
    except ValueError:
        body = None
    if isinstance(body, dict):
        detail = body.get("detail")
        if isinstance(detail, str) and detail:
            return detail
        if isinstance(detail, list):
            return json.dumps(detail)
    text = response.text.strip()
    if text and len(text) <= 200 and not any(c in text for c in "{}<>\n"):
        return text
    return f"the backend rejected the request ({status}; details in {log_path()})"
