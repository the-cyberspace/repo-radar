"""The change detection itself, without Home Assistant."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from custom_components.repo_radar.api import (
    GitHubError,
    GitHubRateLimitError,
)
from custom_components.repo_radar.collector import (
    Collector,
    Options,
    _alert,
    _number_from,
    html_url,
    is_bot,
    parse_time,
)
from custom_components.repo_radar.const import CATEGORIES

from .conftest import LOGIN, FakeClient, Scenario, contribution, iso, repo

ALL = Options(frozenset(CATEGORIES), True, False, (10, 25, 100))


async def baseline(
    scenario: Scenario, options: Options = ALL
) -> tuple[Collector, FakeClient]:
    """Run two polls (the second one has the login for the search)."""
    client = FakeClient(scenario)
    collector = Collector(client, {})  # type: ignore[arg-type]
    for _ in range(2):
        _, acts = await collector.poll(options)
        assert acts == []
    return collector, client


def kinds(acts: list[Any]) -> list[tuple[str, str]]:
    """Return (category, event type) pairs."""
    return [(a.category, a.event_type) for a in acts]


def test_helpers() -> None:
    """Small helpers."""
    assert is_bot("renovate") and is_bot("x[bot]") and is_bot("y", "Bot")
    assert not is_bot("alice") and not is_bot(None)
    assert parse_time(None) is None and parse_time("nonsense") is None
    assert parse_time("2026-01-01T00:00:00Z") == datetime(2026, 1, 1, tzinfo=UTC)
    base = "https://api.github.com/repos/o/r"
    assert html_url(f"{base}/issues/1", "R") == "https://github.com/o/r/issues/1"
    assert html_url(f"{base}/pulls/2", "R") == "https://github.com/o/r/pull/2"
    assert html_url(f"{base}/commits/abc", "R") == "https://github.com/o/r/commit/abc"
    assert html_url(f"{base}/releases/9", "R") == "https://github.com/o/r/releases"
    assert (
        html_url(f"{base}/discussions/4", "R") == "https://github.com/o/r/discussions/4"
    )
    assert html_url(None, "R") == "R"
    assert _number_from(None) is None and _number_from("https://x/issues/7") == 7
    assert _number_from("https://x/issues/abc") is None
    code = _alert(
        "code_scanning",
        {
            "rule": {"security_severity_level": "HIGH", "description": "SQL"},
            "html_url": "u",
        },
    )
    assert code == {
        "kind": "code_scanning",
        "severity": "high",
        "summary": "SQL",
        "url": "u",
    }
    secret = _alert(
        "secret_scanning", {"secret_type_display_name": "Token", "html_url": "u"}
    )
    assert secret["summary"] == "Token" and secret["severity"] == "high"


async def test_repositories_lifecycle() -> None:
    """Created, renamed, archived, deleted."""
    scenario = Scenario()
    collector, _ = await baseline(scenario)
    scenario.repos.append(repo("gamma", 3))
    scenario.repos[0]["nameWithOwner"] = f"{LOGIN}/alpha2"
    scenario.repos[0]["isArchived"] = True
    scenario.repos[1]["isPrivate"] = False
    _, acts = await collector.poll(ALL)
    got = kinds(acts)
    for item in ("repo_created", "repo_renamed", "repo_archived", "repo_public"):
        assert ("repositories", item) in got
    scenario.repos = scenario.repos[1:]
    scenario.repos[0]["isPrivate"] = True
    _, acts = await collector.poll(ALL)
    assert ("repositories", "repo_deleted") in kinds(acts)
    assert ("repositories", "repo_private") in kinds(acts)


async def test_social_details() -> None:
    """Removed stars, account milestone, watcher changes above 100, follower milestone."""
    scenario = Scenario()
    collector, _ = await baseline(scenario)
    alpha = scenario.repos[0]
    alpha["stargazerCount"] = 8
    alpha["watchers"] = {"totalCount": 1, "nodes": [{"login": LOGIN}]}
    _, acts = await collector.poll(ALL)
    assert kinds(acts) == [("stars", "star_removed"), ("watchers", "watcher_removed")]
    alpha["stargazerCount"] = 30
    alpha["stargazers"]["edges"].append({"starredAt": iso(1), "node": {"login": LOGIN}})
    alpha["watchers"] = {"totalCount": 150, "nodes": []}
    scenario.followers += [f"f{i}" for i in range(8)]
    _, acts = await collector.poll(ALL)
    got = kinds(acts)
    assert ("stars", "star_added") not in got  # a star of your own
    assert got.count(("stars", "star_milestone")) == 2  # repository and account
    assert ("watchers", "watcher_added") in got
    assert ("followers", "follower_milestone") in got
    alpha["watchers"] = {"totalCount": 120, "nodes": []}
    _, acts = await collector.poll(ALL)
    assert kinds(acts) == [("watchers", "watcher_removed")]


async def test_many_followers_only_counted() -> None:
    """Above 2000 followers the list is not read."""
    scenario = Scenario()
    scenario.followers = [f"u{i}" for i in range(2001)]
    collector, _ = await baseline(scenario)
    assert "followers" not in collector.state
    assert "/user/followers" not in scenario.calls


async def test_discussions_created() -> None:
    """A new discussion by someone else; an old one that was updated is not new."""
    scenario = Scenario()
    collector, _ = await baseline(scenario)
    nodes = scenario.repos[0]["discussions"]["nodes"]
    nodes.insert(
        0,
        {
            "number": 9,
            "title": "Hi",
            "url": "u",
            "createdAt": iso(1),
            "author": {"login": "erin"},
            "isAnswered": False,
            "comments": {"totalCount": 0, "nodes": []},
        },
    )
    nodes.insert(
        0,
        {
            "number": 1,
            "title": "Old",
            "url": "u",
            "createdAt": iso(-9000),
            "author": {"login": "erin"},
            "isAnswered": False,
            "comments": {"totalCount": 4, "nodes": []},
        },
    )
    _, acts = await collector.poll(ALL)
    assert kinds(acts) == [("discussions", "discussion_created")]


async def test_contribution_transitions() -> None:
    """Closed, reopened, unlabeled, reviewed; your own actions are skipped."""
    scenario = Scenario()
    scenario.search.append(
        contribution(
            __typename="Issue",
            id="I_1",
            number=7,
            url="https://github.com/o/x/issues/7",
        )
    )
    collector, _ = await baseline(scenario)
    scenario.search = [
        contribution(
            state="CLOSED",
            labels={"nodes": []},
            reviews={
                "totalCount": 1,
                "nodes": [
                    {
                        "state": "CHANGES_REQUESTED",
                        "url": "r",
                        "author": {"login": "maint"},
                    }
                ],
            },
            timelineItems={
                "nodes": [
                    {"__typename": "ClosedEvent", "actor": {"login": "maint"}},
                    {"__typename": "UnlabeledEvent", "actor": {"login": "maint"}},
                ]
            },
        ),
        contribution(
            __typename="Issue",
            id="I_1",
            number=7,
            state="CLOSED",
            stateReason="COMPLETED",
            timelineItems={
                "nodes": [{"__typename": "ClosedEvent", "actor": {"login": LOGIN}}]
            },
        ),
    ]
    _, acts = await collector.poll(ALL)
    assert kinds(acts) == [
        ("contributions", "closed"),
        ("contributions", "unlabeled"),
        ("contributions", "reviewed"),
    ]
    assert acts[2].extra["review_state"] == "changes_requested"
    scenario.search[0]["state"] = "OPEN"
    scenario.search[0]["timelineItems"] = {"nodes": []}
    scenario.search = scenario.search[:1]
    _, acts = await collector.poll(ALL)
    assert kinds(acts) == [("contributions", "reopened")]
    assert "I_1" in collector.state["contributions"]  # kept after leaving the window


async def test_feed_extras() -> None:
    """Review comments, closed issues, title lookup failure, permission errors."""
    scenario = Scenario()
    collector, client = await baseline(scenario)
    scenario.events[f"{LOGIN}/alpha"] += [
        Scenario.event(
            150,
            "PullRequestReviewCommentEvent",
            "bob",
            {
                "action": "created",
                "pull_request": {"number": 4, "title": "T", "html_url": "h"},
                "comment": {"html_url": "c"},
            },
        ),
        Scenario.event(
            151,
            "IssuesEvent",
            "bob",
            {
                "action": "closed",
                "issue": {"number": 3, "title": "Done", "html_url": "h3"},
            },
        ),
        Scenario.event(
            152,
            "IssuesEvent",
            "bob",
            {"action": "opened", "issue": {"number": 4, "pull_request": {}}},
        ),
        Scenario.event(
            153,
            "IssueCommentEvent",
            "bob",
            {
                "action": "created",
                "issue": {},
                "comment": {
                    "issue_url": "https://api/x/issues/4",
                    "html_url": "https://github.com/o/a/pull/4#c",
                },
            },
        ),
    ]
    original = client.graphql

    async def flaky(
        query: str, variables: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        if query.startswith("query Items"):
            raise GitHubError("x")
        return await original(query, variables)

    client.graphql = flaky  # type: ignore[method-assign]
    scenario.denied.add(f"/repos/{LOGIN}/beta/events")
    _, acts = await collector.poll(ALL)
    assert kinds(acts) == [
        ("pull_requests", "pr_review_comment"),
        ("issues", "issue_closed"),
        ("pull_requests", "pr_comment"),
    ]
    assert acts[2].number == 4

    async def limited(
        query: str, variables: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        if query.startswith("query Items"):
            raise GitHubRateLimitError(60)
        return await original(query, variables)

    client.graphql = limited  # type: ignore[method-assign]
    scenario.events[f"{LOGIN}/alpha"].append(
        Scenario.event(
            160,
            "PullRequestEvent",
            "bob",
            {"action": "opened", "number": 12, "pull_request": {"number": 12}},
        )
    )
    with pytest.raises(GitHubRateLimitError):
        await collector.poll(ALL)


async def test_following_kinds() -> None:
    """Forks, new repositories and public repositories of people you follow."""
    scenario = Scenario()
    collector, _ = await baseline(scenario)
    scenario.received += [
        Scenario.event(
            601,
            "ForkEvent",
            "carol",
            {"forkee": {"full_name": "carol/x", "html_url": "h"}},
            repo_name="example-org/x",
        ),
        Scenario.event(
            602,
            "CreateEvent",
            "carol",
            {"ref_type": "repository"},
            repo_name="carol/new",
        ),
        Scenario.event(603, "PublicEvent", "carol", {}, repo_name="carol/open"),
        Scenario.event(604, "PushEvent", "carol", {}, repo_name="carol/open"),
        Scenario.event(605, "WatchEvent", "carol", {}, repo_name=f"{LOGIN}/alpha"),
        Scenario.event(
            606,
            "WatchEvent",
            "carol",
            {},
            repo_name="example-org/old",
            minutes=-60 * 48,
        ),
    ]
    _, acts = await collector.poll(ALL)
    assert kinds(acts) == [
        ("following", "user_forked"),
        ("following", "user_created_repo"),
        ("following", "user_made_public"),
    ]


async def test_categories_off_clear_state() -> None:
    """Switching everything off removes the parts of the state and requests."""
    scenario = Scenario()
    collector, _ = await baseline(scenario)
    scenario.calls.clear()
    none = Options(frozenset(), True, False, ())
    _, acts = await collector.poll(none)
    assert acts == []
    for key in (
        "feed",
        "received",
        "notifications",
        "ci",
        "security",
        "contributions",
        "discussions",
        "followers",
        "starred_releases",
    ):
        assert key not in collector.state, key
    assert scenario.calls == ["graphql"]


async def test_light_poll_and_throttle() -> None:
    """The light poll skips per-repository reads; a low rate limit skips them too."""
    scenario = Scenario()
    client = FakeClient(scenario)
    collector = Collector(client, {})  # type: ignore[arg-type]
    await collector.poll(ALL, light=True)
    assert not any("/events" in c or "/runs" in c for c in scenario.calls)
    client.rate.remaining = 10
    snap, _ = await collector.poll(ALL)
    assert snap.throttled and "repository events" in snap.skipped
    assert "followed activity" in snap.skipped


async def test_paging_and_errors() -> None:
    """More than one page of repositories; an empty answer is an error."""
    scenario = Scenario()
    client = FakeClient(scenario)
    original = client.graphql
    pages = {"n": 0}

    async def paged(
        query: str, variables: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        data = await original(query, variables)
        if not query.startswith("query Items") and pages["n"] == 0:
            pages["n"] += 1
            data["viewer"]["repositories"]["pageInfo"] = {
                "hasNextPage": True,
                "endCursor": "c1",
            }
        return data

    client.graphql = paged  # type: ignore[method-assign]
    collector = Collector(client, {})  # type: ignore[arg-type]
    snap, _ = await collector.poll(ALL)
    assert snap.repositories == 4

    async def empty(
        query: str, variables: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        return {}

    client.graphql = empty  # type: ignore[method-assign]
    with pytest.raises(GitHubError):
        await collector.poll(ALL)


async def test_ci_details() -> None:
    """Runs of other branches and cancelled runs are ignored; old repositories are skipped."""
    scenario = Scenario()
    scenario.repos.append(repo("old", 4, pushedAt=iso(-60 * 24 * 90)))
    scenario.repos.append(repo("archived", 5, isArchived=True))
    scenario.repos.append(repo("fork", 6, isFork=True))
    collector, _ = await baseline(scenario)
    assert f"/repos/{LOGIN}/old/actions/runs" not in scenario.calls
    runs = scenario.runs[f"{LOGIN}/alpha"]
    runs.insert(0, {**Scenario.run(13, "failure"), "head_branch": "feature"})
    runs.insert(0, {**Scenario.run(14, "failure"), "event": "pull_request"})
    runs.insert(0, Scenario.run(15, "cancelled"))
    scenario.denied.add(f"/repos/{LOGIN}/beta/actions")
    _, acts = await collector.poll(ALL)
    assert acts == []
    snap, _ = await collector.poll(ALL)
    assert snap.archived_repositories == 1


async def test_security_rate_and_cache() -> None:
    """Security reads wait an hour; low rate keeps the last numbers."""
    scenario = Scenario()
    collector, client = await baseline(scenario)
    scenario.calls.clear()
    snap, _ = await collector.poll(ALL)
    assert not any("alerts" in c for c in scenario.calls)
    assert snap.security_alerts == 0
    collector.state["security_at"] = 0
    client.rate.remaining = 10
    snap, _ = await collector.poll(ALL)
    assert "security alerts" in snap.skipped


async def test_notifications_wait_for_poll_interval() -> None:
    """X-Poll-Interval is respected; read threads are ignored."""
    scenario = Scenario()
    scenario.notifications.append({**Scenario.thread("5", "mention"), "unread": False})
    collector, client = await baseline(scenario)
    client.poll_interval = 3600
    await collector.poll(ALL)
    scenario.calls.clear()
    scenario.notifications.append(Scenario.thread("6", "unknown_reason"))
    snap, acts = await collector.poll(ALL)
    assert "/notifications" not in scenario.calls and acts == []
    assert snap.unread == 1
    collector._notifications_next = 0
    _, acts = await collector.poll(ALL)
    assert kinds(acts) == [("notifications", "other")]


async def test_followers_without_permission() -> None:
    """A fine-grained token without Followers (read) only skips the follower list."""
    scenario = Scenario()
    scenario.denied.add("/user/followers")
    collector, _ = await baseline(scenario)
    assert "followers" not in collector.state
    alpha = scenario.repos[0]
    alpha["stargazerCount"] += 1
    alpha["stargazers"]["edges"].append({"starredAt": iso(1), "node": {"login": "zoe"}})
    _, acts = await collector.poll(ALL)
    assert ("stars", "star_added") in kinds(acts)
    scenario.denied.discard("/user/followers")
    scenario.followers.append("newbie")
    _, acts = await collector.poll(ALL)
    assert ("followers", "follower_added") not in kinds(acts)  # first list = baseline
    assert "newbie" in collector.state["followers"]


async def test_failed_poll_keeps_the_baseline() -> None:
    """A request that fails halfway does not move the state on; the next poll reports."""
    scenario = Scenario()
    collector, client = await baseline(scenario)
    before = repr(collector.state)
    alpha = scenario.repos[0]
    alpha["stargazerCount"] += 1
    alpha["stargazers"]["edges"].append({"starredAt": iso(1), "node": {"login": "zoe"}})
    scenario.followers.append("newbie")
    original = client.get

    async def broken(
        path: str, params: dict[str, Any] | None = None, accept: str | None = None
    ) -> Any:
        if path.endswith("/events"):
            raise GitHubError("HTTP 502")
        return await original(path, params, accept)

    client.get = broken  # type: ignore[method-assign]
    state = collector.state
    with pytest.raises(GitHubError):
        await collector.poll(ALL)
    assert collector.state is state  # same object: the coordinator saves this one
    assert repr(collector.state) == before
    client.get = original  # type: ignore[method-assign]
    _, acts = await collector.poll(ALL)
    got = kinds(acts)
    assert ("stars", "star_added") in got
    assert ("followers", "follower_added") in got
    assert collector.state is state
    assert "newbie" in collector.state["followers"]
