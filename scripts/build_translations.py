#!/usr/bin/env python3
"""Generate strings.json, translations/en.json, translations/nl.json and icons.json.

Usage: python3 scripts/build_translations.py
One table keeps English and Dutch side by side, so they never drift apart.
"""

from __future__ import annotations

import json
from pathlib import Path

COMP = Path(__file__).resolve().parent.parent / "custom_components" / "repo_radar"

# category: (English name, Dutch name, icon, {event_type: (en, nl)})
CATEGORIES = {
    "stars": (
        "Stars",
        "Sterren",
        "mdi:star-outline",
        {
            "star_added": ("New star", "Nieuwe ster"),
            "star_removed": ("Star removed", "Ster weggehaald"),
            "star_milestone": ("Star milestone", "Sterrenmijlpaal"),
        },
    ),
    "forks": (
        "Forks",
        "Forks",
        "mdi:source-fork",
        {"fork_created": ("New fork", "Nieuwe fork")},
    ),
    "watchers": (
        "Watchers",
        "Watchers",
        "mdi:eye-outline",
        {
            "watcher_added": ("New watcher", "Nieuwe watcher"),
            "watcher_removed": ("Watcher left", "Watcher weg"),
        },
    ),
    "followers": (
        "Followers",
        "Volgers",
        "mdi:account-multiple-outline",
        {
            "follower_added": ("New follower", "Nieuwe volger"),
            "follower_removed": ("Follower left", "Volger weg"),
            "follower_milestone": ("Follower milestone", "Volgersmijlpaal"),
        },
    ),
    "issues": (
        "Issues",
        "Issues",
        "mdi:alert-circle-outline",
        {
            "issue_opened": ("Issue opened", "Issue geopend"),
            "issue_closed": ("Issue closed", "Issue gesloten"),
            "issue_reopened": ("Issue reopened", "Issue heropend"),
            "issue_comment": ("Comment on issue", "Reactie op issue"),
        },
    ),
    "pull_requests": (
        "Pull requests",
        "Pull requests",
        "mdi:source-pull",
        {
            "pr_opened": ("Pull request opened", "Pull request geopend"),
            "pr_closed": ("Pull request closed", "Pull request gesloten"),
            "pr_merged": ("Pull request merged", "Pull request samengevoegd"),
            "pr_reopened": ("Pull request reopened", "Pull request heropend"),
            "pr_comment": ("Comment on pull request", "Reactie op pull request"),
            "pr_review": ("Review", "Beoordeling"),
            "pr_review_comment": ("Review comment", "Opmerking bij beoordeling"),
        },
    ),
    "discussions": (
        "Discussions",
        "Discussies",
        "mdi:forum-outline",
        {
            "discussion_created": ("New discussion", "Nieuwe discussie"),
            "discussion_comment": ("Comment on discussion", "Reactie op discussie"),
            "discussion_answered": ("Discussion answered", "Discussie beantwoord"),
        },
    ),
    "contributions": (
        "My issues and pull requests elsewhere",
        "Mijn issues en pull requests elders",
        "mdi:source-branch-check",
        {
            "merged": ("Merged", "Samengevoegd"),
            "closed": ("Closed", "Gesloten"),
            "reopened": ("Reopened", "Heropend"),
            "labeled": ("Label added", "Label toegevoegd"),
            "unlabeled": ("Label removed", "Label weggehaald"),
            "commented": ("New comment", "Nieuwe reactie"),
            "reviewed": ("New review", "Nieuwe beoordeling"),
        },
    ),
    "notifications": (
        "Notifications",
        "Meldingen",
        "mdi:bell-outline",
        {
            "approval_requested": ("Approval requested", "Goedkeuring gevraagd"),
            "assign": ("Assigned to you", "Aan jou toegewezen"),
            "author": ("Activity on your thread", "Activiteit op jouw onderwerp"),
            "ci_activity": ("Workflow run", "Workflow-run"),
            "comment": ("You commented", "Jij reageerde"),
            "invitation": ("Invitation", "Uitnodiging"),
            "manual": ("Subscribed", "Geabonneerd"),
            "member_feature_requested": ("Feature requested", "Functie aangevraagd"),
            "mention": ("Mention", "Vermelding"),
            "review_requested": ("Review requested", "Beoordeling gevraagd"),
            "security_advisory_credit": (
                "Security advisory credit",
                "Vermelding in beveiligingsadvies",
            ),
            "security_alert": ("Security alert", "Beveiligingswaarschuwing"),
            "state_change": ("State changed", "Status gewijzigd"),
            "subscribed": ("Watched repository", "Gevolgde repository"),
            "team_mention": ("Team mention", "Teamvermelding"),
            "other": ("Other notification", "Andere melding"),
        },
    ),
    "releases": (
        "Releases",
        "Releases",
        "mdi:tag-outline",
        {
            "release_published": ("Own release", "Eigen release"),
            "release_followed": (
                "Release of a followed repository",
                "Release van gevolgde repository",
            ),
        },
    ),
    "ci": (
        "Workflows",
        "Workflows",
        "mdi:progress-check",
        {
            "workflow_failed": ("Workflow failed", "Workflow mislukt"),
            "workflow_recovered": ("Workflow recovered", "Workflow hersteld"),
        },
    ),
    "security": (
        "Security alerts",
        "Beveiligingswaarschuwingen",
        "mdi:shield-alert-outline",
        {
            "dependabot_alert": ("Dependabot alert", "Dependabot-waarschuwing"),
            "code_scanning_alert": ("Code scanning alert", "Codescanwaarschuwing"),
            "secret_scanning_alert": (
                "Secret scanning alert",
                "Waarschuwing gelekt geheim",
            ),
            "alert_resolved": ("Alert resolved", "Waarschuwing opgelost"),
        },
    ),
    "repositories": (
        "Repositories",
        "Repository's",
        "mdi:source-repository",
        {
            "repo_created": ("Repository created", "Repository aangemaakt"),
            "repo_deleted": ("Repository gone", "Repository verdwenen"),
            "repo_renamed": ("Repository renamed", "Repository hernoemd"),
            "repo_public": ("Repository made public", "Repository openbaar gemaakt"),
            "repo_private": ("Repository made private", "Repository privé gemaakt"),
            "repo_archived": ("Repository archived", "Repository gearchiveerd"),
            "repo_unarchived": ("Repository unarchived", "Repository uit archief"),
            "collaborator_added": ("Collaborator added", "Medewerker toegevoegd"),
            "commit_comment": ("Comment on commit", "Reactie op commit"),
        },
    ),
    "following": (
        "People you follow",
        "Mensen die je volgt",
        "mdi:account-eye-outline",
        {
            "user_starred": ("Starred a repository", "Gaf een ster"),
            "user_forked": ("Forked a repository", "Maakte een fork"),
            "user_created_repo": ("Created a repository", "Maakte een repository"),
            "user_made_public": (
                "Made a repository public",
                "Maakte een repository openbaar",
            ),
        },
    ),
}

