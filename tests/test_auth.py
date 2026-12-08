"""`al auth`: tokens go only where they were taken for; the browser's and the backplane's answers are checked."""

import base64
import json
import threading

import httpx
import pytest
from typer.testing import CliRunner

from al.auth import store
from al.auth.signin import (
    CallbackServer,
    LoginError,
    Pkce,
    discover_issuer,
    exchange_code,
)
from al.auth.store import Config, Login, SessionAuth
from main import app

NOW = 1_000_000.0
TEST = "https://backplane.aurelion.test"
PROD = "https://backplane.prod.example"


def _login(token: str, expires_at: float = NOW + 3600) -> Login:
    return Login(
        issuer="https://glyph.example",
        access_token=token,
        expires_at=expires_at,
        username="alice",
    )


def _sent_authorization(config: Config, url: str) -> str | None:
    seen: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("Authorization"))
        return httpx.Response(200, json={})

    auth = SessionAuth(load=lambda: config, now=lambda: NOW)
    with httpx.Client(transport=httpx.MockTransport(handler), auth=auth) as client:
        client.get(url)
    return seen[0]


TWO = Config(current=TEST, backplanes={TEST: _login("t-test"), PROD: _login("t-prod")})


def test_each_backplane_gets_its_own_token():
    assert _sent_authorization(TWO, f"{TEST}/api/v0/estate") == "Bearer t-test"
    assert _sent_authorization(TWO, f"{PROD}/api/v0/estate") == "Bearer t-prod"


@pytest.mark.parametrize(
    "url",
    [
        "https://registry.example/v2/",
        "http://backplane.aurelion.test/api/v0/estate",
        "https://backplane.aurelion.test:8443/api/v0/estate",
        "https://backplane.aurelion.test.evil.example/api/v0/estate",
    ],
)
def test_a_token_never_goes_anywhere_else(url):
    assert _sent_authorization(TWO, url) is None


def test_an_ended_sign_in_sends_no_token():
    config = Config(current=TEST, backplanes={TEST: _login("t1", expires_at=NOW + 10)})
    assert _sent_authorization(config, f"{TEST}/api/v0/estate") is None


def test_the_kept_config_is_readable_only_by_its_owner(tmp_path):
    path = tmp_path / "cli.json"
    store.save(TWO, path)
    assert store.load(path) == TWO
    assert path.stat().st_mode & 0o077 == 0


def _metadata(body: dict | None, status: int = 200):
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == f"{TEST}/.well-known/oauth-protected-resource"
        return (
            httpx.Response(status, json=body)
            if body is not None
            else httpx.Response(status, text="no")
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        return discover_issuer(client, TEST + "/")


def test_the_backplane_names_where_to_sign_in():
    issuer = _metadata(
        {"resource": TEST, "authorization_servers": ["https://glyph.aurelion.test/"]}
    )
    assert issuer == "https://glyph.aurelion.test"


def test_metadata_for_another_address_is_refused():
    with pytest.raises(LoginError, match="describes itself"):
        _metadata(
            {
                "resource": "https://evil.example",
                "authorization_servers": ["https://evil.example"],
            }
        )


def test_a_server_that_is_no_backplane_is_told():
    with pytest.raises(LoginError, match="is it a backplane"):
        _metadata(None, status=404)


def _browser_returns(server: CallbackServer, query: str) -> None:
    def go() -> None:
        httpx.get(f"{server.redirect_uri}?{query}")

    threading.Thread(target=go, daemon=True).start()


def test_the_browser_brings_the_code_back():
    with CallbackServer() as server:
        _browser_returns(server, "code=c1&state=s1")
        assert server.wait_for_code("s1", timeout=5) == "c1"


def test_an_answer_for_another_sign_in_is_refused():
    with CallbackServer() as server:
        _browser_returns(server, "code=c1&state=forged")
        with pytest.raises(LoginError, match="another sign-in"):
            server.wait_for_code("s1", timeout=5)


def test_a_refusal_from_glyph_is_told():
    with CallbackServer() as server:
        _browser_returns(server, "error=access_denied&state=s1")
        with pytest.raises(LoginError, match="access_denied"):
            server.wait_for_code("s1", timeout=5)


def _id_token(claims: dict) -> str:
    payload = (
        base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
    )
    return f"h.{payload}.s"


def _exchange(handler) -> Login:
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        return exchange_code(
            client,
            issuer="https://glyph.aurelion.test",
            code="c1",
            redirect_uri="http://127.0.0.1:5000/callback",
            pkce=Pkce("v1", "ch"),
            now=lambda: NOW,
        )


def test_the_code_is_traded_for_a_token():
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://glyph.aurelion.test/token"
        form = dict(httpx.QueryParams(request.content.decode()))
        assert form["code_verifier"] == "v1"
        assert form["redirect_uri"] == "http://127.0.0.1:5000/callback"
        body = {
            "access_token": "t1",
            "expires_in": 600,
            "id_token": _id_token({"preferred_username": "alice"}),
        }
        return httpx.Response(200, json=body)

    login = _exchange(handler)
    assert (login.access_token, login.username, login.expires_at) == (
        "t1",
        "alice",
        NOW + 600,
    )


def test_a_refused_code_keeps_nothing():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": "invalid_grant"})

    with pytest.raises(LoginError, match="invalid_grant"):
        _exchange(handler)


@pytest.fixture
def kept(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    store.save(
        Config(
            current=TEST, backplanes={TEST: _login("t-test"), PROD: _login("t-prod")}
        )
    )


def test_use_switches_only_to_a_known_backplane(kept):
    runner = CliRunner()
    assert runner.invoke(app, ["auth", "use", "https://unknown.example"]).exit_code == 1
    assert store.load().current == TEST
    assert runner.invoke(app, ["auth", "use", PROD + "/"]).exit_code == 0
    assert store.load().current == PROD


def test_logout_of_the_current_backplane_leaves_none_current(kept):
    result = CliRunner().invoke(app, ["auth", "logout"])
    assert result.exit_code == 0, result.output
    config = store.load()
    assert config.current is None and list(config.backplanes) == [PROD]
