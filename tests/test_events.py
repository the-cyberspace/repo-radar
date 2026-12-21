"""Baseline and events: the first polls are silent, changes fire events."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import Event, HomeAssistant
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.repo_radar.const import EVENT_BUS

from .conftest import LOGIN, FakeClient, Scenario, contribution, iso


async def setup(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> list[Event]:
    """Set up, run the delayed full poll and collect bus events."""
    events: list[Event] = []
    hass.bus.async_listen(EVENT_BUS, events.append)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.state is ConfigEntryState.LOADED
    freezer.tick(timedelta(seconds=30))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    return events


async def poll(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Run one more poll."""
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)


def entity_id(hass: HomeAssistant, key: str, domain: str = "event") -> str:
    """Return the entity id of a key."""
    eid = er.async_get(hass).async_get_entity_id(domain, "repo_radar", f"1234567_{key}")
    assert eid, key
    return eid


def types(events: list[Event]) -> list[tuple[str, str]]:
    """Return (category, event_type) of bus events."""
    return [(e.data["category"], e.data["event_type"]) for e in events]


async def test_baseline_is_silent(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    client: FakeClient,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Setting up reports nothing, also after two more polls."""
    events = await setup(hass, entry, freezer)
    await poll(hass, entry)
    await poll(hass, entry)
    assert events == []
    state = hass.states.get(entity_id(hass, "stars"))
    assert state is not None and state.state == "unknown"
    assert hass.states.get(entity_id(hass, "stars", "sensor")).state == "18"
    assert (
        hass.states.get(entity_id(hass, "unread_notifications", "sensor")).state == "1"
    )


async def test_everything_fires(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    client: FakeClient,
    scenario: Scenario,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Each kind of change becomes an event entity state and a bus event."""
    events = await setup(hass, entry, freezer)
    alpha = scenario.repos[0]
    # stars, forks, watchers
    alpha["stargazerCount"] = 10
    alpha["stargazers"]["edges"].append(
        {"starredAt": iso(0), "node": {"__typename": "User", "login": "bob"}}
    )
    alpha["forkCount"] = 2
    alpha["forks"]["nodes"].insert(
        0,
        {
            "nameWithOwner": "carol/alpha",
            "url": "https://github.com/carol/alpha",
            "createdAt": iso(0),
            "owner": {"login": "carol"},
        },
    )
    alpha["watchers"] = {
        "totalCount": 3,
        "nodes": [{"login": LOGIN}, {"login": "alice"}, {"login": "dave"}],
    }
    # discussions: a comment and an answer
    disc = alpha["discussions"]["nodes"][0]
    disc["comments"] = {
        "totalCount": 2,
        "nodes": [
            {
                "url": "u2",
                "createdAt": iso(0),
                "author": {"__typename": "User", "login": "carol"},
            }
        ],
    }
    disc["isAnswered"] = True
    disc["answer"] = {"url": "a", "author": {"__typename": "User", "login": "carol"}}
    # repository made public
    scenario.repos[1]["isPrivate"] = False
    # followers
    scenario.followers.append("erin")
    scenario.followers.remove("bob")
    # own repo feed: issue, comment, PR (trimmed payload), review, release, bot PR
    feed = scenario.events[f"{LOGIN}/alpha"]
    feed += [
        Scenario.event(
            101,
            "IssuesEvent",
            "alice",
            {
                "action": "opened",
                "issue": {
                    "number": 5,
                    "title": "Bug",
                    "html_url": "https://github.com/x/5",
                },
            },
        ),
        Scenario.event(
            102,
            "IssueCommentEvent",
            "bob",
            {
                "action": "created",
                "issue": {"number": 5, "title": "Bug"},
                "comment": {"html_url": "https://github.com/x/5#c"},
            },
        ),
        Scenario.event(
            103,
            "PullRequestEvent",
            "carol",
            {"action": "opened", "number": 6, "pull_request": {"number": 6}},
        ),
        Scenario.event(
            104,
            "PullRequestReviewEvent",
            "carol",
            {
                "action": "created",
                "pull_request": {"number": 6},
                "review": {"state": "approved"},
            },
        ),
        Scenario.event(
            105,
            "ReleaseEvent",
            "github-actions[bot]",
            {
                "action": "published",
                "release": {
                    "tag_name": "v2.0.0",
                    "name": "2.0.0",
                    "html_url": "https://github.com/r",
                },
            },
        ),
        Scenario.event(
            106,
            "PullRequestEvent",
            "dependabot[bot]",
            {"action": "opened", "number": 7, "pull_request": {"number": 7}},
        ),
        Scenario.event(
            107,
            "IssueCommentEvent",
            LOGIN,
            {
                "action": "created",
                "issue": {"number": 5, "title": "Bug"},
                "comment": {},
            },
        ),
        Scenario.event(
            108, "MemberEvent", LOGIN, {"action": "added", "member": {"login": "frank"}}
        ),
        Scenario.event(
            109,
            "CommitCommentEvent",
            "alice",
            {
                "comment": {
                    "html_url": "https://github.com/c",
                    "commit_id": "abcdef1234",
                }
            },
        ),
        Scenario.event(
            110,
            "PullRequestEvent",
            "carol",
            {"action": "closed", "number": 8, "pull_request": {"number": 8}},
        ),
    ]
    scenario.items[(f"{LOGIN}/alpha", 6)] = {
        "__typename": "PullRequest",
        "title": "Add feature",
        "url": "https://github.com/o/a/pull/6",
        "merged": False,
    }
    scenario.items[(f"{LOGIN}/alpha", 8)] = {
        "__typename": "PullRequest",
        "title": "Fix",
        "url": "https://github.com/o/a/pull/8",
        "merged": True,
    }
    # my pull request elsewhere: merged, labelled, commented by a maintainer
    scenario.search = [
        contribution(
            state="MERGED",
            merged=True,
            labels={"nodes": [{"name": "new"}, {"name": "ready"}]},
            comments={
                "totalCount": 2,
                "nodes": [
                    {
                        "url": "c2",
                        "createdAt": iso(0),
                        "author": {"__typename": "User", "login": "maintainer"},
                    }
                ],
            },
            timelineItems={
                "nodes": [
                    {
                        "__typename": "LabeledEvent",
                        "actor": {"login": "maintainer"},
                        "label": {"name": "ready"},
                    },
                    {"__typename": "MergedEvent", "actor": {"login": "maintainer"}},
                ]
            },
        )
    ]
    # notifications, CI, followed release, received events
    scenario.notifications.append(Scenario.thread("2", "mention", minutes=0))
    scenario.runs[f"{LOGIN}/alpha"].insert(0, Scenario.run(11, "failure"))
    scenario.starred[0]["latestRelease"] = {
        "tagName": "v1.1.0",
        "name": "1.1.0",
        "url": "https://github.com/example-org/tool/releases/tag/v1.1.0",
    }
    scenario.received += [
        Scenario.event(
            501,
            "ReleaseEvent",
            "someone",
            {
                "action": "published",
                "release": {"tag_name": "v9", "html_url": "https://github.com/w"},
            },
            repo_name="example-org/watched",
        ),
        Scenario.event(
            502,
            "WatchEvent",
            "carol",
            {"action": "started"},
            repo_name="example-org/cool",
        ),
        Scenario.event(
            503,
            "WatchEvent",
            "stranger",
            {"action": "started"},
            repo_name="example-org/cool",
        ),
        Scenario.event(
            504,
            "ReleaseEvent",
            "someone",
            {"action": "published", "release": {"tag_name": "v1.1.0"}},
            repo_name="example-org/tool",
        ),
    ]
    await poll(hass, entry)
    got = types(events)
    expected = [
        ("stars", "star_added"),
        ("stars", "star_milestone"),
        ("forks", "fork_created"),
        ("watchers", "watcher_added"),
        ("repositories", "repo_public"),
        ("discussions", "discussion_comment"),
        ("discussions", "discussion_answered"),
        ("followers", "follower_added"),
        ("followers", "follower_removed"),
        ("contributions", "merged"),
        ("contributions", "labeled"),
        ("contributions", "commented"),
        ("releases", "release_followed"),
        ("issues", "issue_opened"),
        ("issues", "issue_comment"),
        ("pull_requests", "pr_opened"),
        ("pull_requests", "pr_review"),
        ("pull_requests", "pr_merged"),
        ("releases", "release_published"),
        ("repositories", "collaborator_added"),
        ("repositories", "commit_comment"),
        ("notifications", "mention"),
        ("ci", "workflow_failed"),
        ("following", "user_starred"),
    ]
    for item in expected:
        assert item in got, item
    # the bot pull request and my own comment are skipped; one followed release
    assert len([g for g in got if g == ("releases", "release_followed")]) == 2
    assert ("pull_requests", "pr_closed") not in got
    assert len(got) == len(expected) + 1
    by_type = {e.data["event_type"]: e.data for e in events}
    assert by_type["star_added"]["actor"] == "bob"
    assert by_type["pr_opened"]["title"] == "Add feature"
    assert by_type["merged"]["actor"] == "maintainer"
    assert by_type["merged"]["summary"].startswith("Merged: example-org/catalog #42")
    assert by_type["star_milestone"]["milestone"] == 10
    state = hass.states.get(entity_id(hass, "contributions"))
    assert state is not None
    assert state.attributes["event_type"] == "commented"
    assert hass.states.get(entity_id(hass, "failing_workflows", "sensor")).state == "1"
    last = hass.states.get(entity_id(hass, "last_activity", "sensor"))
    assert last is not None and last.state not in ("unknown", "unavailable")

    # nothing new: nothing fires; recovery fires once
    events.clear()
    await poll(hass, entry)
    assert events == []
    scenario.runs[f"{LOGIN}/alpha"].insert(0, Scenario.run(12, "success"))
    await poll(hass, entry)
    assert types(events) == [("ci", "workflow_recovered")]


async def test_restart_keeps_baseline(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    client: FakeClient,
    scenario: Scenario,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A reload reads the stored state: changes in between are reported once."""
    events = await setup(hass, entry, freezer)
    assert await hass.config_entries.async_unload(entry.entry_id)
    scenario.followers.append("zoe")
    events.clear()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    freezer.tick(timedelta(seconds=30))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert types(events) == [("followers", "follower_added")]
    state = hass.states.get(entity_id(hass, "followers"))
    assert state is not None and state.attributes["event_type"] == "follower_added"
    assert state.attributes["actor"] == "zoe"


async def test_bots_can_be_included(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    client: FakeClient,
    scenario: Scenario,
    freezer: FrozenDateTimeFactory,
) -> None:
    """With 'ignore bots' off, a Dependabot pull request is reported."""
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "exclude_bots": False}
    )
    events = await setup(hass, entry, freezer)
    scenario.events[f"{LOGIN}/alpha"].append(
        Scenario.event(
            120,
            "PullRequestEvent",
            "dependabot[bot]",
            {"action": "opened", "number": 9, "pull_request": {"number": 9}},
        )
    )
    await poll(hass, entry)
    assert types(events) == [("pull_requests", "pr_opened")]


async def test_storm_is_capped(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    client: FakeClient,
    scenario: Scenario,
    freezer: FrozenDateTimeFactory,
) -> None:
    """At most 25 events per category per poll."""
    events = await setup(hass, entry, freezer)
    scenario.followers += [f"user{i}" for i in range(40)]
    await poll(hass, entry)
    assert len(events) == 25


async def test_old_feed_events_are_skipped(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    client: FakeClient,
    scenario: Scenario,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A feed event older than a day (late delivery) is not reported."""
    events = await setup(hass, entry, freezer)
    scenario.events[f"{LOGIN}/alpha"].append(
        Scenario.event(
            130,
            "IssuesEvent",
            "alice",
            {"action": "opened", "issue": {"number": 11, "title": "Old"}},
            minutes=-60 * 30,
        )
    )
    await poll(hass, entry)
    assert events == []


async def test_category_switched_on_starts_silent(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    client: FakeClient,
    scenario: Scenario,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Enabling a category later takes a baseline first."""
    hass.config_entries.async_update_entry(entry, options={"categories": ["stars"]})
    events = await setup(hass, entry, freezer)
    registry = er.async_get(hass)
    assert (
        registry.async_get_entity_id("event", "repo_radar", "1234567_followers") is None
    )
    hass.config_entries.async_update_entry(
        entry, options={"categories": ["stars", "followers", "security"]}
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    freezer.tick(timedelta(seconds=30))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert events == []
    scenario.followers.append("zoe")
    await poll(hass, entry)
    assert types(events) == [("followers", "follower_added")]
    hass.config_entries.async_update_entry(entry, options={"categories": ["stars"]})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert (
        registry.async_get_entity_id("event", "repo_radar", "1234567_followers") is None
    )


async def test_security_alerts(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    client: FakeClient,
    scenario: Scenario,
    freezer: FrozenDateTimeFactory,
) -> None:
    """New and resolved alerts; denied kinds are skipped."""
    path = f"/repos/{LOGIN}/alpha/dependabot/alerts"
    scenario.denied.add("secret-scanning")
    events = await setup(hass, entry, freezer)
    coordinator = entry.runtime_data
    alert: dict[str, Any] = {
        "number": 1,
        "html_url": "https://github.com/a/1",
        "security_advisory": {"summary": "Bad thing", "severity": "high"},
        "security_vulnerability": {"severity": "high", "package": {"name": "lib"}},
    }
    scenario.alerts[path] = [alert]
    coordinator.collector.state["security_at"] = 0
    await poll(hass, entry)
    assert types(events) == [("security", "dependabot_alert")]
    assert events[0].data["package"] == "lib"
    sensor = hass.states.get(entity_id(hass, "security_alerts", "sensor"))
    assert sensor.state == "1" and sensor.attributes["by_severity"] == {"high": 1}
    events.clear()
    scenario.alerts[path] = []
    coordinator.collector.state["security_at"] = 0
    await poll(hass, entry)
    assert types(events) == [("security", "alert_resolved")]


async def test_security_without_access(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    client: FakeClient,
    scenario: Scenario,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A token without security access: no unavailable sensor, a repair issue."""
    hass.config_entries.async_update_entry(
        entry, options={"categories": ["stars", "security"]}
    )
    scenario.denied.update({"dependabot", "code-scanning", "secret-scanning"})
    registry = er.async_get(hass)
    uid = "1234567_security_alerts"
    await setup(hass, entry, freezer)
    coordinator = entry.runtime_data
    issue_id = f"missing_security_scope_{entry.entry_id}"
    assert coordinator.collector.security_available is False
    assert registry.async_get_entity_id("sensor", "repo_radar", uid) is None
    issues = ir.async_get(hass)
    assert issues.async_get_issue("repo_radar", issue_id) is not None
    assert coordinator.collector.state["security_available"] is False

    # After a reload (restart) the light poll knows: the sensor is not created.
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert registry.async_get_entity_id("sensor", "repo_radar", uid) is None

    # A new token with access: the issue goes and the sensor comes back.
    scenario.denied.clear()
    entry.runtime_data.collector.state["security_at"] = 0
    await poll(hass, entry)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert issues.async_get_issue("repo_radar", issue_id) is None
    eid = registry.async_get_entity_id("sensor", "repo_radar", uid)
    assert eid is not None
    assert hass.states.get(eid).state == "0"

    # Switching the category off clears the stored answer.
    hass.config_entries.async_update_entry(entry, options={"categories": ["stars"]})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert "security_available" not in entry.runtime_data.collector.state
