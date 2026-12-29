"""Fixtures for Repo Radar tests.

All data is synthetic: made-up accounts (octo-owner, alice, bob, carol),
example repositories and ids. Nothing is read from GitHub.
"""

from __future__ import annotations

from collections.abc import Generator
import copy
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import patch

from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.repo_radar.api import (
    GitHubPermissionError,
    RateLimit,
    Response,
)
from custom_components.repo_radar.const import (
    CATEGORIES,
    CONF_CATEGORIES,
    CONF_TOKEN,
    DOMAIN,
)

TOKEN = "ghp_test0123456789abcdefghijklmnopqrstuv"
LOGIN = "octo-owner"
USER_ID = 1234567
NOW = datetime.now(UTC)


def iso(delta_minutes: float = 0) -> str:
    """Return an ISO time relative to now."""
    return (NOW + timedelta(minutes=delta_minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: Any) -> None:
    """Enable custom integrations."""


def repo(name: str, rid: int, **over: Any) -> dict[str, Any]:
    """Return a repository node as the account query returns it."""
    data: dict[str, Any] = {
        "databaseId": rid,
        "nameWithOwner": f"{LOGIN}/{name}",
        "url": f"https://github.com/{LOGIN}/{name}",
        "isPrivate": False,
        "isArchived": False,
        "isFork": False,
        "pushedAt": iso(-60),
        "hasDiscussionsEnabled": True,
        "defaultBranchRef": {"name": "main"},
        "stargazerCount": 9,
        "forkCount": 1,
        "watchers": {"totalCount": 2, "nodes": [{"login": LOGIN}, {"login": "alice"}]},
        "issues": {"totalCount": 1},
        "pullRequests": {"totalCount": 1},
        "stargazers": {
            "edges": [
                {
                    "starredAt": iso(-3000),
                    "node": {"__typename": "User", "login": "alice"},
                }
            ]
        },
        "forks": {
            "nodes": [
                {
                    "nameWithOwner": f"alice/{name}",
                    "url": f"https://github.com/alice/{name}",
                    "createdAt": iso(-2000),
                    "owner": {"login": "alice"},
                }
            ]
        },
        "discussions": {
            "totalCount": 1,
            "nodes": [
                {
                    "number": 3,
                    "title": "Ideas",
                    "url": f"https://github.com/{LOGIN}/{name}/discussions/3",
                    "createdAt": iso(-5000),
                    "author": {"__typename": "User", "login": "bob"},
                    "isAnswered": False,
                    "answer": None,
                    "comments": {
                        "totalCount": 1,
                        "nodes": [
                            {
                                "url": "u",
                                "createdAt": iso(-4000),
                                "author": {"__typename": "User", "login": "bob"},
                            }
                        ],
                    },
                }
            ],
        },
    }
    data.update(over)
    return data


def contribution(**over: Any) -> dict[str, Any]:
    """Return an own pull request in another repository."""
    data: dict[str, Any] = {
        "__typename": "PullRequest",
        "id": "PR_1",
        "number": 42,
        "title": "Add example integration",
        "url": "https://github.com/example-org/catalog/pull/42",
        "state": "OPEN",
        "merged": False,
        "isDraft": False,
        "updatedAt": iso(-100),
        "repository": {"nameWithOwner": "example-org/catalog"},
        "labels": {"nodes": [{"name": "new"}]},
        "comments": {
            "totalCount": 1,
            "nodes": [
                {
                    "url": "c1",
                    "createdAt": iso(-200),
                    "author": {"__typename": "User", "login": LOGIN},
                }
            ],
        },
        "reviews": {"totalCount": 0, "nodes": []},
        "timelineItems": {"nodes": []},
    }
    data.update(over)
    return data


class Scenario:
    """A fake GitHub account; tests change it between polls."""

    def __init__(self) -> None:
        """Build the default account."""
        self.repos = [repo("alpha", 1), repo("beta", 2, isPrivate=True)]
        self.followers = ["alice", "bob"]
        self.following = ["carol"]
        self.search = [contribution()]
        self.starred = [
            {
                "nameWithOwner": "example-org/tool",
                "url": "https://github.com/example-org/tool",
                "latestRelease": {
                    "tagName": "v1.0.0",
                    "name": "1.0.0",
                    "url": "https://github.com/example-org/tool/releases/tag/v1.0.0",
                    "publishedAt": iso(-9000),
                },
            }
        ]
        self.events: dict[str, list[dict[str, Any]]] = {
            f"{LOGIN}/alpha": [self.event(100, "PushEvent", "octo-owner", {})],
            f"{LOGIN}/beta": [],
        }
        self.received: list[dict[str, Any]] = [
            self.event(
                500,
                "WatchEvent",
                "carol",
                {"action": "started"},
                repo_name="example-org/old",
            )
        ]
        self.notifications: list[dict[str, Any]] = [self.thread("1", "subscribed")]
        self.runs: dict[str, list[dict[str, Any]]] = {
            f"{LOGIN}/alpha": [self.run(10, "success")],
            f"{LOGIN}/beta": [self.run(20, "success")],
        }
        self.alerts: dict[str, list[dict[str, Any]]] = {}
        self.denied: set[str] = set()
        self.items: dict[tuple[str, int], dict[str, Any]] = {}
        self.calls: list[str] = []

    @staticmethod
    def event(
        eid: int,
        kind: str,
        actor: str,
        payload: dict[str, Any],
        repo_name: str | None = None,
        minutes: float = -1,
    ) -> dict[str, Any]:
        """Return an entry of an events feed."""
        return {
            "id": str(eid),
            "type": kind,
            "actor": {"login": actor},
            "repo": {"name": repo_name or f"{LOGIN}/alpha"},
            "payload": payload,
            "created_at": iso(minutes),
        }

    @staticmethod
    def thread(tid: str, reason: str, minutes: float = -10) -> dict[str, Any]:
        """Return a notification thread."""
        return {
            "id": tid,
            "unread": True,
            "reason": reason,
            "updated_at": iso(minutes),
            "subject": {
                "title": f"Thread {tid}",
                "url": f"https://api.github.com/repos/example-org/catalog/pulls/{tid}",
                "type": "PullRequest",
            },
            "repository": {
                "full_name": "example-org/catalog",
                "html_url": "https://github.com/example-org/catalog",
            },
        }

    @staticmethod
    def run(rid: int, conclusion: str) -> dict[str, Any]:
        """Return a completed workflow run on main."""
        return {
            "id": rid,
            "name": "Validate",
            "workflow_id": 7,
            "status": "completed",
            "conclusion": conclusion,
            "head_branch": "main",
            "event": "push",
            "run_number": rid,
            "html_url": f"https://github.com/{LOGIN}/alpha/actions/runs/{rid}",
            "actor": {"login": LOGIN},
        }


class FakeClient:
    """Stands in for GitHubClient."""

    def __init__(self, scenario: Scenario) -> None:
        """Remember the scenario."""
        self.s = scenario
        self.rate = RateLimit(5000, 4900, 1_900_000_000, 100)
        self.graphql_rate = RateLimit(5000, 4990, 1_900_000_000, 10)
        self.scopes: frozenset[str] | None = frozenset({"notifications", "repo"})
        self.requests = 0
        self.not_modified = 0
        self.poll_interval = 0
        self._last: dict[str, Any] = {}

    @property
    def token_kind(self) -> str:
        """Return the kind of token."""
        return "classic" if self.scopes is not None else "fine_grained"

    def forget_conditional(self) -> None:
        """Forget what was served (the next answer counts as changed)."""
        self._last.clear()

    def _resp(self, key: str, data: Any) -> Response:
        changed = self._last.get(key) != data
        self._last[key] = copy.deepcopy(data)
        if not changed:
            self.not_modified += 1
        return Response(copy.deepcopy(data), {}, changed)

    async def graphql(
        self, query: str, variables: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Answer the account query or the items query."""
        self.requests += 1
        self.s.calls.append("graphql")
        variables = variables or {}
        if query.startswith("query Items"):
            out: dict[str, Any] = {}
            for index, full in enumerate(sorted({k[0] for k in self.s.items})):
                node: dict[str, Any] = {"nameWithOwner": full}
                for (r, n), item in self.s.items.items():
                    if r == full:
                        node[f"i{n}"] = item
                out[f"r{index}"] = node
            # the query orders repositories as they were asked; rebuild that order
            return out
        repos = copy.deepcopy(self.s.repos)
        if not variables.get("withDiscussions"):
            for r in repos:
                r.pop("discussions", None)
        data: dict[str, Any] = {
            "viewer": {
                "login": LOGIN,
                "databaseId": USER_ID,
                "url": f"https://github.com/{LOGIN}",
                "followers": {"totalCount": len(self.s.followers)},
                "following": {"totalCount": len(self.s.following)},
                "repositories": {
                    "totalCount": len(repos),
                    "pageInfo": {"hasNextPage": False, "endCursor": None},
                    "nodes": repos,
                },
            }
        }
        if variables.get("withStarred"):
            data["viewer"]["starredRepositories"] = {
                "nodes": copy.deepcopy(self.s.starred)
            }
        if variables.get("withSearch"):
            data["search"] = {
                "issueCount": len(self.s.search),
                "nodes": copy.deepcopy(self.s.search),
            }
        return data

    async def get(
        self, path: str, params: dict[str, Any] | None = None, accept: str | None = None
    ) -> Response:
        """Answer REST reads."""
        self.requests += 1
        self.s.calls.append(path)
        for denied in self.s.denied:
            if denied in path:
                raise GitHubPermissionError("HTTP 403")
        if path == "/user":
            return self._resp(path, {"id": USER_ID, "login": LOGIN})
        if path.endswith("/events") and path.startswith("/repos/"):
            full = path[len("/repos/") : -len("/events")]
            return self._resp(
                path, sorted(self.s.events.get(full, []), key=lambda e: -int(e["id"]))
            )
        if path.endswith("/received_events"):
            return self._resp(
                path, sorted(self.s.received, key=lambda e: -int(e["id"]))
            )
        if path.endswith("/actions/runs"):
            full = path[len("/repos/") : -len("/actions/runs")]
            return self._resp(
                path,
                {
                    "workflow_runs": sorted(
                        self.s.runs.get(full, []), key=lambda r: -r["id"]
                    )
                },
            )
        raise GitHubPermissionError(f"HTTP 404 {path}")

    async def get_pages(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        max_pages: int = 10,
        accept: str | None = None,
    ) -> tuple[list[Any], bool]:
        """Answer list reads."""
        self.requests += 1
        self.s.calls.append(path)
        for denied in self.s.denied:
            if denied in path:
                raise GitHubPermissionError("HTTP 403")
        if path == "/user/followers":
            data: list[Any] = [{"login": f} for f in self.s.followers]
        elif path == "/user/following":
            data = [{"login": f} for f in self.s.following]
        elif path == "/notifications":
            data = self.s.notifications
        elif "/alerts" in path:
            data = self.s.alerts.get(path, [])
        else:
            raise GitHubPermissionError(f"HTTP 404 {path}")
        resp = self._resp(path, data)
        return resp.data, resp.changed


@pytest.fixture
def scenario() -> Scenario:
    """Return a fresh scenario."""
    return Scenario()


@pytest.fixture
def client(scenario: Scenario) -> Generator[FakeClient]:
    """Patch the client everywhere it is created."""
    fake = FakeClient(scenario)
    with (
        patch("custom_components.repo_radar.GitHubClient", return_value=fake),
        patch(
            "custom_components.repo_radar.config_flow.GitHubClient",
            return_value=fake,
        ),
    ):
        yield fake


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    """Return a config entry with every category enabled."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=LOGIN,
        unique_id=str(USER_ID),
        data={CONF_TOKEN: TOKEN},
        options={CONF_CATEGORIES: list(CATEGORIES)},
    )
    entry.add_to_hass(hass)
    return entry
