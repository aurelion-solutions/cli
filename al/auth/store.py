"""The backplanes `al` knows and the sign-in kept for each.

One file, ``cli.json`` in ``~/.config/aurelion`` (``$XDG_CONFIG_HOME`` if
set; the app directory on Windows), readable only by its owner: it holds
the tokens. ``current`` is the backplane a command talks to unless told
otherwise.
"""

import json
import os
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import typer

# A token this close to its end is not sent: the call would fail midway.
EARLY_SECONDS = 30


@dataclass(frozen=True)
class Login:
    issuer: str
    access_token: str
    expires_at: float
    username: str

    def good(self, now: float) -> bool:
        return self.expires_at > now + EARLY_SECONDS


@dataclass
class Config:
    current: str | None = None
    backplanes: dict[str, Login] = field(default_factory=dict)


def config_dir() -> Path:
    if sys.platform == "win32":
        return Path(typer.get_app_dir("aurelion"))
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "aurelion"


def config_path() -> Path:
    return config_dir() / "cli.json"


def normalize(url: str) -> str:
    """A backplane's address as kept: no trailing slash."""
    return url.strip().rstrip("/")


def load(path: Path | None = None) -> Config:
    """The kept config; a missing or unreadable file is an empty one."""
    path = path or config_path()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return Config(
            current=raw.get("current"),
            backplanes={
                url: Login(**login) for url, login in raw.get("backplanes", {}).items()
            },
        )
    except (OSError, ValueError, TypeError, AttributeError):
        return Config()


def save(config: Config, path: Path | None = None) -> None:
    """Writes the config whole, readable only by its owner."""
    path = path or config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(asdict(config), fh, indent=2)
    os.replace(tmp, path)


def _origin(url: str) -> tuple[str, str, int | None]:
    parts = urlsplit(url)
    port = parts.port or {"http": 80, "https": 443}.get(parts.scheme)
    return parts.scheme, (parts.hostname or ""), port


class SessionAuth(httpx.Auth):
    """Adds the kept token to a request for the backplane it was taken for.

    Any other address gets nothing: the token is a key to one backplane
    and must not leak to a registry, another backplane or another server.
    """

    def __init__(self, load=load, now=time.time) -> None:
        self._load = load
        self._now = now

    def auth_flow(self, request: httpx.Request):
        target = _origin(str(request.url))
        for url, login in self._load().backplanes.items():
            if _origin(url) == target and login.good(self._now()):
                request.headers["Authorization"] = f"Bearer {login.access_token}"
                break
        yield request
