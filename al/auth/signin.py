"""Signing a person in to a backplane from the command line.

The backplane names its issuer (Glyph) in its protected-resource metadata
(RFC 9728). The person signs in there in the browser: the OAuth
authorization-code flow with PKCE as the public client ``cli``, the
browser coming back to a port of 127.0.0.1 that ``al`` listens on for that
one sign-in.
"""

import base64
import hashlib
import json
import secrets
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

from al.auth.store import Login, normalize

CLIENT_ID = "cli"
SCOPE = "openid profile backplane:read backplane:write"
CALLBACK_PATH = "/callback"
METADATA_PATH = "/.well-known/oauth-protected-resource"


class LoginError(Exception):
    """The sign-in did not end with a token; the message says why."""


def discover_issuer(client: httpx.Client, url: str) -> str:
    """The issuer the backplane at url takes tokens from."""
    url = normalize(url)
    response = client.get(url + METADATA_PATH)
    try:
        body = response.json()
    except ValueError:
        body = None
    if response.is_error or not isinstance(body, dict):
        raise LoginError(
            f"{url} does not say where to sign in (HTTP {response.status_code}); is it a backplane?"
        )
    if body.get("resource") != url:
        raise LoginError(
            f"{url} describes itself as {body.get('resource')!r}; give its address exactly."
        )
    servers = body.get("authorization_servers")
    if not isinstance(servers, list) or not servers or not isinstance(servers[0], str):
        raise LoginError(f"{url} names no issuer to sign in at.")
    return normalize(servers[0])


@dataclass(frozen=True)
class Pkce:
    verifier: str
    challenge: str


def new_pkce() -> Pkce:
    verifier = secrets.token_urlsafe(32)
    digest = hashlib.sha256(verifier.encode()).digest()
    return Pkce(verifier, base64.urlsafe_b64encode(digest).rstrip(b"=").decode())


def authorize_url(issuer: str, redirect_uri: str, pkce: Pkce, state: str) -> str:
    query = urlencode(
        {
            "response_type": "code",
            "client_id": CLIENT_ID,
            "redirect_uri": redirect_uri,
            "scope": SCOPE,
            "state": state,
            "code_challenge": pkce.challenge,
            "code_challenge_method": "S256",
        }
    )
    return f"{issuer}/authorize?{query}"


_PAGE = (
    "<!doctype html><meta charset=utf-8><title>Aurelion CLI</title>"
    "<body style='font-family:sans-serif;padding:2em'><p>{}</p></body>"
)


class _Callback(BaseHTTPRequestHandler):
    server: "CallbackServer"

    def do_GET(self) -> None:
        parts = urlsplit(self.path)
        if parts.path != CALLBACK_PATH:
            self.send_error(404)
            return
        self.server.answer = {k: v[0] for k, v in parse_qs(parts.query).items()}
        text = (
            "Signed in. You can close this tab and go back to the terminal."
            if "code" in self.server.answer
            else "The sign-in did not finish. The terminal says why."
        )
        body = _PAGE.format(text).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args: object) -> None:
        pass


class CallbackServer(HTTPServer):
    """Listens on a free port of 127.0.0.1 for the browser coming back."""

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _Callback)
        self.answer: dict[str, str] | None = None

    @property
    def redirect_uri(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}{CALLBACK_PATH}"

    def wait_for_code(self, state: str, timeout: float, now=time.monotonic) -> str:
        deadline = now() + timeout
        while self.answer is None:
            left = deadline - now()
            if left <= 0:
                raise LoginError(
                    "No answer from the browser in time; run `al auth login` again."
                )
            self.timeout = left
            self.handle_request()
        answer = self.answer
        if answer.get("state") != state:
            raise LoginError(
                "The browser came back with another sign-in's answer; nothing was kept."
            )
        if "error" in answer:
            why = answer.get("error_description") or answer["error"]
            raise LoginError(f"The sign-in was refused: {why}.")
        code = answer.get("code")
        if not code:
            raise LoginError("The browser came back without a code.")
        return code


def _claims(jwt: str) -> dict:
    """The payload of a JWT, unverified: only for showing who signed in."""
    try:
        payload = jwt.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (IndexError, ValueError):
        return {}


def exchange_code(
    client: httpx.Client,
    *,
    issuer: str,
    code: str,
    redirect_uri: str,
    pkce: Pkce,
    now=time.time,
) -> Login:
    """Trades the code the browser brought back for a token."""
    response = client.post(
        f"{issuer}/token",
        data={
            "grant_type": "authorization_code",
            "client_id": CLIENT_ID,
            "redirect_uri": redirect_uri,
            "code": code,
            "code_verifier": pkce.verifier,
        },
    )
    try:
        body = response.json()
    except ValueError:
        body = {}
    if not isinstance(body, dict):
        body = {}
    token = body.get("access_token")
    if response.is_error or not isinstance(token, str):
        error = body.get("error")
        why = error if isinstance(error, str) else f"HTTP {response.status_code}"
        raise LoginError(f"The sign-in was refused: {why}.")
    id_token = body.get("id_token")
    claims = _claims(id_token) if isinstance(id_token, str) else {}
    username = claims.get("preferred_username") or claims.get("sub") or "unknown"
    expires_in = body.get("expires_in")
    if not isinstance(expires_in, int | float):
        expires_in = 3600
    return Login(
        issuer=issuer,
        access_token=token,
        expires_at=now() + expires_in,
        username=str(username),
    )
