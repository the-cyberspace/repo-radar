# Changelog

## Unreleased

- German translation.

## 0.2.3 (2026-12-29)

- A fine-grained token without the account permission *Followers* no longer makes every poll fail. Only the follower
  list is skipped (the last known list is kept); the setup text now lists the permission as well.
- A request that fails halfway through a poll (a timeout, a server error or a rate limit) no longer loses the
  activities found before it. The poll works on a copy of the stored state and only takes it over when the whole
  poll succeeds. It also forgets the ETags of the failed poll, so the next successful poll reports the new star,
  follower or merged pull request after all instead of getting a 304.
- Installation: search for Repo Radar in the Marketplace first; adding it from its link is the fallback.

## 0.2.2 (2026-12-28)

- The integration now has a category (cloud and developer tools), so it is easier to find in Home Assistant. Nothing
  else changes.

## 0.2.1 (2026-12-21)

- Faster start of Home Assistant: during setup only the token is checked (one request). The first poll runs in the
  background and the entities are added when it is done; the full poll 20 seconds later is a background task too, so
  the start no longer waits for it. A rejected token still starts reauthentication and an unreachable GitHub still
  makes the setup retry; a failure in the first poll is retried after 30 seconds, doubling up to 15 minutes.
- Diagnostics work before the first poll has finished.
- The notification blueprint no longer logs a template error when one of its event entities is removed.
- Following security alerts is now an explicit choice. The repair issue for a token that cannot read security
  alerts can be fixed: enter a token that can read them (or the same classic token after adding the scope), or
  choose **Do not follow security alerts**, which switches the category off for that account so the issue does not
  come back. New entries start without the category when the classic token cannot read security alerts; it can be
  switched on in the options later. Existing entries keep their categories: the choice is made in the repair.
- A token that cannot read security alerts (for example a classic token with only the `notifications` scope) no
  longer leaves the *Open security alerts* sensor permanently unavailable. The sensor is removed and a repair issue
  explains which scope or permissions are needed; it comes back by itself once the token can read the alerts. The
  answer is kept across restarts, and the last known number of alerts is shown right after a restart.
- Blueprint: optional *Interruption level (iOS)* input, so informational notifications can arrive silently
  (`passive`) or break through Focus (`time-sensitive`). The default (`active`) keeps the old behaviour.

## 0.2.0 (2026-12-18)

- Renamed from *Notifier for GitHub* to **Repo Radar**: the domain is now `repo_radar`, the bus event
  `repo_radar_event`, the blueprint lives in `blueprints/automation/repo_radar/` and the repository is
  `the-cyberspace/repo-radar`. An entry of the old name must be removed and added again.
- A classic token needs only the `notifications` scope; `read:user` is not used. The setup now tells you when a
  classic token cannot read the notification inbox (and lets you continue without it or enter another token), and
  shows a clear error when GitHub refuses a query for a missing scope.

## 0.1.0 (2026-12-18)

- First version: event entities per category (stars, forks, watchers, followers, issues, pull requests,
  discussions, your issues and pull requests elsewhere, notifications, releases, workflows, security alerts,
  repositories, people you follow), the `repo_radar_event` bus event, sensors, a silent baseline,
  conditional requests, options per category, reauthentication and reconfiguration, diagnostics, English and
  Dutch, and a blueprint for phone notifications.
