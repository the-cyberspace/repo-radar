# Repo Radar

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="custom_components/repo_radar/brand/dark_icon.png">
  <img src="custom_components/repo_radar/brand/icon.png" alt="Repo Radar icon: a bell with a notification dot" width="96">
</picture>

[![Marketplace: custom repository](https://img.shields.io/badge/Marketplace-custom%20repository-41BDF5)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=the-cyberspace&repository=repo-radar&category=integration)
[![Latest release](https://img.shields.io/github/v/release/the-cyberspace/repo-radar?label=release)](https://github.com/the-cyberspace/repo-radar/releases/latest)
[![Minimum Home Assistant version (from hacs.json)](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2Fthe-cyberspace%2Frepo-radar%2Fmain%2Fhacs.json&query=%24.homeassistant&label=Home%20Assistant&prefix=%E2%89%A5%20&color=41BDF5&logo=homeassistant&logoColor=white)](https://github.com/the-cyberspace/repo-radar/blob/main/hacs.json)
[![Validate workflow status](https://img.shields.io/github/actions/workflow/status/the-cyberspace/repo-radar/validate.yml?branch=main&label=validate)](https://github.com/the-cyberspace/repo-radar/actions/workflows/validate.yml)
[![Licence](https://img.shields.io/github/license/the-cyberspace/repo-radar?label=licence)](https://github.com/the-cyberspace/repo-radar/blob/main/LICENSE)

[![GitHub stars](https://img.shields.io/github/stars/the-cyberspace/repo-radar?style=flat&label=stars)](https://github.com/the-cyberspace/repo-radar/stargazers)
[![Downloads of all releases](https://img.shields.io/github/downloads/the-cyberspace/repo-radar/total?label=downloads)](https://github.com/the-cyberspace/repo-radar/releases)
[![Last commit](https://img.shields.io/github/last-commit/the-cyberspace/repo-radar?label=last%20commit)](https://github.com/the-cyberspace/repo-radar/commits/main)
[![Open issues](https://img.shields.io/github/issues/the-cyberspace/repo-radar?label=open%20issues)](https://github.com/the-cyberspace/repo-radar/issues)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/dashboard-dark.png">
  <img alt="A Home Assistant dashboard with the Repo Radar sensors (stars, followers, watchers, unread notifications, open issues and pull requests, my open issues and pull requests elsewhere, failing workflows) and a logbook of the latest activity: a new star, a merged pull request in another repository and a mention" src="docs/images/dashboard-light.png">
</picture>

*Example dashboard with the built-in entities and logbook cards, in a test installation. Account, repository and
user names are replaced with example names and the values are example data.*

**See it in action.** Screenshots from a clean Home Assistant 2026.12 test instance (example account and example data): the device page with all sensors and event entities.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/integration-page-dark.png">
  <img alt="The Repo Radar device page in Home Assistant: the sensors (failing workflows, followers, forks, last activity, open issues and pull requests, security alerts, repositories, stars, unread notifications, watchers) and the activity of the event entities" src="docs/images/integration-page-light.png" width="560">
</picture>

**Everything that happens around your GitHub account, as Home Assistant events.** Who starred or forked your
repositories, new followers, issues, pull requests, discussions and comments by others, what happens to your own
pull requests and issues in other projects (merged, closed, labelled, a review), your notification inbox (mentions,
review requests), releases, failing workflows and security alerts. Every category has its own event entity with the
repository, the person, the title and a link, so one automation can send it to your phone.

It works with a personal access token and polling: **no webhook, no GitHub App, no external URL and no Home
Assistant Cloud needed.** Unchanged answers are conditional requests that do not count against GitHub's rate limit.

This project is not affiliated with, endorsed by or sponsored by GitHub, Inc.

## Installation

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=the-cyberspace&repository=repo-radar&category=integration)
[![Open your Home Assistant instance and start setting up this integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=repo_radar)

### Home Assistant Marketplace

1. Open **Settings → Marketplace**, search for **Repo Radar** and open it. The first time you open the
   Marketplace, it asks you to confirm that you understand the risks of community content.
2. Install **Repo Radar** and restart Home Assistant.

Not in the search results yet? Select **Add from link** (top right), paste
`https://github.com/the-cyberspace/repo-radar` and select **Add**; the type is detected automatically. Adding from
a link asks you to connect a GitHub account to the Marketplace first (you enter a one-time code on GitHub).

### Manual

1. Copy `custom_components/repo_radar` from the [latest release](https://github.com/the-cyberspace/repo-radar/releases)
   to `<config>/custom_components/repo_radar`.
2. Restart Home Assistant.

Requires Home Assistant 2026.12 or newer.

## What you can do with it

- Get a phone notification when somebody stars your project, with their name.
- Know right away when your pull request to another project is merged, closed or gets a label (for example a
  catalogue submission).
- Hear about mentions and review requests without keeping the GitHub app open.
- Flash a light when a workflow on the default branch fails, and turn it off when it recovers.
- Show stars, followers and open pull requests on a dashboard.

## What you get

One service device per account.

### Event entities (one per category)

| Category | Event types | Source |
| --- | --- | --- |
| Stars | `star_added` (who, which repository), `star_removed`, `star_milestone` | your repositories |
| Forks | `fork_created` (who, the new fork) | your repositories |
| Watchers | `watcher_added`, `watcher_removed` | your repositories |
| Followers | `follower_added`, `follower_removed`, `follower_milestone` | your account |
| Issues | `issue_opened`, `issue_closed`, `issue_reopened`, `issue_comment` | your repositories, by others |
| Pull requests | `pr_opened`, `pr_closed`, `pr_merged`, `pr_reopened`, `pr_comment`, `pr_review`, `pr_review_comment` | your repositories, by others |
| Discussions | `discussion_created`, `discussion_comment`, `discussion_answered` | your repositories, by others |
| My issues and pull requests elsewhere | `merged`, `closed`, `reopened`, `labeled`, `unlabeled`, `commented`, `reviewed` | what you opened in other people's repositories (last 60 days), for example a pull request to a catalogue that gets merged |
| Notifications | one type per [reason](https://docs.github.com/en/rest/activity/notifications#about-notification-reasons): `mention`, `review_requested`, `assign`, `author`, `comment`, `ci_activity`, `state_change`, `security_alert`, `team_mention`, `invitation`, `manual`, `subscribed`, `approval_requested`, … | your notification inbox (unread threads) |
| Releases | `release_published` (your repositories), `release_followed` (repositories you watch or starred) | |
| Workflows | `workflow_failed`, `workflow_recovered` (per workflow on the default branch) | your repositories pushed to in the last 30 days |
| Security alerts | `dependabot_alert`, `code_scanning_alert`, `secret_scanning_alert`, `alert_resolved` | your repositories, at most once an hour |
| Repositories | `repo_created`, `repo_deleted`, `repo_renamed`, `repo_public`, `repo_private`, `repo_archived`, `repo_unarchived`, `collaborator_added`, `commit_comment` | your repositories |
| People you follow (off by default) | `user_starred`, `user_forked`, `user_created_repo`, `user_made_public` | the people you follow |

Every event carries the attributes `category`, `repo`, `actor` (who did it), `title`, `number`, `url` (the page on
GitHub) and `summary`, a ready-made line in the language of Home Assistant such as
*New star: octo-owner/example-repo (alice)*. Some types add more (`milestone`, `labels`, `added`, `review_state`,
`tag`, `severity`, `package`, `reason`, `conclusion`, …). Your own actions (your own comment, your own star) are never
reported.

The same data is also fired on the event bus as `repo_radar_event`, with `event_type`, `account` and
`config_entry_id` added.

### Sensors

| Sensor | Notes |
| --- | --- |
| Stars, Forks, Watchers | totals of your repositories; *Stars* has the 25 most starred repositories as attribute |
| Followers, Following | *Following* is disabled by default |
| Repositories | attributes: public, private, archived |
| Open issues, Open pull requests | in your repositories, per repository as attribute |
| Discussions | disabled by default |
| Unread notifications | per reason and the five newest as attributes (classic token only) |
| My open issues and pull requests elsewhere | with the list as attribute |
| Failing workflows | with the list as attribute |
| Open security alerts | per severity as attribute |
| Last activity | time of the last reported activity, with the summaries as attribute |
| API requests left | diagnostic: the REST rate limit, its reset time and whether parts were skipped |

## Notifications on your phone

[![Open your Home Assistant instance and show the blueprint import dialog with this blueprint.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fthe-cyberspace%2Frepo-radar%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Frepo_radar%2Fnotify_mobile_app.yaml)

The blueprint [`notify_mobile_app.yaml`](blueprints/automation/repo_radar/notify_mobile_app.yaml) sends
the summary of every new activity of the event entities you pick to a phone with the Companion app. Tapping it
opens the page on GitHub. Optionally limit it to some event types, for example `star_added, merged, mention`.

Or write your own automation:

```yaml
triggers:
  - trigger: state
    entity_id: event.octo_owner_my_issues_and_pull_requests_elsewhere
conditions:
  - condition: template
    value_template: "{{ trigger.to_state.attributes.event_type == 'merged' }}"
actions:
  - action: notify.mobile_app_my_phone
    data:
      title: "Merged 🎉"
      message: "{{ trigger.to_state.attributes.summary }}"
      data:
        url: "{{ trigger.to_state.attributes.url }}"
```

Or listen to the bus event for all categories at once:

```yaml
triggers:
  - trigger: event
    event_type: repo_radar_event
    event_data:
      category: stars
actions:
  - action: persistent_notification.create
    data:
      message: "{{ trigger.event.data.summary }}"
```

## Setup

**Settings → Devices & services → Add integration → Repo Radar**, then paste a personal access token. The
entry is named after your GitHub login; you can add more accounts, each with its own token. YAML configuration is not
supported.

### Token

Create the token at **GitHub → Settings → Developer settings → Personal access tokens**. The integration only reads,
so give the token as little as possible.

**Recommended: a classic token with only the `notifications` scope.** That is the smallest token that reads
everything except private repositories and security alerts. `read:user` and `read:org` are not needed: the
integration reads your public profile, your followers and the repositories you own, and none of that needs a scope.

| What you get | classic, no scope | classic, `notifications` (recommended) | classic, `notifications` + `repo` | fine-grained, read-only |
| --- | --- | --- | --- | --- |
| Stars, forks, watchers, followers, people you follow | ✓ public repositories | ✓ public repositories | ✓ all repositories | ✓ selected repositories |
| Issues, pull requests, discussions, releases, repositories | ✓ public | ✓ public | ✓ all | ✓ selected |
| Your issues and pull requests in other projects | ✓ public projects | ✓ public projects | ✓ including private projects | ✓ public and selected |
| Failing workflows | ✓ public | ✓ public | ✓ all | ✓ with *Actions: read* |
| Notification inbox (mentions, review requests …) | – | ✓ | ✓ | – (GitHub does not allow it) |
| Security alerts (Dependabot, code scanning, secret scanning) | – | – | ✓ | ✓ with the three *alerts: read* permissions |
| Private repositories | – | – | ✓ | ✓ selected |
| Can the token change anything? | no | only notification read-state and subscriptions | **yes: full write access to all your repositories** | no |

- `notifications` lets a token read your notifications and mark them as read or change subscriptions; it gives no
  access to code, issues or settings. The integration only reads the inbox.
- Security alerts and private repositories need `repo`: GitHub has no read-only variant of `repo` (and the
  alternatives `security_events` and `public_repo` also allow writing). Add it only if you accept that; a
  fine-grained token is the read-only way to get them, without the notification inbox.
- A **fine-grained** token: Repository access *all repositories* (or the ones to watch); read-only permissions
  Metadata, Issues, Pull requests, Discussions, Actions, Dependabot alerts, Code scanning alerts, Secret scanning
  alerts; Account permission Followers (read). GitHub does not let fine-grained tokens read the notification inbox
  ([docs](https://docs.github.com/en/rest/activity/notifications)), so the *Notifications* entities are not created.

When a classic token has neither `notifications` nor `repo`, the setup says so and lets you continue without the
inbox or enter another token. A classic token without `security_events`, `public_repo` or `repo` starts without the
category *Security alerts*; switch it on in the options once the token can read them. Missing permissions for
workflows are skipped quietly. Give the
token an expiry date; when it expires Home Assistant asks for a new one (**reauthentication**). **⋮ →
Reconfigure** replaces it earlier.

### Options

**Settings → Devices & services → Repo Radar → Configure.**

| Option | Default | Description |
| --- | --- | --- |
| Categories | all except *People you follow* | Each category gets its own event entity. Switching a category off removes its entities and stops its requests; switching it on starts with a silent baseline. |
| Update interval | 10 min | 5 to 60 minutes. |
| Ignore bots | on | Skips issues, pull requests, comments and reviews by bots such as Dependabot and Renovate. Releases, merges and labels are always reported. |
| Include my forks | off | Also watch your repositories that are forks of other projects. |
| Star milestones | 10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000 | Reported once per repository and once for the whole account. |

## How the data is updated

- **During setup** only the token is checked (one request): a rejected token still asks for a new one and an
  unreachable GitHub still means *retry later*. The start of Home Assistant does not wait for GitHub.
- **First poll** (in the background, right after setup): one GraphQL query for the account plus the followers list and
  the notification inbox, all as a **silent baseline**: nothing is reported. The entities are added when it is done;
  until then they show as unavailable. If it fails, it is tried again after 30 seconds, then after twice as long each
  time (and never sooner than a rate limit asks), up to 15 minutes.
- **20 seconds later** the first full poll takes the baseline of the per-repository feeds, workflows and security
  alerts.
- **Then every 10 minutes** (option): one GraphQL query (repositories with their counts, the newest stargazers, forks,
  watchers and discussions, your issues and pull requests in other repositories, the latest releases of starred
  repositories) and, one after another, conditional REST requests: the events feed of every repository, the received
  events, the followers list, the notification inbox, the workflow runs of active repositories and (once an hour) the
  security alerts. With about 25 repositories a poll makes about 60 requests, of which almost all are answered
  with *304 Not Modified* and do not count against the limit of 5000 requests per hour. The notifications endpoint is
  asked no more often than its `X-Poll-Interval` header allows.
- The baseline is stored in `.storage/repo_radar.<entry id>`, so a restart does not report old news again.
  Feed events older than 24 hours are never reported, and at most 25 events per category per poll (a long
  downtime never floods your phone).
- When fewer than 300 requests are left, the per-repository parts are skipped until the limit resets (the *API
  requests left* sensor shows this). A rate limit answer from GitHub makes the next poll wait until the time GitHub
  asks for.

## How it compares

There are several GitHub integrations for Home Assistant. They are good at different things; pick what fits.
Compared on 18 December 2026, from their documentation:

| | [GitHub](https://www.home-assistant.io/integrations/github/) (built in) | [GitHub Inbox](https://github.com/heidrickla/ha-github-inbox) | [GitHub Pulse](https://github.com/JtheGunner/ha-github-pulse) | [HOLM GitHub](https://github.com/kaaribou/github-holm) | **Repo Radar** |
| --- | --- | --- | --- | --- | --- |
| Scope | repositories you pick | repositories where you install a GitHub App | your account and repositories you add | all repositories of the account | your account, all your repositories and your activity elsewhere |
| How it gets data | polling (sign-in with GitHub) | webhook (needs Home Assistant Cloud or an external URL) | polling (token) | polling (token) | polling (token), no external URL |
| Who starred / forked / followed | – (counts only) | – | – | – (counts only) | ✓ (names, events) |
| Issues and pull requests by others | latest one per repository | ✓ (sidebar panel) | merged pull requests (event) | ✓ (new items, event) | ✓ (opened, closed, merged, comments, reviews) |
| Discussions | latest one per repository | – | – | – | ✓ (new, comments, answered) |
| Your pull requests in other projects (merged, closed, labels, reviews) | – | – | – | – | ✓ |
| Notification inbox (mentions, review requests …) | – | – | review requests | – | ✓ (every reason) |
| Releases | latest per repository | – | ✓ (event) | latest per repository | ✓ (own and followed, event) |
| Workflow failures | – | ✓ | ✓ | ✓ | ✓ (failed and recovered) |
| Security alerts | – | – | – | – | ✓ |
| Contribution statistics, languages, traffic | – | – | ✓ | traffic | – |
| Dashboard card or panel | – | sidebar panel | – | card | – (built-in cards) |

## Privacy and data use

- The token is stored in the config entry and only sent to `api.github.com`. Requests carry the User-Agent
  `HomeAssistant-RepoRadar/<version> HomeAssistant`. Nothing is sent anywhere else; there is no telemetry.
- The baseline in `.storage` holds the logins of your followers and of the people watching your repositories, ids
  of events and notification threads and the state of your own issues and pull requests elsewhere. It is removed
  with the entry.
- Diagnostics leave out the token and the logins and titles; only counts and the shape of the data remain.
- Event attributes contain public GitHub logins and titles. Like every state, they end up in the recorder.

## Known limitations

- GitHub delivers the events feed with a delay of 30 seconds to a few hours; issues, pull requests and releases in
  your repositories can therefore arrive one or more polls late. Stars, forks, watchers, followers, discussions and
  your contributions elsewhere are read directly and are not delayed.
- Only the 20 newest stargazers and forks per repository are compared; above 20 new stars in one poll you get 20
  events and the count. Watcher names are compared up to 100 watchers per repository, followers up to 2000.
- Labels on your own repositories' issues and pull requests are not reported (they are mostly set by bots).
- A notification for activity in your own repository can arrive both as a *Notifications* event and as an
  *Issues* / *Pull requests* event; switch one category off if you only want one.
- The notification inbox needs a classic token.
- Only unread notification threads are reported. A thread you read (or mark as done) on GitHub before the next poll
  does not fire an event.

## Troubleshooting

- **"The token was rejected by GitHub"**: the token is wrong, expired or revoked. Create a new one.
- **"GitHub says the token lacks a scope …"**: GitHub refused to read your repositories with this token. Use a
  classic token with `notifications`, or a fine-grained token with read access to the repositories.
- **No notification entities**: the token is fine-grained, or a classic token without `notifications`. Add the
  scope on GitHub (the token itself stays the same) and reload the entry.
- **Repair "Repo Radar cannot read security alerts"**: the category *Security alerts* is on, but the token cannot
  read them. Open the repair and choose: enter a token that can read them, or **Do not follow security alerts**
  (switches the category off; the repair does not come back).
- **Security alerts stay at 0**: the token needs *Dependabot alerts / Code scanning alerts / Secret scanning alerts:
  read* (fine-grained) or `repo` (classic), and the features must be enabled in the repository.
- **Nothing happens**: the first two polls are a silent baseline. Check the *Last activity* sensor and the
  *API requests left* sensor (`skipped` attribute).
- Diagnostics: **Settings → Devices & services → Repo Radar → ⋮ → Download diagnostics**.

## Removal

Settings → Devices & services → Repo Radar → ⋮ → **Delete**. This also removes the stored baseline. Then
uninstall it in the Marketplace (or delete `custom_components/repo_radar`) and restart Home Assistant.
Revoke the token on GitHub if you no longer need it.

## Languages

The setup, options, entity names, event types, summaries and errors are available in **English** and **Dutch
(Nederlands)**. Home Assistant picks the language of your user profile; other languages fall back to English.

Translations are welcome: copy `custom_components/repo_radar/translations/en.json` to
`<language code>.json`, translate the values (keep keys and placeholders such as `{account}`) and open a pull
request. `tests/test_init.py` checks the keys and placeholders.

### Nederlands

Repo Radar maakt van alles wat er rond je GitHub-account gebeurt een gebeurtenis in Home Assistant: wie je
repository's een ster geeft of forkt, nieuwe volgers, issues, pull requests, discussies en reacties van anderen, wat
er met je eigen pull requests en issues in andere projecten gebeurt (samengevoegd, gesloten, label, beoordeling), je
meldingen-inbox (vermeldingen, beoordelingsverzoeken), releases, mislukte workflows en beveiligingswaarschuwingen.
Elke categorie heeft een eigen gebeurtenisentiteit met repository, persoon, titel en link, plus sensoren voor
sterren, volgers en open issues. Het werkt met een persoonlijk toegangstoken en ophalen (polling): geen webhook,
geen externe URL. De eerste keer ophalen is een stille nulmeting. Met de meegeleverde blueprint stuur je elke
gebeurtenis naar je telefoon. Installeren via **Instellingen → Marketplace** (of handmatig), daarna **Instellingen →
Apparaten & diensten → Integratie toevoegen → Repo Radar**. Alle schermen zijn in het Nederlands vertaald.

## Development

```bash
python3.14 -m venv .venv && .venv/bin/pip install -r requirements_test.txt
.venv/bin/pytest --cov
```

The tests use a fake GitHub account (no network). CI runs hassfest, the Marketplace validation action (`hacs/action`,
once the repository is public), ruff, mypy `--strict` and pytest (coverage at least 95 %).

## Support this project

⭐ If this project is useful to you, please give it a star on GitHub. It helps other Home Assistant users find it,
and it keeps me motivated to keep improving it. Bug reports, ideas and pull requests are just as
welcome: open an issue or a discussion.

## Trademarks

GitHub is a trademark of GitHub, Inc. This project uses the name only to say what it works with, does not use the
GitHub logos or the Octocat and is not affiliated with GitHub, Inc.

## Contributing

New ideas and extensions are always welcome. Open a
[feature request](https://github.com/the-cyberspace/repo-radar/issues/new?template=feature_request.yml) and describe what you would like to see.

## Licence

MIT, see [LICENSE](LICENSE).
