"""`al auth`: the token goes only where it was taken for, the browser's answer is checked."""

import base64
import json
import threading

import httpx
import pytest

from al.auth.session import (
    CallbackServer,
    LoginError,
    Pkce,
    Session,
    SessionAuth,
    exchange_code,
    load_session,
    save_session,
)

NOW = 1_000_000.0


def _session(expires_at: float = NOW + 3600) -> Session:
    return Session(
        url="https://backplane.aurelion.test",
        issuer="https://glyph.aurelion.test",
        access_token="t1",
        expires_at=expires_at,
        username="alice",
    )


def _sent_authorization(session: Session | None, url: str) -> str | None:
    seen: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("Authorization"))
        return httpx.Response(200, json={})

    auth = SessionAuth(load=lambda: session, now=lambda: NOW)
    with httpx.Client(transport=httpx.MockTransport(handler), auth=auth) as client:
        client.get(url)
    return seen[0]


def test_the_token_goes_to_the_backplane_it_was_taken_for():
    sent = _sent_authorization(
        _session(), "https://backplane.aurelion.test/api/v0/estate"
    )
    assert sent == "Bearer t1"


@pytest.mark.parametrize(
    "url",
    [
        "https://registry.example/v2/",
        "http://backplane.aurelion.test/api/v0/estate",
        "https://backplane.aurelion.test:8443/api/v0/estate",
        "https://backplane.aurelion.test.evil.example/api/v0/estate",
    ],
)
def test_the_token_never_goes_anywhere_else(url):
    assert _sent_authorization(_session(), url) is None


def test_an_ended_sign_in_sends_no_token():
    sent = _sent_authorization(
        _session(expires_at=NOW + 10), "https://backplane.aurelion.test/api/v0/estate"
    )
    assert sent is None


def test_the_kept_session_is_readable_only_by_its_owner(tmp_path):
    path = tmp_path / "session.json"
    save_session(_session(), path)
    assert load_session(path) == _session()
    assert path.stat().st_mode & 0o077 == 0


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


def _exchange(handler) -> Session:
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        return exchange_code(
            client,
            url="https://backplane.aurelion.test/",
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
        return httpx.Response(
            200,
            json={
                "access_token": "t1",
                "expires_in": 600,
                "id_token": _id_token({"preferred_username": "alice"}),
            },
        )

    session = _exchange(handler)
    assert (
        session.url,
        session.access_token,
        session.username,
        session.expires_at,
    ) == (
        "https://backplane.aurelion.test",
        "t1",
        "alice",
        NOW + 600,
    )


def test_a_refused_code_keeps_nothing():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": "invalid_grant"})

    with pytest.raises(LoginError, match="invalid_grant"):
        _exchange(handler)
