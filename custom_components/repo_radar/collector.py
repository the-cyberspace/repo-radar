"""Read the account from GitHub and turn every change into an activity.

The collector keeps a JSON-friendly ``state`` (stored in ``.storage``). On
every poll it compares the new answers with that state and returns a list of
activities. A part of the state that does not exist yet (first run, or a
category that was just switched on) is filled silently: that is the
baseline, so setting up the integration never floods you with old news.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
import copy
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
import logging
import re
import time
from typing import Any

from .api import (
    GitHubAuthError,
    GitHubClient,
    GitHubError,
    GitHubPermissionError,
    GitHubRateLimitError,
)
from .const import (
    CAT_CI,
    CAT_CONTRIBUTIONS,
    CAT_DISCUSSIONS,
    CAT_FOLLOWERS,
    CAT_FOLLOWING,
    CAT_FORKS,
    CAT_ISSUES,
    CAT_NOTIFICATIONS,
    CAT_PULL_REQUESTS,
    CAT_RELEASES,
    CAT_REPOSITORIES,
    CAT_SECURITY,
    CAT_STARS,
    CAT_WATCHERS,
    CI_ACTIVE_DAYS,
    CI_FAILED,
    CI_OK,
    CONTRIBUTION_WINDOW_DAYS,
    FOLLOWER_MILESTONES,
    MAX_EVENT_AGE_HOURS,
    MAX_EVENTS_PER_CATEGORY,
    MAX_FOLLOWER_PAGES,
    MAX_REPOSITORIES,
    NOTIFICATION_REASONS,
    RATE_LIMIT_RESERVE,
    SECURITY_INTERVAL,
)
from .queries import ACCOUNT_QUERY, items_query

_LOGGER = logging.getLogger(__name__)

KNOWN_BOTS = frozenset(
    {
        "dependabot",
        "renovate",
        "github-actions",
        "copilot",
        "copilot-pull-request-reviewer",
        "codecov",
        "netlify",
        "vercel",
        "pre-commit-ci",
        "allcontributors",
        "imgbot",
        "stale",
    }
)
SECURITY_KINDS = {
    "dependabot": ("dependabot/alerts", "dependabot_alert"),
    "code_scanning": ("code-scanning/alerts", "code_scanning_alert"),
    "secret_scanning": ("secret-scanning/alerts", "secret_scanning_alert"),
}
_API_SUBJECT = re.compile(
    r"^https://api\.github\.com/repos/([^/]+/[^/]+)/(issues|pulls|commits|releases|discussions)/([^/]+)$"
)
DENIED_RETRY = 24 * 3600


def is_bot(login: str | None, typename: str | None = None) -> bool:
    """Return True for bot accounts (GitHub Apps and well-known bots)."""
    if not login:
        return False
    if typename == "Bot" or login.endswith("[bot]"):
        return True
    return login.lower() in KNOWN_BOTS


def parse_time(value: str | None) -> datetime | None:
    """Parse an ISO 8601 time from GitHub."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def html_url(api_url: str | None, repo_url: str) -> str:
    """Turn the API URL of a notification subject into a web URL."""
    match = _API_SUBJECT.match(api_url or "")
    if not match:
        return repo_url
    repo, kind, ref = match.groups()
    base = f"https://github.com/{repo}"
    return {
        "issues": f"{base}/issues/{ref}",
        "pulls": f"{base}/pull/{ref}",
        "commits": f"{base}/commit/{ref}",
        "releases": f"{base}/releases",
        "discussions": f"{base}/discussions/{ref}",
    }[kind]


def milestone(value: int, steps: Iterable[int]) -> int:
    """Return the highest milestone that ``value`` reached (0 if none)."""
    return max((s for s in steps if s <= value), default=0)


@dataclass
class Activity:
    """One thing that happened, ready for an event entity and the bus."""

    category: str
    event_type: str
    repo: str | None = None
    actor: str | None = None
    title: str | None = None
    url: str | None = None
    number: int | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        """Return the event attributes (no empty values)."""
        data: dict[str, Any] = {
            "category": self.category,
            "repo": self.repo,
            "actor": self.actor,
            "title": self.title,
            "url": self.url,
            "number": self.number,
            **self.extra,
        }
        return {k: v for k, v in data.items() if v is not None}


@dataclass
class Options:
    """What to watch."""

    categories: frozenset[str]
    exclude_bots: bool = True
    include_forks: bool = False
    star_milestones: tuple[int, ...] = ()


@dataclass
class Snapshot:
    """Numbers for the sensors."""

    login: str = ""
    user_id: int = 0
    profile_url: str = ""
    stars: int = 0
    forks: int = 0
    watchers: int = 0
    followers: int = 0
    following: int = 0
    repositories: int = 0
    public_repositories: int = 0
    private_repositories: int = 0
    archived_repositories: int = 0
    open_issues: int = 0
    open_pull_requests: int = 0
    discussions: int = 0
    stars_per_repo: dict[str, int] = field(default_factory=dict)
    open_per_repo: dict[str, dict[str, int]] = field(default_factory=dict)
    unread: int | None = None
    unread_by_reason: dict[str, int] = field(default_factory=dict)
    unread_latest: list[dict[str, Any]] = field(default_factory=list)
    open_contributions: list[dict[str, Any]] = field(default_factory=list)
    failing_workflows: list[dict[str, Any]] | None = None
    security_alerts: int | None = None
    security_by_severity: dict[str, int] = field(default_factory=dict)
    throttled: bool = False
    skipped: list[str] = field(default_factory=list)