# key: (English, Dutch, icon)
SENSORS = {
    "stars": ("Stars", "Sterren", "mdi:star-outline"),
    "forks": ("Forks", "Forks", "mdi:source-fork"),
    "watchers": ("Watchers", "Watchers", "mdi:eye-outline"),
    "followers": ("Followers", "Volgers", "mdi:account-multiple-outline"),
    "following": ("Following", "Volgend", "mdi:account-arrow-right-outline"),
    "repositories": ("Repositories", "Repository's", "mdi:source-repository-multiple"),
    "open_issues": ("Open issues", "Open issues", "mdi:alert-circle-outline"),
    "open_pull_requests": (
        "Open pull requests",
        "Open pull requests",
        "mdi:source-pull",
    ),
    "discussions": ("Discussions", "Discussies", "mdi:forum-outline"),
    "unread_notifications": (
        "Unread notifications",
        "Ongelezen meldingen",
        "mdi:bell-badge-outline",
    ),
    "open_contributions": (
        "My open issues and pull requests elsewhere",
        "Mijn open issues en pull requests elders",
        "mdi:source-branch",
    ),
    "failing_workflows": (
        "Failing workflows",
        "Mislukte workflows",
        "mdi:progress-alert",
    ),
    "security_alerts": (
        "Open security alerts",
        "Open beveiligingswaarschuwingen",
        "mdi:shield-alert-outline",
    ),
    "rate_limit_remaining": (
        "API requests left",
        "API-verzoeken over",
        "mdi:speedometer",
    ),
    "last_activity": ("Last activity", "Laatste activiteit", "mdi:history"),
}

