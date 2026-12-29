"""The REST/GraphQL client: conditional requests, paging, errors."""

from __future__ import annotations

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import pytest
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.repo_radar.api import (
    API_URL,
    GRAPHQL_URL,
    GitHubAuthError,
    GitHubClient,
    GitHubError,
    GitHubPermissionError,
    GitHubRateLimitError,
    GitHubScopeError,
)


@pytest.fixture
def session(hass: HomeAssistant) -> aiohttp.ClientSession:
    """Return the session of Home Assistant (patched by the mocker)."""
    return async_get_clientsession(hass)


async def test_conditional_get(
    aioclient_mock: AiohttpClientMocker, session: aiohttp.ClientSession
) -> None:
    """A 304 returns the cached answer and is counted."""
    aioclient_mock.get(
        f"{API_URL}/user",
        json={"id": 1, "login": "octo"},
        headers={
            "ETag": '"abc"',
            "X-RateLimit-Remaining": "4999",
            "X-RateLimit-Limit": "5000",
            "X-OAuth-Scopes": "repo, notifications",
            "X-Poll-Interval": "120",
        },
    )
    client = GitHubClient(session, "t", "UA/1")
    resp = await client.get("/user")
    assert resp.changed and resp.data["login"] == "octo"
    assert client.rate.remaining == 4999 and client.rate.limit == 5000
    assert client.token_kind == "classic" and client.scopes == {"repo", "notifications"}
    assert client.poll_interval == 120
    headers = aioclient_mock.mock_calls[0][3]
    assert headers["Authorization"] == "Bearer t" and "If-None-Match" not in headers
    aioclient_mock.clear_requests()
    aioclient_mock.get(
        f"{API_URL}/user", status=304, headers={"X-RateLimit-Remaining": "4999"}
    )
    resp = await client.get("/user")
    assert not resp.changed and resp.data["login"] == "octo"
    assert aioclient_mock.mock_calls[0][3]["If-None-Match"] == '"abc"'
    assert client.not_modified == 1
    client.forget_conditional()
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{API_URL}/user", json={"id": 1, "login": "octo"})
    resp = await client.get("/user")
    assert resp.changed and "If-None-Match" not in aioclient_mock.mock_calls[0][3]


async def test_last_modified(
    aioclient_mock: AiohttpClientMocker, session: aiohttp.ClientSession
) -> None:
    """Without an ETag, Last-Modified is sent back."""
    aioclient_mock.get(
        f"{API_URL}/notifications?per_page=50",
        json=[],
        headers={"Last-Modified": "Thu, 01 Jan 2026 00:00:00 GMT"},
    )
    client = GitHubClient(session, "t", "UA/1")
    await client.get("/notifications", {"per_page": 50})
    await client.get("/notifications", {"per_page": 50})
    assert (
        aioclient_mock.mock_calls[1][3]["If-Modified-Since"]
        == "Thu, 01 Jan 2026 00:00:00 GMT"
    )
    assert client.token_kind == "fine_grained"


async def test_pages(
    aioclient_mock: AiohttpClientMocker, session: aiohttp.ClientSession
) -> None:
    """The Link header is followed."""
    aioclient_mock.get(
        f"{API_URL}/user/followers?per_page=100",
        json=[{"login": "a"}],
        headers={"Link": f'<{API_URL}/user/followers-page-2>; rel="next"'},
    )
    aioclient_mock.get(f"{API_URL}/user/followers-page-2", json=[{"login": "b"}])
    client = GitHubClient(session, "t", "UA/1")
    items, changed = await client.get_pages("/user/followers")
    assert [i["login"] for i in items] == ["a", "b"] and changed


@pytest.mark.parametrize(
    ("status", "headers", "text", "error"),
    [
        (401, {}, "", GitHubAuthError),
        (403, {"Retry-After": "30"}, "", GitHubRateLimitError),
        (
            403,
            {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "0"},
            "",
            GitHubRateLimitError,
        ),
        (403, {}, "You have exceeded a secondary rate limit", GitHubRateLimitError),
        (429, {}, "", GitHubRateLimitError),
        (403, {}, "Resource not accessible", GitHubPermissionError),
        (404, {}, "", GitHubPermissionError),
        (500, {}, "", GitHubError),
    ],
)
async def test_errors(
    aioclient_mock: AiohttpClientMocker,
    session: aiohttp.ClientSession,
    status: int,
    headers: dict[str, str],
    text: str,
    error: type[Exception],
) -> None:
    """Status codes map to errors."""
    aioclient_mock.get(f"{API_URL}/x", status=status, headers=headers, text=text)
    client = GitHubClient(session, "t", "UA/1")
    with pytest.raises(error):
        await client.get("/x")


async def test_connection_error(
    aioclient_mock: AiohttpClientMocker, session: aiohttp.ClientSession
) -> None:
    """Network errors become GitHubError."""
    aioclient_mock.get(f"{API_URL}/x", exc=aiohttp.ClientError())
    aioclient_mock.post(GRAPHQL_URL, exc=TimeoutError())
    client = GitHubClient(session, "t", "UA/1")
    with pytest.raises(GitHubError):
        await client.get("/x")
    with pytest.raises(GitHubError):
        await client.graphql("query { viewer { login } }")


async def test_graphql(
    aioclient_mock: AiohttpClientMocker, session: aiohttp.ClientSession
) -> None:
    """Data is returned; partial errors are attached; full errors raise."""
    aioclient_mock.post(
        GRAPHQL_URL,
        json={"data": {"viewer": {"login": "o"}}, "errors": [{"type": "NOT_FOUND"}]},
        headers={"X-RateLimit-Remaining": "4990"},
    )
    client = GitHubClient(session, "t", "UA/1")
    data = await client.graphql("query", {"a": 1})
    assert data["viewer"]["login"] == "o" and data["_errors"]
    assert client.graphql_rate.remaining == 4990
    assert aioclient_mock.mock_calls[0][2] == {"query": "query", "variables": {"a": 1}}


@pytest.mark.parametrize(
    ("body", "error"),
    [
        ({"errors": [{"type": "RATE_LIMITED"}]}, GitHubRateLimitError),
        ({"errors": [{"type": "INSUFFICIENT_SCOPES"}]}, GitHubScopeError),
        ({"errors": [{"type": "FORBIDDEN"}]}, GitHubError),
        ([], GitHubError),
    ],
)
async def test_graphql_errors(
    aioclient_mock: AiohttpClientMocker,
    session: aiohttp.ClientSession,
    body: object,
    error: type[Exception],
) -> None:
    """GraphQL error answers raise."""
    aioclient_mock.post(GRAPHQL_URL, json=body)
    client = GitHubClient(session, "t", "UA/1")
    with pytest.raises(error):
        await client.graphql("query")


async def test_cache_is_bounded(
    aioclient_mock: AiohttpClientMocker, session: aiohttp.ClientSession
) -> None:
    """The ETag cache drops the oldest entry when full."""
    client = GitHubClient(session, "t", "UA/1")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr("custom_components.repo_radar.api.MAX_CACHE", 2)
        for n in range(3):
            aioclient_mock.get(f"{API_URL}/r{n}", json={}, headers={"ETag": f'"{n}"'})
            await client.get(f"/r{n}")
    assert len(client._cache) == 2