class Collector:
    """Poll one account and detect changes."""

    def __init__(
        self,
        client: GitHubClient,
        state: dict[str, Any],
        now: Callable[[], datetime] | None = None,
    ) -> None:
        """Initialise with the stored state (modified in place)."""
        self.client = client
        self.state = state
        self._now = now or (lambda: datetime.now(UTC))
        self._activities: list[Activity] = []
        self._denied: dict[tuple[str, str], float] = {}
        self._notifications_next = 0.0
        self.notifications_available: bool | None = None
        self.ci_available: bool | None = None
        self.login = ""
        self.options = Options(frozenset())
        self._snapshot = Snapshot()

    @property
    def security_available(self) -> bool | None:
        """Return whether the token can read security alerts (None = unknown).

        Stored with the state: the first poll after a restart is light and
        skips the security requests, so setup needs the last known answer.
        """
        value = self.state.get("security_available")
        return value if isinstance(value, bool) else None

    @security_available.setter
    def security_available(self, value: bool | None) -> None:
        if value is None:
            self.state.pop("security_available", None)
        else:
            self.state["security_available"] = value

    # ------------------------------------------------------------------ helpers
    def _on(self, category: str) -> bool:
        return category in self.options.categories

    def _add(self, activity: Activity) -> None:
        self._activities.append(activity)

    def _add_not_mine(self, activity: Activity) -> None:
        """Add an activity unless you did it yourself."""
        if not activity.actor or activity.actor.lower() != self.login.lower():
            self._add(activity)

    def _other(self, login: str | None, typename: str | None = None) -> bool:
        """Return True when the actor is someone else (and not a filtered bot)."""
        if not login or login.lower() == self.login.lower():
            return False
        return not (self.options.exclude_bots and is_bot(login, typename))

    def _seen(self, key: str) -> bool:
        """Remember a key for a while; return True when it was already reported."""
        recent: list[str] = self.state.setdefault("recent", [])
        if key in recent:
            return True
        recent.append(key)
        del recent[:-500]
        return False

    def _rate_ok(self, part: str) -> bool:
        remaining = self.client.rate.remaining
        if remaining is not None and remaining < RATE_LIMIT_RESERVE:
            self._snapshot.throttled = True
            self._snapshot.skipped.append(part)
            return False
        return True

    def _recent(self, created: str | None) -> bool:
        when = parse_time(created)
        return when is None or self._now() - when <= timedelta(
            hours=MAX_EVENT_AGE_HOURS
        )

    # -------------------------------------------------------------------- poll
    async def poll(
        self, options: Options, *, light: bool = False
    ) -> tuple[Snapshot, list[Activity]]:
        """Read everything once; return the numbers and the new activities.

        ``light`` skips the per-repository requests (events, workflow runs,
        security alerts, followed activity): used for the first poll during
        setup, so Home Assistant starts quickly. The next poll does the rest.
        """
        self.options = options
        self._activities = []
        self._snapshot = Snapshot()
        # Work on a copy: a request that fails halfway must not move the
        # baseline on, or the activities found before it would be lost for
        # good (the next poll would compare with the already updated state).
        original = self.state
        self.state = copy.deepcopy(original)
        try:
            result = await self._poll(options, light=light)
        except BaseException:
            self.state = original
            # The answers read so far were not taken over: ask for them again
            # in full next time instead of getting a 304 that hides the change.
            self.client.forget_conditional()
            raise
        original.clear()
        original.update(self.state)
        self.state = original
        return result

    async def _poll(
        self, options: Options, *, light: bool
    ) -> tuple[Snapshot, list[Activity]]:
        repos = await self._account()
        self._repositories(repos)
        self._stars_forks_watchers(repos)
        self._discussions(repos)
        await self._followers()
        await self._notifications()
        if light:
            if self._on(CAT_SECURITY) and self.state.get("security") is not None:
                # Last known alerts until the full poll reads them again.
                self._fill_security(self.state["security"])
            elif not self._on(CAT_SECURITY):
                self.state.pop("security", None)
                self.security_available = None
            self.state["polled"] = self._now().isoformat()
            return self._snapshot, self._cap(self._activities)
        active = [
            r
            for r in repos
            if not r["isArchived"] and (options.include_forks or not r["isFork"])
        ]
        if (
            self._on(CAT_ISSUES)
            or self._on(CAT_PULL_REQUESTS)
            or self._on(CAT_RELEASES)
            or self._on(CAT_REPOSITORIES)
        ):
            await self._repo_feeds(active)
        else:
            self.state.pop("feed", None)
        await self._received()
        await self._ci(active)
        await self._security(active)
        self.state["polled"] = self._now().isoformat()
        return self._snapshot, self._cap(self._activities)

    @staticmethod
    def _cap(activities: list[Activity]) -> list[Activity]:
        out: list[Activity] = []
        count: dict[str, int] = {}
        dropped = 0
        for activity in activities:
            count[activity.category] = count.get(activity.category, 0) + 1
            if count[activity.category] > MAX_EVENTS_PER_CATEGORY:
                dropped += 1
                continue
            out.append(activity)
        if dropped:
            _LOGGER.info(
                "%s activities not reported (more than %s per category)",
                dropped,
                MAX_EVENTS_PER_CATEGORY,
            )
        return out

    # ------------------------------------------------------------------ account
    async def _account(self) -> list[dict[str, Any]]:
        since = (self._now() - timedelta(days=CONTRIBUTION_WINDOW_DAYS)).date()
        repos: list[dict[str, Any]] = []
        cursor: str | None = None
        first = True
        viewer: dict[str, Any] = {}
        search: dict[str, Any] | None = None
        starred: list[dict[str, Any]] | None = None
        login = self.state.get("login") or ""
        while True:
            data = await self.client.graphql(
                ACCOUNT_QUERY,
                {
                    "cursor": cursor,
                    "search": f"author:{login} -user:{login} updated:>={since} sort:updated-desc"
                    if login
                    else "",
                    "withSearch": first and bool(login) and self._on(CAT_CONTRIBUTIONS),
                    "withStarred": first and self._on(CAT_RELEASES),
                    "withDiscussions": self._on(CAT_DISCUSSIONS),
                },
            )
            viewer = data.get("viewer") or {}
            if first:
                search = data.get("search")
                starred = (viewer.get("starredRepositories") or {}).get("nodes")
                first = False
            page = viewer.get("repositories") or {}
            repos.extend(n for n in page.get("nodes") or [] if n)
            info = page.get("pageInfo") or {}
            if not info.get("hasNextPage") or len(repos) >= MAX_REPOSITORIES:
                break
            cursor = info.get("endCursor")
        if not viewer.get("login"):
            raise GitHubError("no account in the answer")
        self.login = viewer["login"]
        self.state["login"] = self.login
        snap = self._snapshot
        snap.login = self.login
        snap.user_id = int(viewer.get("databaseId") or 0)
        snap.profile_url = viewer.get("url") or f"https://github.com/{self.login}"
        snap.followers = int((viewer.get("followers") or {}).get("totalCount") or 0)
        snap.following = int((viewer.get("following") or {}).get("totalCount") or 0)
        if not login and self._on(CAT_CONTRIBUTIONS):
            # The login was unknown before the first answer: search next time.
            search = None
        self._contributions(search)
        self._followed_releases_starred(starred)
        return repos

    # ------------------------------------------------------------- repositories
    def _repositories(self, repos: list[dict[str, Any]]) -> None:
        snap = self._snapshot
        for repo in repos:
            snap.repositories += 1
            if repo["isPrivate"]:
                snap.private_repositories += 1
            else:
                snap.public_repositories += 1
            if repo["isArchived"]:
                snap.archived_repositories += 1
            if repo["isFork"] and not self.options.include_forks:
                continue
            name = repo["nameWithOwner"]
            snap.stars += repo["stargazerCount"]
            snap.forks += repo["forkCount"]
            snap.watchers += repo["watchers"]["totalCount"]
            if not repo["isArchived"]:
                issues = repo["issues"]["totalCount"]
                prs = repo["pullRequests"]["totalCount"]
                snap.open_issues += issues
                snap.open_pull_requests += prs
                if issues or prs:
                    snap.open_per_repo[name] = {"issues": issues, "pull_requests": prs}
            disc = repo.get("discussions")
            if disc:
                snap.discussions += disc.get("totalCount") or 0
            if repo["stargazerCount"]:
                snap.stars_per_repo[name] = repo["stargazerCount"]
        snap.stars_per_repo = dict(
            sorted(snap.stars_per_repo.items(), key=lambda kv: -kv[1])[:25]
        )
        snap.open_per_repo = dict(list(snap.open_per_repo.items())[:25])

        known: dict[str, dict[str, Any]] | None = self.state.get("repos")
        current = {
            str(r["databaseId"]): {
                "name": r["nameWithOwner"],
                "url": r["url"],
                "private": r["isPrivate"],
                "archived": r["isArchived"],
            }
            for r in repos
        }
        if known is not None and self._on(CAT_REPOSITORIES):
            for rid, now in current.items():
                old = known.get(rid)
                base = {"repo": now["name"], "url": now["url"]}
                if old is None:
                    self._add(Activity(CAT_REPOSITORIES, "repo_created", **base))
                    continue
                if old["name"] != now["name"]:
                    self._add(
                        Activity(
                            CAT_REPOSITORIES,
                            "repo_renamed",
                            **base,
                            extra={"old_name": old["name"]},
                        )
                    )
                if old["private"] != now["private"]:
                    kind = "repo_private" if now["private"] else "repo_public"
                    self._add(Activity(CAT_REPOSITORIES, kind, **base))
                if old["archived"] != now["archived"]:
                    kind = "repo_archived" if now["archived"] else "repo_unarchived"
                    self._add(Activity(CAT_REPOSITORIES, kind, **base))
            if len(repos) < MAX_REPOSITORIES:
                for rid, old in known.items():
                    if rid not in current:
                        self._add(
                            Activity(
                                CAT_REPOSITORIES,
                                "repo_deleted",
                                repo=old["name"],
                                url=old.get("url"),
                            )
                        )
        self.state["repos"] = current

    def _stars_forks_watchers(self, repos: list[dict[str, Any]]) -> None:
        stored: dict[str, dict[str, Any]] = self.state.setdefault("social", {})
        baseline = self.state.get("social_ready") is None
        fresh: dict[str, dict[str, Any]] = {}
        for repo in repos:
            if repo["isFork"] and not self.options.include_forks:
                continue
            rid = str(repo["databaseId"])
            name = repo["nameWithOwner"]
            old = stored.get(rid)
            edges = (repo.get("stargazers") or {}).get("edges") or []
            star_at = max(
                (e["starredAt"] for e in edges if e.get("starredAt")), default=None
            )
            forks = (repo.get("forks") or {}).get("nodes") or []
            fork_at = max(
                (f["createdAt"] for f in forks if f.get("createdAt")), default=None
            )
            watchers = repo["watchers"]
            logins = sorted(n["login"] for n in watchers.get("nodes") or [] if n)
            entry = {
                "stars": repo["stargazerCount"],
                "star_at": star_at,
                "forks": repo["forkCount"],
                "fork_at": fork_at,
                "watchers": watchers["totalCount"],
                "watcher_logins": logins,
                "milestone": milestone(
                    repo["stargazerCount"], self.options.star_milestones
                ),
            }
            if old is not None and not baseline:
                self._diff_social(repo, name, old, entry, edges=edges, forks=forks)
            fresh[rid] = entry
        self.state["social"] = fresh
        total = sum(v["stars"] for v in fresh.values())
        reached = milestone(total, self.options.star_milestones)
        old_total = self.state.get("star_total_milestone")
        if (
            old_total is not None
            and not baseline
            and reached > old_total
            and self._on(CAT_STARS)
        ):
            self._add(
                Activity(
                    CAT_STARS,
                    "star_milestone",
                    title=str(reached),
                    url=f"https://github.com/{self.login}?tab=repositories",
                    extra={"milestone": reached, "scope": "account", "stars": total},
                )
            )
        if old_total is None or reached > old_total:
            self.state["star_total_milestone"] = reached
        self.state["social_ready"] = True

    def _diff_social(
        self,
        repo: dict[str, Any],
        name: str,
        old: dict[str, Any],
        new: dict[str, Any],
        *,
        edges: list[dict[str, Any]],
        forks: list[dict[str, Any]],
    ) -> None:
        url = repo["url"]
        if self._on(CAT_STARS):
            last = old.get("star_at") or ""
            added = [e for e in edges if (e.get("starredAt") or "") > last]
            for edge in added:
                node = edge.get("node") or {}
                if not node.get("login") or node["login"].lower() == self.login.lower():
                    continue
                self._add(
                    Activity(
                        CAT_STARS,
                        "star_added",
                        repo=name,
                        actor=node["login"],
                        url=f"https://github.com/{node['login']}",
                        extra={
                            "stars": new["stars"],
                            "repo_url": url,
                            "starred_at": edge.get("starredAt"),
                        },
                    )
                )
            if new["stars"] < old["stars"]:
                self._add(
                    Activity(
                        CAT_STARS,
                        "star_removed",
                        repo=name,
                        url=url,
                        extra={
                            "stars": new["stars"],
                            "count": old["stars"] - new["stars"],
                        },
                    )
                )
            if (
                new["milestone"] > old.get("milestone", 0)
                and new["stars"] > old["stars"]
            ):
                self._add(
                    Activity(
                        CAT_STARS,
                        "star_milestone",
                        repo=name,
                        title=str(new["milestone"]),
                        url=url,
                        extra={
                            "milestone": new["milestone"],
                            "scope": "repository",
                            "stars": new["stars"],
                        },
                    )
                )
        # A milestone is reported once, also when the count drops and rises again.
        new["milestone"] = max(new["milestone"], old.get("milestone", 0))
        if self._on(CAT_FORKS):
            last = old.get("fork_at") or ""
            for fork in forks:
                if (fork.get("createdAt") or "") <= last:
                    continue
                owner = (fork.get("owner") or {}).get("login")
                if owner and owner.lower() == self.login.lower():
                    continue
                self._add(
                    Activity(
                        CAT_FORKS,
                        "fork_created",
                        repo=name,
                        actor=owner,
                        title=fork.get("nameWithOwner"),
                        url=fork.get("url"),
                        extra={"forks": new["forks"]},
                    )
                )
        if self._on(CAT_WATCHERS):
            before, after = (
                set(old.get("watcher_logins") or []),
                set(new["watcher_logins"]),
            )
            exact = new["watchers"] <= 100 and old.get("watchers", 0) <= 100
            if exact:
                for login in sorted(after - before):
                    if login.lower() != self.login.lower():
                        self._add(
                            Activity(
                                CAT_WATCHERS,
                                "watcher_added",
                                repo=name,
                                actor=login,
                                url=f"https://github.com/{login}",
                                extra={"watchers": new["watchers"], "repo_url": url},
                            )
                        )
                for login in sorted(before - after):
                    if login.lower() != self.login.lower():
                        self._add(
                            Activity(
                                CAT_WATCHERS,
                                "watcher_removed",
                                repo=name,
                                actor=login,
                                url=url,
                                extra={"watchers": new["watchers"]},
                            )
                        )
            elif new["watchers"] != old.get("watchers"):
                kind = (
                    "watcher_added"
                    if new["watchers"] > old.get("watchers", 0)
                    else "watcher_removed"
                )
                self._add(
                    Activity(
                        CAT_WATCHERS,
                        kind,
                        repo=name,
                        url=url,
                        extra={"watchers": new["watchers"]},
                    )
                )

    # -------------------------------------------------------------- discussions
    def _discussions(self, repos: list[dict[str, Any]]) -> None:
        if not self._on(CAT_DISCUSSIONS):
            self.state.pop("discussions", None)
            return
        stored: dict[str, dict[str, list[Any]]] | None = self.state.get("discussions")
        fresh: dict[str, dict[str, list[Any]]] = {}
        for repo in repos:
            disc = repo.get("discussions")
            if not disc or not repo.get("hasDiscussionsEnabled"):
                continue
            name = repo["nameWithOwner"]
            old = (stored or {}).get(name)
            seen = dict(old or {})
            for node in disc.get("nodes") or []:
                if not node:
                    continue
                key = str(node["number"])
                comments = node.get("comments") or {}
                total = int(comments.get("totalCount") or 0)
                answered = bool(node.get("isAnswered"))
                prev = seen.get(key)
                seen[key] = [total, answered]
                if old is None:
                    continue  # baseline (first poll, or discussions just enabled)
                author = node.get("author") or {}
                base = {
                    "repo": name,
                    "title": node.get("title"),
                    "number": node["number"],
                }
                if prev is None:
                    created = parse_time(node.get("createdAt"))
                    polled = parse_time(self.state.get("polled"))
                    if (
                        created
                        and polled
                        and created > polled - timedelta(minutes=5)
                        and self._other(author.get("login"), author.get("__typename"))
                    ):
                        self._add(
                            Activity(
                                CAT_DISCUSSIONS,
                                "discussion_created",
                                actor=author.get("login"),
                                url=node.get("url"),
                                **base,
                            )
                        )
                    continue
                if total > prev[0]:
                    last = (comments.get("nodes") or [None])[-1] or {}
                    who = last.get("author") or {}
                    if self._other(who.get("login"), who.get("__typename")):
                        self._add(
                            Activity(
                                CAT_DISCUSSIONS,
                                "discussion_comment",
                                actor=who.get("login"),
                                url=last.get("url") or node.get("url"),
                                extra={"comments": total},
                                **base,
                            )
                        )
                if answered and not prev[1]:
                    answer = node.get("answer") or {}
                    who = answer.get("author") or {}
                    self._add(
                        Activity(
                            CAT_DISCUSSIONS,
                            "discussion_answered",
                            actor=who.get("login"),
                            url=answer.get("url") or node.get("url"),
                            **base,
                        )
                    )
            fresh[name] = dict(list(seen.items())[-50:])
        self.state["discussions"] = fresh

    # ------------------------------------------------------------ contributions
    def _contributions(self, search: dict[str, Any] | None) -> None:
        if not self._on(CAT_CONTRIBUTIONS):
            self.state.pop("contributions", None)
            return
        if search is None:
            return
        stored: dict[str, dict[str, Any]] | None = self.state.get("contributions")
        fresh: dict[str, dict[str, Any]] = {}
        open_items: list[dict[str, Any]] = []
        for node in search.get("nodes") or []:
            if not node or "id" not in node:
                continue
            is_pr = node.get("__typename") == "PullRequest"
            state = (
                "MERGED" if is_pr and node.get("merged") else node.get("state", "OPEN")
            )
            labels = sorted(
                n["name"] for n in (node.get("labels") or {}).get("nodes") or [] if n
            )
            comments = node.get("comments") or {}
            reviews = node.get("reviews") or {}
            entry = {
                "state": state,
                "labels": labels,
                "comments": int(comments.get("totalCount") or 0),
                "reviews": int(reviews.get("totalCount") or 0),
            }
            fresh[node["id"]] = entry
            repo = (node.get("repository") or {}).get("nameWithOwner")
            base = {
                "repo": repo,
                "title": node.get("title"),
                "url": node.get("url"),
                "number": node.get("number"),
            }
            kind = "pull_request" if is_pr else "issue"
            if state == "OPEN":
                open_items.append({**base, "type": kind, "labels": labels})
            old = (stored or {}).get(node["id"])
            if stored is None or old is None:
                continue
            timeline = [
                n for n in (node.get("timelineItems") or {}).get("nodes") or [] if n
            ]

            def actor_of(
                typename: str, tl: list[dict[str, Any]] = timeline
            ) -> str | None:
                for item in reversed(tl):
                    if item.get("__typename") == typename:
                        return (item.get("actor") or {}).get("login")
                return None

            extra = {"kind": kind, "labels": labels}
            if state != old["state"]:
                if state == "MERGED":
                    self._add_not_mine(
                        Activity(
                            CAT_CONTRIBUTIONS,
                            "merged",
                            actor=actor_of("MergedEvent"),
                            extra=extra,
                            **base,
                        )
                    )
                elif state == "CLOSED":
                    self._add_not_mine(
                        Activity(
                            CAT_CONTRIBUTIONS,
                            "closed",
                            actor=actor_of("ClosedEvent"),
                            extra={
                                **extra,
                                "state_reason": (node.get("stateReason") or "").lower()
                                or None,
                            },
                            **base,
                        )
                    )
                elif state == "OPEN":
                    self._add_not_mine(
                        Activity(
                            CAT_CONTRIBUTIONS,
                            "reopened",
                            actor=actor_of("ReopenedEvent"),
                            extra=extra,
                            **base,
                        )
                    )
            added = [lbl for lbl in labels if lbl not in old["labels"]]
            removed = [lbl for lbl in old["labels"] if lbl not in labels]
            if added:
                self._add_not_mine(
                    Activity(
                        CAT_CONTRIBUTIONS,
                        "labeled",
                        actor=actor_of("LabeledEvent"),
                        extra={**extra, "added": added},
                        **base,
                    )
                )
            if removed:
                self._add_not_mine(
                    Activity(
                        CAT_CONTRIBUTIONS,
                        "unlabeled",
                        actor=actor_of("UnlabeledEvent"),
                        extra={**extra, "removed": removed},
                        **base,
                    )
                )
            if entry["comments"] > old["comments"]:
                last = (comments.get("nodes") or [None])[-1] or {}
                who = last.get("author") or {}
                if self._other(who.get("login"), who.get("__typename")):
                    self._add(
                        Activity(
                            CAT_CONTRIBUTIONS,
                            "commented",
                            actor=who.get("login"),
                            extra={**extra, "comments": entry["comments"]},
                            **{**base, "url": last.get("url") or base["url"]},
                        )
                    )
            if entry["reviews"] > old["reviews"]:
                last = (reviews.get("nodes") or [None])[-1] or {}
                who = last.get("author") or {}
                if self._other(who.get("login"), who.get("__typename")):
                    self._add(
                        Activity(
                            CAT_CONTRIBUTIONS,
                            "reviewed",
                            actor=who.get("login"),
                            extra={
                                **extra,
                                "review_state": (last.get("state") or "").lower()
                                or None,
                            },
                            **{**base, "url": last.get("url") or base["url"]},
                        )
                    )
        # Items that dropped out of the search window are kept for a while,
        # so they are not seen as new when they show up again.
        for key, value in (stored or {}).items():
            if key not in fresh and len(fresh) < 300:
                fresh[key] = value
        self.state["contributions"] = fresh
        self._snapshot.open_contributions = open_items[:25]

    # ---------------------------------------------------------------- followers
    async def _followers(self) -> None:
        if not self._on(CAT_FOLLOWERS):
            self.state.pop("followers", None)
            return
        snap = self._snapshot
        old_milestone = self.state.get("follower_milestone")
        reached = milestone(snap.followers, FOLLOWER_MILESTONES)
        if old_milestone is not None and reached > old_milestone:
            self._add(
                Activity(
                    CAT_FOLLOWERS,
                    "follower_milestone",
                    title=str(reached),
                    url=f"{snap.profile_url}?tab=followers",
                    extra={"milestone": reached, "followers": snap.followers},
                )
            )
        if old_milestone is None or reached > old_milestone:
            self.state["follower_milestone"] = reached
        if snap.followers > MAX_FOLLOWER_PAGES * 100:
            self.state.pop("followers", None)
            return
        stored: list[str] | None = self.state.get("followers")
        try:
            items, changed = await self.client.get_pages(
                "/user/followers", max_pages=MAX_FOLLOWER_PAGES
            )
        except GitHubPermissionError:
            # A fine-grained token without the account permission Followers
            # (read): skip only this list, keep the last known one.
            _LOGGER.debug("No access to /user/followers; follower list skipped")
            return
        logins = sorted(i["login"] for i in items if i and i.get("login"))
        if stored is not None and changed:
            for login in sorted(set(logins) - set(stored)):
                self._add(
                    Activity(
                        CAT_FOLLOWERS,
                        "follower_added",
                        actor=login,
                        url=f"https://github.com/{login}",
                        extra={"followers": snap.followers},
                    )
                )
            for login in sorted(set(stored) - set(logins)):
                self._add(
                    Activity(
                        CAT_FOLLOWERS,
                        "follower_removed",
                        actor=login,
                        url=f"https://github.com/{login}",
                        extra={"followers": snap.followers},
                    )
                )
        self.state["followers"] = logins

    # -------------------------------------------------------------- repo feeds
    async def _repo_feeds(self, repos: list[dict[str, Any]]) -> None:
        stored: dict[str, int] = self.state.setdefault("feed", {})
        pending: list[tuple[Activity, str, int, str]] = []
        fresh: dict[str, int] = {}
        for repo in repos:
            name = repo["nameWithOwner"]
            if not self._rate_ok("repository events"):
                fresh.update({k: v for k, v in stored.items() if k not in fresh})
                break
            try:
                resp = await self.client.get(f"/repos/{name}/events", {"per_page": 50})
            except GitHubPermissionError:
                continue
            events = resp.data if isinstance(resp.data, list) else []
            newest = max(
                (int(e["id"]) for e in events if str(e.get("id", "")).isdigit()),
                default=stored.get(name, 0),
            )
            fresh[name] = max(newest, stored.get(name, 0))
            if name not in stored:
                continue  # baseline for this repository
            if not resp.changed:
                continue
            for event in sorted(events, key=lambda e: int(e["id"])):
                if int(event["id"]) <= stored[name] or not self._recent(
                    event.get("created_at")
                ):
                    continue
                self._feed_event(event, name, pending)
        self.state["feed"] = fresh
        await self._enrich(pending)

    def _feed_event(
        self,
        event: dict[str, Any],
        repo: str,
        pending: list[tuple[Activity, str, int, str]],
    ) -> None:
        kind = event.get("type")
        payload = event.get("payload") or {}
        action = payload.get("action")
        actor = (event.get("actor") or {}).get("login")
        repo_url = f"https://github.com/{repo}"
        if kind == "ReleaseEvent" and action == "published" and self._on(CAT_RELEASES):
            rel = payload.get("release") or {}
            tag = rel.get("tag_name")
            if not self._seen(f"rel:{repo}:{tag}"):
                self._add(
                    Activity(
                        CAT_RELEASES,
                        "release_published",
                        repo=repo,
                        actor=actor,
                        title=rel.get("name") or tag,
                        url=rel.get("html_url") or f"{repo_url}/releases",
                        extra={"tag": tag, "prerelease": bool(rel.get("prerelease"))},
                    )
                )
            return
        if kind == "MemberEvent" and action == "added" and self._on(CAT_REPOSITORIES):
            member = (payload.get("member") or {}).get("login")
            self._add(
                Activity(
                    CAT_REPOSITORIES,
                    "collaborator_added",
                    repo=repo,
                    actor=member,
                    url=repo_url,
                )
            )
            return
        if not self._other(actor):
            return
        if kind == "CommitCommentEvent" and self._on(CAT_REPOSITORIES):
            comment = payload.get("comment") or {}
            self._add(
                Activity(
                    CAT_REPOSITORIES,
                    "commit_comment",
                    repo=repo,
                    actor=actor,
                    url=comment.get("html_url") or repo_url,
                    extra={"commit": (comment.get("commit_id") or "")[:7] or None},
                )
            )
            return
        if (
            kind == "IssuesEvent"
            and action in ("opened", "closed", "reopened")
            and self._on(CAT_ISSUES)
        ):
            issue = payload.get("issue") or {}
            if "pull_request" in issue:
                return
            act = Activity(
                CAT_ISSUES,
                f"issue_{action}",
                repo=repo,
                actor=actor,
                title=issue.get("title"),
                url=issue.get("html_url"),
                number=issue.get("number"),
            )
            self._queue(act, repo, pending)
            return
        if kind == "IssueCommentEvent" and action == "created":
            issue = payload.get("issue") or {}
            comment = payload.get("comment") or {}
            number = issue.get("number") or _number_from(comment.get("issue_url"))
            is_pr = "pull_request" in issue or "/pull/" in (
                comment.get("html_url") or ""
            )
            category = CAT_PULL_REQUESTS if is_pr else CAT_ISSUES
            if not self._on(category):
                return
            act = Activity(
                category,
                "pr_comment" if is_pr else "issue_comment",
                repo=repo,
                actor=actor,
                title=issue.get("title"),
                url=comment.get("html_url"),
                number=number,
            )
            self._queue(act, repo, pending)
            return
        if not self._on(CAT_PULL_REQUESTS):
            return
        pr = payload.get("pull_request") or {}
        number = payload.get("number") or pr.get("number")
        if kind == "PullRequestEvent" and action in (
            "opened",
            "closed",
            "reopened",
            "merged",
        ):
            merged = action == "merged" or bool(pr.get("merged"))
            etype = "pr_merged" if merged else f"pr_{action}"
            act = Activity(
                CAT_PULL_REQUESTS,
                etype,
                repo=repo,
                actor=actor,
                title=pr.get("title"),
                url=pr.get("html_url")
                or (f"{repo_url}/pull/{number}" if number else repo_url),
                number=number,
            )
            if action == "closed" and not merged:
                act.extra["check_merged"] = True
            self._queue(act, repo, pending)
        elif kind == "PullRequestReviewEvent":
            review = payload.get("review") or {}
            act = Activity(
                CAT_PULL_REQUESTS,
                "pr_review",
                repo=repo,
                actor=actor,
                title=pr.get("title"),
                url=review.get("html_url") or pr.get("html_url"),
                number=number,
                extra={"review_state": (review.get("state") or "").lower() or None},
            )
            self._queue(act, repo, pending)
        elif kind == "PullRequestReviewCommentEvent" and action == "created":
            comment = payload.get("comment") or {}
            act = Activity(
                CAT_PULL_REQUESTS,
                "pr_review_comment",
                repo=repo,
                actor=actor,
                title=pr.get("title"),
                url=comment.get("html_url") or pr.get("html_url"),
                number=number,
            )
            self._queue(act, repo, pending)

    def _queue(
        self, act: Activity, repo: str, pending: list[tuple[Activity, str, int, str]]
    ) -> None:
        pending.append((act, repo, int(act.number or 0), act.event_type))

    async def _enrich(self, pending: list[tuple[Activity, str, int, str]]) -> None:
        """Fill in titles (the events feed leaves them out) and merged state."""
        need = sorted(
            {
                (repo, number)
                for act, repo, number, _ in pending
                if number and (not act.title or act.extra.get("check_merged"))
            }
        )[:40]
        info: dict[tuple[str, int], dict[str, Any]] = {}
        if need:
            try:
                data = await self.client.graphql(items_query(need))
            except (GitHubAuthError, GitHubRateLimitError):
                raise
            except GitHubError:
                data = {}
            for key, value in data.items():
                if not key.startswith("r") or not isinstance(value, dict):
                    continue
                full = str(value.get("nameWithOwner") or "")
                for ikey, item in value.items():
                    if ikey.startswith("i") and isinstance(item, dict):
                        info[(full, int(ikey[1:]))] = item
        for act, repo, number, _ in pending:
            item = info.get((repo, number)) or {}
            act.title = act.title or item.get("title")
            if act.url is None or act.url.endswith(f"/pull/{number}"):
                act.url = item.get("url") or act.url
            if act.extra.pop("check_merged", False) and item.get("merged"):
                act.event_type = "pr_merged"
            if act.event_type in (
                "pr_merged",
                "pr_closed",
                "issue_closed",
            ) and self._seen(f"{act.event_type}:{repo}:{number}"):
                continue
            self._add(act)

    # ------------------------------------------------------- received / starred
    async def _received(self) -> None:
        want_following = self._on(CAT_FOLLOWING)
        want_releases = self._on(CAT_RELEASES)
        if not (want_following or want_releases):
            self.state.pop("received", None)
            return
        if not self._rate_ok("followed activity"):
            return
        following: set[str] = set()
        if want_following:
            try:
                items, _ = await self.client.get_pages("/user/following", max_pages=10)
            except GitHubPermissionError:
                items = []
            following = {i["login"].lower() for i in items if i and i.get("login")}
        try:
            resp = await self.client.get(
                f"/users/{self.login}/received_events", {"per_page": 100}
            )
        except GitHubPermissionError:
            return
        events = resp.data if isinstance(resp.data, list) else []
        last = self.state.get("received")
        newest = max(
            (int(e["id"]) for e in events if str(e.get("id", "")).isdigit()),
            default=last or 0,
        )
        self.state["received"] = max(newest, last or 0)
        if last is None or not resp.changed:
            return
        for event in sorted(events, key=lambda e: int(e["id"])):
            if int(event["id"]) <= last or not self._recent(event.get("created_at")):
                continue
            repo = (event.get("repo") or {}).get("name") or ""
            if repo.split("/")[0].lower() == self.login.lower():
                continue
            actor = (event.get("actor") or {}).get("login") or ""
            payload = event.get("payload") or {}
            kind = event.get("type")
            url = f"https://github.com/{repo}"
            if (
                kind == "ReleaseEvent"
                and want_releases
                and payload.get("action") == "published"
            ):
                rel = payload.get("release") or {}
                tag = rel.get("tag_name")
                if not self._seen(f"rel:{repo}:{tag}"):
                    self._add(
                        Activity(
                            CAT_RELEASES,
                            "release_followed",
                            repo=repo,
                            actor=actor,
                            title=rel.get("name") or tag,
                            url=rel.get("html_url") or f"{url}/releases",
                            extra={
                                "tag": tag,
                                "prerelease": bool(rel.get("prerelease")),
                            },
                        )
                    )
                continue
            if not want_following or actor.lower() not in following:
                continue
            if kind == "WatchEvent":
                self._add(
                    Activity(
                        CAT_FOLLOWING, "user_starred", repo=repo, actor=actor, url=url
                    )
                )
            elif kind == "ForkEvent":
                forkee = payload.get("forkee") or {}
                self._add(
                    Activity(
                        CAT_FOLLOWING,
                        "user_forked",
                        repo=repo,
                        actor=actor,
                        title=forkee.get("full_name"),
                        url=forkee.get("html_url") or url,
                    )
                )
            elif kind == "CreateEvent" and payload.get("ref_type") == "repository":
                self._add(
                    Activity(
                        CAT_FOLLOWING,
                        "user_created_repo",
                        repo=repo,
                        actor=actor,
                        url=url,
                    )
                )
            elif kind == "PublicEvent":
                self._add(
                    Activity(
                        CAT_FOLLOWING,
                        "user_made_public",
                        repo=repo,
                        actor=actor,
                        url=url,
                    )
                )

    def _followed_releases_starred(self, starred: list[dict[str, Any]] | None) -> None:
        if not self._on(CAT_RELEASES):
            self.state.pop("starred_releases", None)
            return
        if starred is None:
            return
        stored: dict[str, str] | None = self.state.get("starred_releases")
        fresh: dict[str, str] = {}
        for node in starred:
            if not node:
                continue
            repo = node["nameWithOwner"]
            rel = node.get("latestRelease") or {}
            tag = rel.get("tagName")
            if not tag:
                continue
            fresh[repo] = tag
            if repo.split("/")[0].lower() == self.login.lower():
                continue
            if stored is None or repo not in stored or stored[repo] == tag:
                continue
            if self._seen(f"rel:{repo}:{tag}"):
                continue
            self._add(
                Activity(
                    CAT_RELEASES,
                    "release_followed",
                    repo=repo,
                    title=rel.get("name") or tag,
                    url=rel.get("url"),
                    extra={"tag": tag, "source": "starred"},
                )
            )
        self.state["starred_releases"] = fresh

    # ------------------------------------------------------------ notifications
    async def _notifications(self) -> None:
        if not self._on(CAT_NOTIFICATIONS):
            self.state.pop("notifications", None)
            return
        if self.notifications_available is False:
            return
        if time.monotonic() < self._notifications_next:
            self._fill_unread(self.state.get("notifications") or {})
            return
        try:
            items, _ = await self.client.get_pages(
                "/notifications", {"per_page": 50}, max_pages=2
            )
        except GitHubPermissionError:
            self.notifications_available = False
            return
        self.notifications_available = True
        self._notifications_next = time.monotonic() + self.client.poll_interval
        stored: dict[str, dict[str, Any]] | None = self.state.get("notifications")
        fresh: dict[str, dict[str, Any]] = {}
        for thread in items:
            if not thread or not thread.get("unread", True):
                continue
            tid = str(thread["id"])
            subject = thread.get("subject") or {}
            repo = (thread.get("repository") or {}).get("full_name")
            repo_url = (thread.get("repository") or {}).get(
                "html_url"
            ) or f"https://github.com/{repo}"
            reason = thread.get("reason") or "other"
            updated = thread.get("updated_at") or ""
            fresh[tid] = {
                "updated": updated,
                "reason": reason,
                "title": subject.get("title"),
                "type": subject.get("type"),
                "repo": repo,
                "url": html_url(subject.get("url"), repo_url),
            }
            if stored is None:
                continue
            old = stored.get(tid)
            if old is not None and old.get("updated", "") >= updated:
                continue
            etype = reason if reason in NOTIFICATION_REASONS else "other"
            self._add(
                Activity(
                    CAT_NOTIFICATIONS,
                    etype,
                    repo=repo,
                    title=subject.get("title"),
                    url=fresh[tid]["url"],
                    extra={
                        "reason": reason,
                        "subject_type": subject.get("type"),
                        "thread_id": tid,
                    },
                )
            )
        self.state["notifications"] = fresh
        self._fill_unread(fresh)

    def _fill_unread(self, threads: dict[str, dict[str, Any]]) -> None:
        snap = self._snapshot
        snap.unread = len(threads)
        by_reason: dict[str, int] = {}
        for thread in threads.values():
            by_reason[thread["reason"]] = by_reason.get(thread["reason"], 0) + 1
        snap.unread_by_reason = by_reason
        latest = sorted(threads.values(), key=lambda t: t["updated"], reverse=True)[:5]
        snap.unread_latest = [
            {k: t[k] for k in ("repo", "title", "reason", "url")} for t in latest
        ]

    # ----------------------------------------------------------------------- CI
    async def _ci(self, repos: list[dict[str, Any]]) -> None:
        if not self._on(CAT_CI):
            self.state.pop("ci", None)
            return
        stored: dict[str, dict[str, Any]] | None = self.state.get("ci")
        fresh: dict[str, dict[str, Any]] = dict(stored or {})
        cutoff = self._now() - timedelta(days=CI_ACTIVE_DAYS)
        failing: list[dict[str, Any]] = []
        any_ok = False
        for repo in repos:
            pushed = parse_time(repo.get("pushedAt"))
            if pushed is None or pushed < cutoff:
                continue
            name = repo["nameWithOwner"]
            if not self._rate_ok("workflow runs"):
                break
            branch = (repo.get("defaultBranchRef") or {}).get("name")
            try:
                resp = await self.client.get(
                    f"/repos/{name}/actions/runs",
                    {"per_page": 30, "exclude_pull_requests": "true"},
                )
            except GitHubPermissionError:
                continue
            any_ok = True
            runs = (resp.data or {}).get("workflow_runs") or []
            latest: dict[str, dict[str, Any]] = {}
            for run in runs:
                if run.get("status") != "completed" or (
                    branch and run.get("head_branch") != branch
                ):
                    continue
                if run.get("event") in ("pull_request", "pull_request_target"):
                    continue
                key = f"{name}#{run.get('workflow_id')}"
                if key not in latest:
                    latest[key] = run
            for key, run in latest.items():
                conclusion = run.get("conclusion")
                state = (
                    "failed"
                    if conclusion in CI_FAILED
                    else "ok"
                    if conclusion in CI_OK
                    else None
                )
                old = fresh.get(key)
                if state is None:
                    continue
                fresh[key] = {
                    "state": state,
                    "run": run.get("id"),
                    "name": run.get("name"),
                    "repo": name,
                    "url": run.get("html_url"),
                }
                if stored is None or (
                    old is not None and old.get("run") == run.get("id")
                ):
                    continue
                previous = (old or {}).get("state", "ok")
                if state == "failed" and previous != "failed":
                    etype = "workflow_failed"
                elif state == "ok" and previous == "failed":
                    etype = "workflow_recovered"
                else:
                    continue
                actor = (run.get("triggering_actor") or run.get("actor") or {}).get(
                    "login"
                )
                self._add(
                    Activity(
                        CAT_CI,
                        etype,
                        repo=name,
                        actor=actor,
                        title=run.get("name"),
                        url=run.get("html_url"),
                        extra={
                            "conclusion": conclusion,
                            "branch": run.get("head_branch"),
                            "run_number": run.get("run_number"),
                            "event": run.get("event"),
                        },
                    )
                )
        for value in fresh.values():
            if value.get("state") == "failed":
                failing.append({k: value.get(k) for k in ("repo", "name", "url")})
        self.state["ci"] = fresh
        self.ci_available = any_ok or self.ci_available
        self._snapshot.failing_workflows = failing

    # ----------------------------------------------------------------- security
    async def _security(self, repos: list[dict[str, Any]]) -> None:
        if not self._on(CAT_SECURITY):
            self.state.pop("security", None)
            self.security_available = None
            return
        stored: dict[str, dict[str, dict[str, Any]]] | None = self.state.get("security")
        due = (
            time.time() - float(self.state.get("security_at") or 0) >= SECURITY_INTERVAL
        )
        if stored is not None and not due:
            self._fill_security(stored)
            return
        fresh: dict[str, dict[str, dict[str, Any]]] = {}
        any_ok = False
        for repo in repos:
            name = repo["nameWithOwner"]
            for kind, (path, etype) in SECURITY_KINDS.items():
                if (
                    time.time() - self._denied.get((name, kind), -DENIED_RETRY)
                    < DENIED_RETRY
                ):
                    if stored and name in stored and kind in stored[name]:
                        fresh.setdefault(name, {})[kind] = stored[name][kind]
                    continue
                if not self._rate_ok("security alerts"):
                    self._fill_security(stored or {})
                    return
                try:
                    items, _ = await self.client.get_pages(
                        f"/repos/{name}/{path}", {"state": "open"}, max_pages=3
                    )
                except GitHubPermissionError:
                    self._denied[(name, kind)] = time.time()
                    continue
                any_ok = True
                alerts = {
                    str(a["number"]): _alert(kind, a)
                    for a in items
                    if a and "number" in a
                }
                fresh.setdefault(name, {})[kind] = alerts
                old = ((stored or {}).get(name) or {}).get(kind)
                if stored is None or old is None:
                    continue
                for number, alert in alerts.items():
                    if number not in old:
                        self._add(
                            Activity(
                                CAT_SECURITY,
                                etype,
                                repo=name,
                                title=alert.get("summary"),
                                url=alert.get("url"),
                                number=int(number),
                                extra={
                                    k: v
                                    for k, v in alert.items()
                                    if k not in ("summary", "url")
                                },
                            )
                        )
                for number, alert in old.items():
                    if number not in alerts:
                        self._add(
                            Activity(
                                CAT_SECURITY,
                                "alert_resolved",
                                repo=name,
                                title=alert.get("summary"),
                                url=alert.get("url"),
                                number=int(number),
                                extra={"kind": kind},
                            )
                        )
        self.state["security"] = fresh
        self.state["security_at"] = time.time()
        self.security_available = any_ok
        self._fill_security(fresh)

    def _fill_security(self, data: dict[str, dict[str, dict[str, Any]]]) -> None:
        if self.security_available is False:
            return
        total = 0
        severity: dict[str, int] = {}
        for kinds in data.values():
            for alerts in kinds.values():
                for alert in alerts.values():
                    total += 1
                    sev = alert.get("severity") or "unknown"
                    severity[sev] = severity.get(sev, 0) + 1
        self._snapshot.security_alerts = total
        self._snapshot.security_by_severity = severity


