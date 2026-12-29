"""Small asynchronous client for the REST and GraphQL APIs of GitHub.

Requests are made one after another (never in parallel), as the API best
practices ask. GET requests are conditional: the client keeps the ETag or
Last-Modified value of every URL and sends it back, so an unchanged answer is
a 304 that does not count against the rate limit.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
import time
from typing import Any

import aiohttp

API_URL = "https://api.github.com"
GRAPHQL_URL = f"{API_URL}/graphql"
API_VERSION = "2022-11-28"
TIMEOUT = aiohttp.ClientTimeout(total=30)
MAX_CACHE = 1000
_NEXT = re.compile(r'<([^>]+)>;\s*rel="next"')


class GitHubError(Exception):
    """GitHub could not be reached or returned an error."""


class GitHubAuthError(GitHubError):
    """The token is invalid, expired or revoked (401)."""


class GitHubPermissionError(GitHubError):
    """The token may not read this resource (403 without rate limit, 404)."""


class GitHubScopeError(GitHubError):
    """The token lacks an OAuth scope GitHub requires for a query."""


class GitHubRateLimitError(GitHubError):
    """A primary or secondary rate limit was hit."""

    def __init__(self, retry_after: float) -> None:
        """Remember how long to wait."""
        super().__init__(f"rate limited, retry after {retry_after:.0f} s")
        self.retry_after = retry_after


@dataclass
class RateLimit:
    """The latest rate limit headers of the REST API."""

    limit: int | None = None
    remaining: int | None = None
    reset: int | None = None
    used: int | None = None


@dataclass
class Response:
    """A JSON answer with its headers; ``changed`` is False after a 304."""

    data: Any
    headers: dict[str, str] = field(default_factory=dict)
    changed: bool = True


class GitHubClient:
    """Read-only access with one token."""

    def __init__(
        self, session: aiohttp.ClientSession, token: str, user_agent: str
    ) -> None:
        """Initialise the client."""
        self._session = session
        self._token = token
        self._user_agent = user_agent
        self._cache: dict[str, tuple[str | None, str | None, Any, dict[str, str]]] = {}
        self.rate = RateLimit()
        self.graphql_rate = RateLimit()
        self.scopes: frozenset[str] | None = None
        self.requests = 0
        self.not_modified = 0
        self.poll_interval = 60

    @property
    def token_kind(self) -> str:
        """Return 'classic' when GitHub reports OAuth scopes, else 'fine_grained'."""
        return "classic" if self.scopes is not None else "fine_grained"

    def forget_conditional(self) -> None:
        """Drop the stored ETag and Last-Modified values.

        Used after a failed poll: the answers it read were not taken over, so
        the next poll must get them again instead of a 304.
        """
        self._cache.clear()

    def _headers(self, accept: str | None) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token}",
            "Accept": accept or "application/vnd.github+json",
            "X-GitHub-Api-Version": API_VERSION,
            "User-Agent": self._user_agent,
        }

    def _note_rate(self, headers: dict[str, str], target: RateLimit) -> None:
        for name, attr in (
            ("x-ratelimit-limit", "limit"),
            ("x-ratelimit-remaining", "remaining"),
            ("x-ratelimit-reset", "reset"),
            ("x-ratelimit-used", "used"),
        ):
            value = headers.get(name)
            if value is not None and value.isdigit():
                setattr(target, attr, int(value))

    def _raise_for(self, status: int, headers: dict[str, str], text: str) -> None:
        if status == 401:
            raise GitHubAuthError("token rejected")
        if status in (403, 429):
            retry = headers.get("retry-after")
            if retry and retry.isdigit():
                raise GitHubRateLimitError(float(retry))
            if headers.get("x-ratelimit-remaining") == "0":
                reset = int(headers.get("x-ratelimit-reset", "0") or 0)
                raise GitHubRateLimitError(max(60.0, reset - time.time()))
            if "secondary rate limit" in text.lower() or status == 429:
                raise GitHubRateLimitError(60.0)
            raise GitHubPermissionError(f"HTTP {status}")
        if status in (404, 410, 451):
            raise GitHubPermissionError(f"HTTP {status}")
        if status >= 400:
            raise GitHubError(f"HTTP {status}")

    async def get(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        accept: str | None = None,
    ) -> Response:
        """GET a REST resource (conditional when it was read before)."""
        url = path if path.startswith("http") else f"{API_URL}{path}"
        if params:
            query = "&".join(f"{k}={v}" for k, v in params.items())
            url = f"{url}{'&' if '?' in url else '?'}{query}"
        headers = self._headers(accept)
        cached = self._cache.get(url)
        if cached is not None:
            etag, modified, _, _ = cached
            if etag:
                headers["If-None-Match"] = etag
            elif modified:
                headers["If-Modified-Since"] = modified
        self.requests += 1
        try:
            async with self._session.get(url, headers=headers, timeout=TIMEOUT) as resp:
                resp_headers = {k.lower(): v for k, v in resp.headers.items()}
                self._note_rate(resp_headers, self.rate)
                if "x-oauth-scopes" in resp_headers:
                    self.scopes = frozenset(
                        s.strip()
                        for s in resp_headers["x-oauth-scopes"].split(",")
                        if s.strip()
                    )
                poll = resp_headers.get("x-poll-interval", "")
                if poll.isdigit():
                    self.poll_interval = int(poll)
                if resp.status == 304 and cached is not None:
                    self.not_modified += 1
                    return Response(cached[2], {**cached[3], **resp_headers}, False)
                text = await resp.text()
                self._raise_for(resp.status, resp_headers, text)
                data = await resp.json(content_type=None) if text else None
        except (aiohttp.ClientError, TimeoutError) as err:
            raise GitHubError(f"cannot reach GitHub: {type(err).__name__}") from err
        etag = resp_headers.get("etag")
        modified = resp_headers.get("last-modified")
        if etag or modified:
            if len(self._cache) >= MAX_CACHE:
                self._cache.pop(next(iter(self._cache)))
            self._cache[url] = (etag, modified, data, resp_headers)
        return Response(data, resp_headers, True)

    async def get_pages(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        max_pages: int = 10,
        accept: str | None = None,
    ) -> tuple[list[Any], bool]:
        """GET all pages of a list; returns the items and whether any page changed."""
        items: list[Any] = []
        changed = False
        url: str | None = path
        page_params = {"per_page": 100, **(params or {})}
        for _ in range(max_pages):
            if url is None:
                break
            resp = await self.get(url, page_params, accept)
            page_params = {}
            changed = changed or resp.changed
            if isinstance(resp.data, list):
                items.extend(resp.data)
            match = _NEXT.search(resp.headers.get("link", ""))
            url = match.group(1) if match else None
        return items, changed

    async def graphql(
        self, query: str, variables: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Run a GraphQL query; partial data with errors is returned as is."""
        self.requests += 1
        try:
            async with self._session.post(
                GRAPHQL_URL,
                json={"query": query, "variables": variables or {}},
                headers=self._headers(None),
                timeout=TIMEOUT,
            ) as resp:
                resp_headers = {k.lower(): v for k, v in resp.headers.items()}
                self._note_rate(resp_headers, self.graphql_rate)
                text = await resp.text()
                self._raise_for(resp.status, resp_headers, text)
                body = await resp.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError) as err:
            raise GitHubError(f"cannot reach GitHub: {type(err).__name__}") from err
        if not isinstance(body, dict):
            raise GitHubError("unexpected GraphQL answer")
        errors = body.get("errors") or []
        if errors and not body.get("data"):
            kinds = {str(e.get("type", "")) for e in errors}
            if "RATE_LIMITED" in kinds:
                raise GitHubRateLimitError(60.0)
            if "INSUFFICIENT_SCOPES" in kinds:
                raise GitHubScopeError("token lacks a required scope")
            raise GitHubError(f"GraphQL error: {', '.join(sorted(kinds)) or 'unknown'}")
        data = body.get("data") or {}
        if errors:
            data["_errors"] = errors
        return data
