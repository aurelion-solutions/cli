"""Signing a person in to a backplane from the command line.

The OAuth authorization-code flow with PKCE against the backplane's issuer
(Glyph), as the public client ``cli``. The browser comes back to a port of
127.0.0.1 that ``al`` listens on for that one sign-in. The token is kept in
``session.json`` beside the CLI's log and sent only to the backplane it was
taken for.
"""

import base64
import hashlib
import json
import os
import secrets
import time
from collections.abc import Generator
from dataclasses import asdict, dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
import typer

CLIENT_ID = "cli"
SCOPE = "openid profile backplane:read backplane:write"
CALLBACK_PATH = "/callback"
# A token this close to its end is not sent: the call would fail midway.
EARLY_SECONDS = 30


class LoginError(Exception):
    """The sign-in did not end with a token; the message says why."""


@dataclass(frozen=True)
class Session:
    url: str
    issuer: str
    access_token: str
    expires_at: float
    username: str

    def good(self, now: float) -> bool:
        return self.expires_at > now + EARLY_SECONDS


def session_path() -> Path:
    return Path(typer.get_app_dir("aurelion")) / "session.json"


def load_session(path: Path | None = None) -> Session | None:
    path = path or session_path()
    try:
        return Session(**json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return None


def save_session(session: Session, path: Path | None = None) -> None:
    path = path or session_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(asdict(session), fh)


def forget_session(path: Path | None = None) -> bool:
    path = path or session_path()
    try:
        path.unlink()
    except FileNotFoundError:
        return False
    return True


def _origin(url: str) -> tuple[str, str, int | None]:
    parts = urlsplit(url)
    port = parts.port or {"http": 80, "https": 443}.get(parts.scheme)
    return parts.scheme, (parts.hostname or ""), port


class SessionAuth(httpx.Auth):
    """Adds the kept token to requests for the backplane it was taken for.

    Any other address gets nothing: the token is a key to the backplane
    and must not leak to a registry or another server.
    """

    def __init__(self, load=load_session, now=time.time) -> None:
        self._load = load
        self._now = now

    def auth_flow(
        self, request: httpx.Request
    ) -> Generator[httpx.Request, httpx.Response]:
        session = self._load()
        if (
            session is not None
            and session.good(self._now())
            and _origin(str(request.url)) == _origin(session.url)
        ):
            request.headers["Authorization"] = f"Bearer {session.access_token}"
        yield request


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
    return f"{issuer.rstrip('/')}/authorize?{query}"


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
    url: str,
    issuer: str,
    code: str,
    redirect_uri: str,
    pkce: Pkce,
    now=time.time,
) -> Session:
    """Trades the code the browser brought back for a token."""
    response = client.post(
        f"{issuer.rstrip('/')}/token",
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
        why = (
            body.get("error")
            if isinstance(body.get("error"), str)
            else f"HTTP {response.status_code}"
        )
        raise LoginError(f"The sign-in was refused: {why}.")
    id_token = body.get("id_token")
    claims = _claims(id_token) if isinstance(id_token, str) else {}
    username = claims.get("preferred_username") or claims.get("sub") or "unknown"
    expires_in = body.get("expires_in")
    if not isinstance(expires_in, int | float):
        expires_in = 3600
    return Session(
        url=url.rstrip("/"),
        issuer=issuer.rstrip("/"),
        access_token=token,
        expires_at=now() + expires_in,
        username=str(username),
    )