def _number_from(url: str | None) -> int | None:
    if not url:
        return None
    tail = url.rstrip("/").rsplit("/", 1)[-1]
    return int(tail) if tail.isdigit() else None


def _alert(kind: str, alert: dict[str, Any]) -> dict[str, Any]:
    """Keep the useful fields of a security alert."""
    if kind == "dependabot":
        adv = alert.get("security_advisory") or {}
        vuln = alert.get("security_vulnerability") or {}
        return {
            "kind": kind,
            "severity": (vuln.get("severity") or adv.get("severity") or "").lower()
            or None,
            "summary": adv.get("summary"),
            "package": (
                (vuln.get("package") or {}).get("name")
                or ((alert.get("dependency") or {}).get("package") or {}).get("name")
            ),
            "url": alert.get("html_url"),
        }
    if kind == "code_scanning":
        rule = alert.get("rule") or {}
        return {
            "kind": kind,
            "severity": (
                rule.get("security_severity_level") or rule.get("severity") or ""
            ).lower()
            or None,
            "summary": rule.get("description") or rule.get("name"),
            "url": alert.get("html_url"),
        }
    return {
        "kind": kind,
        "severity": "high",
        "summary": alert.get("secret_type_display_name") or alert.get("secret_type"),
        "url": alert.get("html_url"),
    }
