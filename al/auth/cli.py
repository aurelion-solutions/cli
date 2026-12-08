"""`al auth`: signing in to a backplane through the browser."""

import os
import secrets
import time
import webbrowser
from datetime import datetime

import httpx
import typer

from al.auth.session import (
    CallbackServer,
    LoginError,
    authorize_url,
    exchange_code,
    forget_session,
    load_session,
    new_pkce,
    save_session,
)
from al.config import base_url_option, httpx_client

app = typer.Typer(help="Sign in to a backplane through the browser.")

WAIT_SECONDS = 300


@app.command()
def login(
    base_url: str = base_url_option(),
    issuer: str = typer.Option(
        os.environ.get("AURELION_ISSUER", "http://localhost:8100"),
        "--issuer",
        envvar="AURELION_ISSUER",
        help="Where to sign in: the backplane's issuer (Glyph)",
    ),
):
    """Open the browser to sign in and keep the token for the backplane."""
    pkce = new_pkce()
    state = secrets.token_urlsafe(16)
    with CallbackServer() as server:
        url = authorize_url(issuer, server.redirect_uri, pkce, state)
        typer.echo(
            f"Opening the browser to sign in. If it does not open, go to:\n{url}"
        )
        webbrowser.open(url)
        try:
            code = server.wait_for_code(state, WAIT_SECONDS)
            with httpx_client() as client:
                session = exchange_code(
                    client,
                    url=base_url,
                    issuer=issuer,
                    code=code,
                    redirect_uri=server.redirect_uri,
                    pkce=pkce,
                )
        except LoginError as err:
            typer.echo(str(err), err=True)
            raise typer.Exit(1) from None
        except httpx.HTTPError as err:
            typer.echo(f"Couldn't reach {issuer}: {err}", err=True)
            raise typer.Exit(1) from None
    save_session(session)
    typer.echo(f"Signed in to {session.url} as {session.username}.")


@app.command()
def logout():
    """Forget the kept token."""
    if forget_session():
        typer.echo("Signed out.")
    else:
        typer.echo("Not signed in.")


@app.command()
def status():
    """Who is signed in, to which backplane, and until when."""
    session = load_session()
    if session is None:
        typer.echo("Not signed in. Run `al auth login`.")
        raise typer.Exit(1)
    until = datetime.fromtimestamp(session.expires_at).strftime("%Y-%m-%d %H:%M")
    if not session.good(time.time()):
        typer.echo(
            f"The sign-in to {session.url} as {session.username} ended at {until}. Run `al auth login`."
        )
        raise typer.Exit(1)
    typer.echo(f"Signed in to {session.url} as {session.username} until {until}.")