TOKEN_HELP = (
    (
        "Create a personal access token at {token_url}. A **classic** token with "
        "only the scope `notifications` is enough for your account, your public "
        "repositories and the notification inbox, and cannot change anything else. "
        "Add `repo` only if you also want private repositories and security alerts: "
        "GitHub has no read-only variant of `repo`, so it also allows writing. A "
        "**fine-grained** token (read-only: Metadata, Issues, Pull requests, "
        "Discussions, Actions, Dependabot alerts, Code scanning alerts, Secret "
        "scanning alerts, plus the account permission Followers) works too, but "
        "GitHub does not allow fine-grained tokens "
        "to read the notification inbox. Security alerts are followed only when "
        "the token can read them; you can switch them on later in the options."
    ),
    (
        "Maak een persoonlijk toegangstoken aan via {token_url}. Een **klassiek** "
        "token met alleen de scope `notifications` is genoeg voor je account, je "
        "openbare repository's en de meldingen-inbox, en kan verder niets wijzigen. "
        "Voeg `repo` alleen toe als je ook privé-repository's en "
        "beveiligingswaarschuwingen wilt: GitHub heeft geen alleen-lezen-variant "
        "van `repo`, dus daarmee mag het token ook schrijven. Een **fijnmazig** "
        "token (alleen lezen: Metadata, Issues, Pull requests, Discussions, "
        "Actions, Dependabot alerts, Code scanning alerts, Secret scanning alerts, "
        "plus het accountrecht Followers) werkt ook, maar daarmee laat GitHub de "
        "meldingen-inbox niet lezen. "
        "Beveiligingswaarschuwingen worden alleen gevolgd als het token ze kan "
        "lezen; je kunt ze later aanzetten in de opties."
    ),
)

SECURITY_CHOICE = (
    (
        "The token of {account} has no access to Dependabot, code scanning or "
        "secret scanning alerts, so the sensor 'Open security alerts' was removed. "
        "Choose what you want:\n\n"
        "- **Use a token that can read security alerts.** A classic token needs "
        "`security_events` (or `repo` for private repositories); both also allow "
        "writing, because GitHub has no read-only variant. A fine-grained token "
        "needs *Dependabot alerts*, *Code scanning alerts* and *Secret scanning "
        "alerts* set to **Read-only**. You can add the scope to the current "
        "classic token at {token_url} and enter the same token again.\n"
        "- **Do not follow security alerts.** The category *Security alerts* is "
        "switched off for this account: no sensor, no requests for alerts and no "
        "repair issue. You can switch it on again in the options at any time."
    ),
    (
        "Het token van {account} heeft geen toegang tot Dependabot-, code "
        "scanning- of secret scanning-waarschuwingen. Daarom is de sensor 'Open "
        "beveiligingswaarschuwingen' verwijderd. Kies wat je wilt:\n\n"
        "- **Een token gebruiken dat beveiligingswaarschuwingen kan lezen.** Een "
        "klassiek token heeft `security_events` nodig (of `repo` voor "
        "privérepository's); met beide mag het token ook schrijven, want GitHub "
        "heeft geen alleen-lezen-variant. Een fijnmazig token heeft *Dependabot "
        "alerts*, *Code scanning alerts* en *Secret scanning alerts* op "
        "**Read-only** nodig. Je kunt de scope via {token_url} aan het huidige "
        "klassieke token toevoegen en hetzelfde token opnieuw invullen.\n"
        "- **Beveiligingswaarschuwingen niet volgen.** De categorie "
        "*Beveiligingswaarschuwingen* gaat uit voor dit account: geen sensor, "
        "geen verzoeken om waarschuwingen en geen reparatie. Je kunt hem altijd "
        "weer aanzetten in de opties."
    ),
)

