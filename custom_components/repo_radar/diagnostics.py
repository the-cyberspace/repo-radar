"""Diagnostics for Repo Radar.

The token is redacted. Logins of other people (followers, watchers, actors)
and titles are left out; only counts and the shape of the state remain.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .const import CONF_TOKEN
from .coordinator import RepoRadarConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: RepoRadarConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    coordinator = entry.runtime_data
    client = coordinator.client
    collector = coordinator.collector
    if coordinator.data is None:
        # The first poll (in the background) has not finished yet.
        return {
            "entry": {
                "data": async_redact_data(dict(entry.data), {CONF_TOKEN}),
                "options": dict(entry.options),
            },
            "started": False,
            "token_kind": client.token_kind,
            "last_error": coordinator.last_error,
        }
    snap = asdict(coordinator.data.snapshot)
    for key in (
        "unread_latest",
        "open_contributions",
        "failing_workflows",
        "stars_per_repo",
        "open_per_repo",
    ):
        value = snap.get(key)
        snap[key] = len(value) if isinstance(value, (list, dict)) else value
    snap = async_redact_data(snap, {"login", "profile_url", "user_id"})
    state = collector.state
    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), {CONF_TOKEN}),
            "options": dict(entry.options),
        },
        "token_kind": client.token_kind,
        "scopes": sorted(client.scopes) if client.scopes is not None else None,
        "rate_limit": asdict(client.rate),
        "graphql_rate_limit": asdict(client.graphql_rate),
        "requests": client.requests,
        "not_modified": client.not_modified,
        "features": {
            "notifications": collector.notifications_available,
            "security": collector.security_available,
            "ci": collector.ci_available,
        },
        "last_error": coordinator.last_error,
        "snapshot": snap,
        "state": {
            key: (len(value) if isinstance(value, (dict, list)) else value)
            for key, value in state.items()
            if key not in ("login",)
        },
        "last_poll_activities": [
            {"category": a.get("category"), "event_type": a.get("event_type")}
            for a in coordinator.data.activities
        ],
    }
