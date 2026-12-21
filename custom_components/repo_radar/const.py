"""Constants for Repo Radar."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "repo_radar"
USER_AGENT_NAME: Final = "HomeAssistant-RepoRadar"
EVENT_BUS: Final = "repo_radar_event"
STORAGE_VERSION: Final = 1

CONF_TOKEN: Final = "token"
CONF_SCAN_INTERVAL: Final = "scan_interval"
CONF_CATEGORIES: Final = "categories"
CONF_EXCLUDE_BOTS: Final = "exclude_bots"
CONF_INCLUDE_FORKS: Final = "include_forks"
CONF_STAR_MILESTONES: Final = "star_milestones"

DEFAULT_SCAN_INTERVAL: Final = 10  # minutes
MIN_SCAN_INTERVAL: Final = 5
MAX_SCAN_INTERVAL: Final = 60
# The first poll runs in the background; after a failure it retries after
# START_RETRY seconds, doubling up to START_RETRY_MAX.
START_RETRY: Final = 30
START_RETRY_MAX: Final = 900
DEFAULT_STAR_MILESTONES: Final = "10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000"
FOLLOWER_MILESTONES: Final = (10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000)

# At most this many events per category per poll: a long downtime or a
# burst of activity must never flood the phone.
MAX_EVENTS_PER_CATEGORY: Final = 25
# Feed events older than this are not reported after a restart.
MAX_EVENT_AGE_HOURS: Final = 24
# Look-back window for the own issues and pull requests in other repositories.
CONTRIBUTION_WINDOW_DAYS: Final = 60
# CI runs are only read for repositories pushed to in this window.
CI_ACTIVE_DAYS: Final = 30
# Security alerts are read at most this often (seconds).
SECURITY_INTERVAL: Final = 3600
# Keep this many REST requests in reserve; optional parts are skipped below it.
RATE_LIMIT_RESERVE: Final = 300
MAX_REPOSITORIES: Final = 300
MAX_FOLLOWER_PAGES: Final = 20

CAT_STARS: Final = "stars"
CAT_FORKS: Final = "forks"
CAT_WATCHERS: Final = "watchers"
CAT_FOLLOWERS: Final = "followers"
CAT_ISSUES: Final = "issues"
CAT_PULL_REQUESTS: Final = "pull_requests"
CAT_DISCUSSIONS: Final = "discussions"
CAT_CONTRIBUTIONS: Final = "contributions"
CAT_NOTIFICATIONS: Final = "notifications"
CAT_RELEASES: Final = "releases"
CAT_CI: Final = "ci"
CAT_SECURITY: Final = "security"
CAT_REPOSITORIES: Final = "repositories"
CAT_FOLLOWING: Final = "following"

# Category -> event types (the event entity of that category offers these).
EVENT_TYPES: Final[dict[str, list[str]]] = {
    CAT_STARS: ["star_added", "star_removed", "star_milestone"],
    CAT_FORKS: ["fork_created"],
    CAT_WATCHERS: ["watcher_added", "watcher_removed"],
    CAT_FOLLOWERS: ["follower_added", "follower_removed", "follower_milestone"],
    CAT_ISSUES: [
        "issue_opened",
        "issue_closed",
        "issue_reopened",
        "issue_comment",
    ],
    CAT_PULL_REQUESTS: [
        "pr_opened",
        "pr_closed",
        "pr_merged",
        "pr_reopened",
        "pr_comment",
        "pr_review",
        "pr_review_comment",
    ],
    CAT_DISCUSSIONS: [
        "discussion_created",
        "discussion_comment",
        "discussion_answered",
    ],
    CAT_CONTRIBUTIONS: [
        "merged",
        "closed",
        "reopened",
        "labeled",
        "unlabeled",
        "commented",
        "reviewed",
    ],
    CAT_NOTIFICATIONS: [
        "approval_requested",
        "assign",
        "author",
        "ci_activity",
        "comment",
        "invitation",
        "manual",
        "member_feature_requested",
        "mention",
        "review_requested",
        "security_advisory_credit",
        "security_alert",
        "state_change",
        "subscribed",
        "team_mention",
        "other",
    ],
    CAT_RELEASES: ["release_published", "release_followed"],
    CAT_CI: ["workflow_failed", "workflow_recovered"],
    CAT_SECURITY: [
        "dependabot_alert",
        "code_scanning_alert",
        "secret_scanning_alert",
        "alert_resolved",
    ],
    CAT_REPOSITORIES: [
        "repo_created",
        "repo_deleted",
        "repo_renamed",
        "repo_public",
        "repo_private",
        "repo_archived",
        "repo_unarchived",
        "collaborator_added",
        "commit_comment",
    ],
    CAT_FOLLOWING: [
        "user_starred",
        "user_forked",
        "user_created_repo",
        "user_made_public",
    ],
}
CATEGORIES: Final = list(EVENT_TYPES)
# Activity of the people you follow is noisy: off until switched on.
DEFAULT_CATEGORIES: Final = [c for c in CATEGORIES if c != CAT_FOLLOWING]
# A classic token with one of these scopes can read security alerts
# (`public_repo` only for public repositories).
SECURITY_SCOPES: Final = frozenset({"repo", "security_events", "public_repo"})

NOTIFICATION_REASONS: Final = frozenset(EVENT_TYPES[CAT_NOTIFICATIONS]) - {"other"}
CI_FAILED: Final = frozenset({"failure", "timed_out", "startup_failure"})
CI_OK: Final = frozenset({"success"})
