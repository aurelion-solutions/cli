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


_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark">
<title>{title} · Aurelion CLI</title>
<style>
  body {{ margin: 0; min-height: 100vh; display: grid; place-items: center;
    background: #242424; color: #c9c9c9;
    font: 15px/1.5 Inter, system-ui, -apple-system, "Segoe UI", sans-serif; }}
  main {{ width: min(380px, calc(100vw - 48px)); padding: 40px 32px 32px; text-align: center;
    background: #2e2e2e; border: 1px solid #424242; border-radius: 12px; }}
  .mark {{ width: 56px; height: 56px; margin: 0 auto 20px; border-radius: 50%;
    display: grid; place-items: center; background: {tint}; }}
  .mark svg {{ width: 28px; height: 28px; stroke: {color}; stroke-width: 2.5; fill: none;
    stroke-linecap: round; stroke-linejoin: round; }}
  h1 {{ margin: 0 0 8px; font-size: 20px; font-weight: 600; color: #f0f0f0; }}
  p {{ margin: 0; color: #a0a0a0; }}
  footer {{ margin-top: 28px; padding-top: 16px; border-top: 1px solid #3b3b3b;
    font-size: 12px; letter-spacing: .04em; color: #696969; }}
  kbd {{ font: 13px ui-monospace, SFMono-Regular, Menlo, monospace; color: #c9c9c9;
    background: #242424; border: 1px solid #424242; border-radius: 4px; padding: 1px 6px; }}
</style></head>
<body><main>
  <div class="mark"><svg viewBox="0 0 24 24">{icon}</svg></div>
  <h1>{title}</h1>
  <p>{text}</p>
  <footer>AURELION CLI · <kbd>al auth</kbd></footer>
</main></body></html>
"""

_SIGNED_IN = {
    "title": "Signed in",
    "text": "You can close this tab and go back to the terminal.",
    "icon": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "color": "#40c057",
    "tint": "rgba(64, 192, 87, .15)",
}
_NOT_SIGNED_IN = {
    "title": "Not signed in",
    "text": "The sign-in did not finish. The terminal says why.",
    "icon": '<path d="M7 7l10 10M17 7L7 17"/>',
    "color": "#fa5252",
    "tint": "rgba(250, 82, 82, .15)",
}


class _Callback(BaseHTTPRequestHandler):
    server: "CallbackServer"

    def do_GET(self) -> None:
        parts = urlsplit(self.path)
        if parts.path != CALLBACK_PATH:
            self.send_error(404)
            return
        self.server.answer = {k: v[0] for k, v in parse_qs(parts.query).items()}
        page = _SIGNED_IN if "code" in self.server.answer else _NOT_SIGNED_IN
        body = _PAGE.format(**page).encode()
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