SCOPE_HINT = (
    (
        "This classic token has the scopes {scopes}. Without `notifications` "
        "GitHub does not let it read the notification inbox (mentions, review "
        "requests), so the *Notifications* entities are not created. Everything "
        "else works for your public repositories. Edit the token at {token_url} "
        "and tick `notifications`, or continue without the inbox."
    ),
    (
        "Dit klassieke token heeft de scopes {scopes}. Zonder `notifications` "
        "laat GitHub het de meldingen-inbox (vermeldingen, beoordelingsverzoeken) "
        "niet lezen, dus de entiteiten *Meldingen* worden niet aangemaakt. De rest "
        "werkt voor je openbare repository's. Pas het token aan via {token_url} "
        "en vink `notifications` aan, of ga verder zonder inbox."
    ),
)


def build(lang: int) -> dict:
    """Return the strings for one language (0 = en, 1 = nl)."""

    def t(pair: tuple[str, str]) -> str:
        return pair[lang]

    token_field = {"token": t(("Personal access token", "Persoonlijk toegangstoken"))}
    token_desc = {
        "token": t(
            (
                "Stored in Home Assistant only and used read-only.",
                "Wordt alleen in Home Assistant bewaard en alleen gebruikt om te lezen.",
            )
        )
    }
    events = {
        cat: {
            "name": t((en, nl)),
            "state_attributes": {
                "event_type": {
                    "state": {k: t(v) for k, v in types.items()},
                }
            },
        }
        for cat, (en, nl, _icon, types) in CATEGORIES.items()
    }
    invalid_auth = t(("The token was rejected by GitHub.", "GitHub weigert het token."))
    cannot_connect = t(("Could not reach GitHub.", "GitHub is niet bereikbaar."))
    return {
        "config": {
            "step": {
                "user": {
                    "title": t(
                        ("Connect a GitHub account", "Een GitHub-account koppelen")
                    ),
                    "description": t(TOKEN_HELP),
                    "data": token_field,
                    "data_description": token_desc,
                },
                "reauth_confirm": {
                    "title": t(
                        ("New token for {account}", "Nieuw token voor {account}")
                    ),
                    "description": t(
                        (
                            "The token of {account} no longer works (expired or revoked). Create a new one at {token_url}.",
                            "Het token van {account} werkt niet meer (verlopen of ingetrokken). Maak een nieuw token aan via {token_url}.",
                        )
                    ),
                    "data": token_field,
                    "data_description": token_desc,
                },
                "reconfigure": {
                    "title": t(
                        (
                            "Replace the token of {account}",
                            "Token van {account} vervangen",
                        )
                    ),
                    "description": t(
                        (
                            "Paste a new token of the same account. Create one at {token_url}.",
                            "Plak een nieuw token van hetzelfde account. Aanmaken via {token_url}.",
                        )
                    ),
                    "data": token_field,
                    "data_description": token_desc,
                },
                "missing_scopes": {
                    "title": t(
                        (
                            "Token without access to notifications",
                            "Token zonder toegang tot meldingen",
                        )
                    ),
                    "description": t(SCOPE_HINT),
                    "menu_options": {
                        "accept_scopes": t(
                            (
                                "Continue without the notification inbox",
                                "Verder zonder meldingen-inbox",
                            )
                        ),
                        "new_token": t(
                            ("Enter another token", "Een ander token invoeren")
                        ),
                    },
                },
            },
            "error": {
                "invalid_auth": invalid_auth,
                "cannot_connect": cannot_connect,
                "missing_scopes": t(
                    (
                        "GitHub says the token lacks a scope needed to read your repositories. Use a classic token with at least `notifications`, or a fine-grained token with read access to the repositories.",
                        "GitHub meldt dat het token een scope mist om je repository's te lezen. Gebruik een klassiek token met minstens `notifications`, of een fijnmazig token met leestoegang tot de repository's.",
                    )
                ),
            },
            "abort": {
                "already_configured": t(
                    ("This account is already set up.", "Dit account is al ingesteld.")
                ),
                "reauth_successful": t(
                    ("The token was updated.", "Het token is bijgewerkt.")
                ),
                "reconfigure_successful": t(
                    ("The token was replaced.", "Het token is vervangen.")
                ),
                "wrong_account": t(
                    (
                        "This token belongs to another account. Add that account as a new entry instead.",
                        "Dit token hoort bij een ander account. Voeg dat account toe als nieuwe vermelding.",
                    )
                ),
            },
        },
        "options": {
            "step": {
                "init": {
                    "title": t(("What to watch", "Wat volgen")),
                    "data": {
                        "categories": t(("Categories", "Categorieën")),
                        "scan_interval": t(("Update interval", "Bijwerkinterval")),
                        "exclude_bots": t(("Ignore bots", "Bots negeren")),
                        "include_forks": t(("Include my forks", "Mijn forks meenemen")),
                        "star_milestones": t(("Star milestones", "Sterrenmijlpalen")),
                    },
                    "data_description": {
                        "categories": t(
                            (
                                "Each category gets its own event entity. Switching a category off removes its entities; switching it on starts with a silent baseline.",
                                "Elke categorie krijgt een eigen gebeurtenisentiteit. Een categorie uitzetten verwijdert de entiteiten; aanzetten begint met een stille nulmeting.",
                            )
                        ),
                        "scan_interval": t(
                            (
                                "Minutes between two polls (5 to 60). Unchanged answers do not count against the rate limit.",
                                "Minuten tussen twee keer ophalen (5 tot 60). Ongewijzigde antwoorden tellen niet mee voor de limiet.",
                            )
                        ),
                        "exclude_bots": t(
                            (
                                "Skip issues, pull requests, comments and reviews by bots such as Dependabot and Renovate. Releases, merges and labels are always reported.",
                                "Sla issues, pull requests, reacties en beoordelingen van bots als Dependabot en Renovate over. Releases, samenvoegingen en labels worden altijd gemeld.",
                            )
                        ),
                        "include_forks": t(
                            (
                                "Also watch repositories that are forks of other projects.",
                                "Ook repository's volgen die een fork van een ander project zijn.",
                            )
                        ),
                        "star_milestones": t(
                            (
                                "Numbers separated by commas; a milestone is reported once per repository and once for the whole account.",
                                "Getallen gescheiden door komma's; een mijlpaal wordt één keer per repository en één keer voor het hele account gemeld.",
                            )
                        ),
                    },
                }
            }
        },
        "selector": {
            "categories": {
                "options": {
                    cat: t((en, nl)) for cat, (en, nl, _i, _t) in CATEGORIES.items()
                }
            }
        },
        "entity": {
            "event": events,
            "sensor": {k: {"name": t((en, nl))} for k, (en, nl, _i) in SENSORS.items()},
        },
        "exceptions": {
            "invalid_auth": {
                "message": t(
                    ("The token was rejected by GitHub.", "GitHub weigert het token.")
                )
            },
            "rate_limited": {
                "message": t(
                    (
                        "GitHub's rate limit was reached; the next poll waits until it resets.",
                        "De limiet van GitHub is bereikt; de volgende keer ophalen wacht tot die weer vrij is.",
                    )
                )
            },
            "cannot_connect": {
                "message": t(
                    (
                        "Could not read GitHub: {error}",
                        "GitHub kon niet gelezen worden: {error}",
                    )
                )
            },
        },
        "issues": {
            "missing_security_scope": {
                "title": t(
                    (
                        "Repo Radar cannot read security alerts for {account}",
                        "Repo Radar kan de beveiligingswaarschuwingen van {account} niet lezen",
                    )
                ),
                "fix_flow": {
                    "step": {
                        "init": {
                            "title": t(
                                (
                                    "Security alerts for {account}",
                                    "Beveiligingswaarschuwingen voor {account}",
                                )
                            ),
                            "description": t(SECURITY_CHOICE),
                            "menu_options": {
                                "new_token": t(
                                    (
                                        "Use a token that can read security alerts",
                                        "Een token gebruiken dat beveiligingswaarschuwingen kan lezen",
                                    )
                                ),
                                "stop_following": t(
                                    (
                                        "Do not follow security alerts",
                                        "Beveiligingswaarschuwingen niet volgen",
                                    )
                                ),
                            },
                        },
                        "new_token": {
                            "title": t(
                                (
                                    "Token with access to security alerts",
                                    "Token met toegang tot beveiligingswaarschuwingen",
                                )
                            ),
                            "description": t(
                                (
                                    "Paste a token of {account} that can read security alerts: a classic token with `security_events` or `repo`, or a fine-grained token with the three *alerts* permissions set to **Read-only**. Create or edit one at {token_url}. The sensor comes back after the next full poll.",
                                    "Plak een token van {account} dat beveiligingswaarschuwingen kan lezen: een klassiek token met `security_events` of `repo`, of een fijnmazig token met de drie *alerts*-rechten op **Read-only**. Maak of wijzig er een via {token_url}. De sensor komt terug na de volgende volledige update.",
                                )
                            ),
                            "data": token_field,
                            "data_description": token_desc,
                        },
                    },
                    "error": {
                        "invalid_auth": invalid_auth,
                        "cannot_connect": cannot_connect,
                        "missing_scopes": t(
                            (
                                "GitHub says the token lacks a scope needed to read your repositories.",
                                "Volgens GitHub mist het token een scope die nodig is om je repository's te lezen.",
                            )
                        ),
                        "wrong_account": t(
                            (
                                "This token belongs to another account.",
                                "Dit token hoort bij een ander account.",
                            )
                        ),
                        "no_security_scope": t(
                            (
                                "This classic token has the scopes {scopes}, which cannot read security alerts. Add `security_events` or `repo`, or choose not to follow security alerts.",
                                "Dit klassieke token heeft de scopes {scopes}; daarmee kan het geen beveiligingswaarschuwingen lezen. Voeg `security_events` of `repo` toe, of kies ervoor beveiligingswaarschuwingen niet te volgen.",
                            )
                        ),
                    },
                },
            }
        },
    }


def icons() -> dict:
    """Return icons.json."""
    return {
        "entity": {
            "event": {
                cat: {"default": icon} for cat, (_e, _n, icon, _t) in CATEGORIES.items()
            },
            "sensor": {k: {"default": icon} for k, (_e, _n, icon) in SENSORS.items()},
        }
    }


def main() -> None:
    """Write the files."""

    def dump(path: Path, data: dict) -> None:
        path.write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    en = build(0)
    dump(COMP / "strings.json", en)
    dump(COMP / "translations" / "en.json", en)
    dump(COMP / "translations" / "nl.json", build(1))
    dump(COMP / "icons.json", icons())
    print("strings.json, en.json, nl.json, icons.json written")


if __name__ == "__main__":
    main()
