"""`al auth`: the backplanes `al` knows and signing in to them through the browser."""

import os
import secrets
import time
import webbrowser
from datetime import datetime

import httpx
import typer
from rich.console import Console
from rich.table import Table

from al.auth import store
from al.auth.signin import (
    CallbackServer,
    LoginError,
    authorize_url,
    discover_issuer,
    exchange_code,
    new_pkce,
)
from al.config import httpx_client

app = typer.Typer(help="Sign in to backplanes and pick the one commands talk to.")

WAIT_SECONDS = 300

out = Console(highlight=False)
err = Console(stderr=True, highlight=False)


def _fail(text: str) -> typer.Exit:
    err.print(f"[red]✗[/] {text}")
    return typer.Exit(1)


def _clock(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")


def _given_or_current(url: str | None, config: store.Config) -> str:
    url = url or os.environ.get("AURELION_API_URL") or config.current
    if not url:
        raise _fail(
            "Name the backplane, e.g. [bold]al auth login https://backplane.example[/]"
        )
    return store.normalize(url)


@app.command()
def login(
    url: str = typer.Argument(
        None, help="The backplane's address; the current one if left out"
    ),
):
    """Sign in to a backplane in the browser and make it the current one."""
    url = _given_or_current(url, store.load())
    pkce = new_pkce()
    state = secrets.token_urlsafe(16)
    try:
        with httpx_client() as client:
            issuer = discover_issuer(client, url)
            with CallbackServer() as server:
                link = authorize_url(issuer, server.redirect_uri, pkce, state)
                out.print(f"Signing in to [bold cyan]{url}[/] at [cyan]{issuer}[/]")
                if webbrowser.open(link):
                    out.print(
                        f"[dim]The browser is open. Not there? [link={link}]Open the sign-in page[/link].[/]"
                    )
                else:
                    out.print("[yellow]Couldn't open the browser.[/] Open this link:")
                    out.print(link, soft_wrap=True)
                with out.status(
                    "Waiting for you to sign in in the browser… [dim](Ctrl+C to stop)[/]"
                ):
                    code = server.wait_for_code(state, WAIT_SECONDS)
                login = exchange_code(
                    client,
                    issuer=issuer,
                    code=code,
                    redirect_uri=server.redirect_uri,
                    pkce=pkce,
                )
    except LoginError as error:
        raise _fail(str(error)) from None
    except httpx.HTTPError as error:
        raise _fail(f"Couldn't reach {error.request.url.host}: {error}") from None
    config = store.load()
    config.backplanes[url] = login
    config.current = url
    store.save(config)
    out.print(
        f"[green]✓[/] Signed in as [bold]{login.username}[/] until {_clock(login.expires_at)}"
    )


@app.command("list")
def list_():
    """The backplanes signed in to; * marks the current one."""
    config = store.load()
    if not config.backplanes:
        out.print("No backplanes yet. Run [bold]al auth login <address>[/]")
        return
    now = time.time()
    table = Table(box=None, pad_edge=False, header_style="dim")
    table.add_column("")
    table.add_column("BACKPLANE")
    table.add_column("WHO")
    table.add_column("UNTIL")
    for url, login in sorted(config.backplanes.items()):
        current = url == config.current
        until = (
            _clock(login.expires_at)
            if login.good(now)
            else f"[red]ended {_clock(login.expires_at)}[/]"
        )
        table.add_row(
            "[green]*[/]" if current else "",
            f"[bold cyan]{url}[/]" if current else url,
            login.username,
            until,
        )
    out.print(table)
    if any(not login.good(now) for login in config.backplanes.values()):
        out.print(
            "[dim]An ended sign-in comes back with [bold]al auth login <address>[/].[/]"
        )


@app.command()
def use(
    url: str = typer.Argument(
        ..., help="The backplane's address, as `al auth list` shows it"
    ),
):
    """Make a backplane signed in to before the current one."""
    config = store.load()
    url = store.normalize(url)
    if url not in config.backplanes:
        raise _fail(f"{url} is not known. Run [bold]al auth login {url}[/]")
    config.current = url
    store.save(config)
    out.print(f"[green]✓[/] Commands now talk to [bold cyan]{url}[/]")


@app.command()
def logout(
    url: str = typer.Argument(
        None, help="The backplane's address; the current one if left out"
    ),
):
    """Forget the sign-in to a backplane."""
    config = store.load()
    url = _given_or_current(url, config)
    if config.backplanes.pop(url, None) is None:
        out.print(f"Not signed in to {url}")
        return
    if config.current == url:
        config.current = None
    store.save(config)
    out.print(f"[green]✓[/] Signed out of {url}")
