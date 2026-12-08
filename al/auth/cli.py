"""`al auth`: the backplanes `al` knows and signing in to them through the browser."""

import os
import secrets
import time
import webbrowser
from datetime import datetime

import httpx
import typer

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


def _given_or_current(url: str | None, config: store.Config) -> str:
    url = url or os.environ.get("AURELION_API_URL") or config.current
    if not url:
        typer.echo(
            "Name the backplane, e.g. `al auth login https://backplane.example`.",
            err=True,
        )
        raise typer.Exit(1)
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
                typer.echo(
                    f"Signing in to {url} at {issuer}. If the browser does not open, go to:\n{link}"
                )
                webbrowser.open(link)
                code = server.wait_for_code(state, WAIT_SECONDS)
                login = exchange_code(
                    client,
                    issuer=issuer,
                    code=code,
                    redirect_uri=server.redirect_uri,
                    pkce=pkce,
                )
    except LoginError as err:
        typer.echo(str(err), err=True)
        raise typer.Exit(1) from None
    except httpx.HTTPError as err:
        typer.echo(f"Couldn't reach {err.request.url.host}: {err}", err=True)
        raise typer.Exit(1) from None
    config = store.load()
    config.backplanes[url] = login
    config.current = url
    store.save(config)
    typer.echo(f"Signed in to {url} as {login.username}.")


@app.command("list")
def list_():
    """The backplanes signed in to; * marks the current one."""
    config = store.load()
    if not config.backplanes:
        typer.echo("No backplanes yet. Run `al auth login <address>`.")
        return
    now = time.time()
    width = max(len(url) for url in config.backplanes)
    for url, login in sorted(config.backplanes.items()):
        mark = "*" if url == config.current else " "
        until = datetime.fromtimestamp(login.expires_at).strftime("%Y-%m-%d %H:%M")
        state = (
            f"until {until}"
            if login.good(now)
            else f"ended {until}, run `al auth login {url}`"
        )
        typer.echo(f"{mark} {url:<{width}}  {login.username}  {state}")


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
        typer.echo(f"{url} is not known. Run `al auth login {url}`.", err=True)
        raise typer.Exit(1)
    config.current = url
    store.save(config)
    typer.echo(f"Commands now talk to {url}.")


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
        typer.echo(f"Not signed in to {url}.")
        return
    if config.current == url:
        config.current = None
    store.save(config)
    typer.echo(f"Signed out of {url}.")
