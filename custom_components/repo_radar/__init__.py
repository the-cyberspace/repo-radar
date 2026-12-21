"""Repo Radar: activity on your account as events and sensors."""

from __future__ import annotations

import asyncio
from datetime import datetime

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store
from homeassistant.loader import async_get_integration

from .api import GitHubAuthError, GitHubClient, GitHubError, GitHubRateLimitError
from .const import (
    CAT_CI,
    CAT_CONTRIBUTIONS,
    CAT_NOTIFICATIONS,
    CAT_SECURITY,
    CATEGORIES,
    CONF_TOKEN,
    DOMAIN,
    START_RETRY,
    START_RETRY_MAX,
    STORAGE_VERSION,
    USER_AGENT_NAME,
)
from .coordinator import RepoRadarConfigEntry, RepoRadarCoordinator

PLATFORMS: list[Platform] = [Platform.EVENT, Platform.SENSOR]

# Sensors that only exist while their category is enabled.
CATEGORY_SENSORS = {
    "unread_notifications": CAT_NOTIFICATIONS,
    "open_contributions": CAT_CONTRIBUTIONS,
    "failing_workflows": CAT_CI,
    "security_alerts": CAT_SECURITY,
}


async def async_user_agent(hass: HomeAssistant) -> str:
    """Return a neutral User-Agent (no brand name, no personal data)."""
    integration = await async_get_integration(hass, DOMAIN)
    return f"{USER_AGENT_NAME}/{integration.version} HomeAssistant"


async def async_setup_entry(hass: HomeAssistant, entry: RepoRadarConfigEntry) -> bool:
    """Set up an account from a config entry.

    Only the token is checked here (one request), so a rejected token or an
    unreachable GitHub still ends in reauth or a retry. The first poll runs in
    the background and does not hold up the start of Home Assistant; the
    entities are added once it has data.
    """
    client = GitHubClient(
        async_get_clientsession(hass),
        entry.data[CONF_TOKEN],
        await async_user_agent(hass),
    )
    try:
        await client.get("/user")
    except GitHubAuthError as err:
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN, translation_key="invalid_auth"
        ) from err
    except GitHubRateLimitError as err:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN, translation_key="rate_limited"
        ) from err
    except GitHubError as err:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="cannot_connect",
            translation_placeholders={"error": str(err)},
        ) from err
    coordinator = RepoRadarCoordinator(hass, entry, client)
    await coordinator.async_load_state()
    entry.runtime_data = coordinator
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    coordinator.start = entry.async_create_background_task(
        hass,
        _async_start(hass, entry),
        f"{DOMAIN} first poll {entry.title}",
        # Not eager: the platforms may only be forwarded once the entry is loaded.
        eager_start=False,
    )
    return True


async def _async_start(
    hass: HomeAssistant, entry: RepoRadarConfigEntry, delay: float = START_RETRY
) -> None:
    """Run the first poll, then add the entities.

    After a failure this tries again later with a growing delay (at least as
    long as GitHub asks). A rejected token stops here: the coordinator has
    started reauth, which reloads the entry.
    """
    coordinator = entry.runtime_data
    await coordinator.async_refresh()
    if not coordinator.last_update_success:
        err = coordinator.last_exception
        if not isinstance(err, ConfigEntryAuthFailed):
            wait = max(delay, getattr(err, "retry_after", None) or 0)
            _async_retry_start(hass, entry, wait, min(delay * 2, START_RETRY_MAX))
        return
    _async_remove_disabled(hass, entry, coordinator)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    coordinator.platforms_loaded = True


@callback
def _async_retry_start(
    hass: HomeAssistant, entry: RepoRadarConfigEntry, wait: float, next_delay: float
) -> None:
    """Try the first poll again after a delay."""

    @callback
    def _retry(_now: datetime) -> None:
        entry.runtime_data.start = entry.async_create_background_task(
            hass,
            _async_start(hass, entry, next_delay),
            f"{DOMAIN} first poll {entry.title}",
            eager_start=False,
        )

    entry.async_on_unload(async_call_later(hass, wait, _retry))


def _async_remove_disabled(
    hass: HomeAssistant, entry: RepoRadarConfigEntry, coordinator: RepoRadarCoordinator
) -> None:
    """Remove entities of categories that were switched off in the options."""
    enabled = coordinator.options.categories
    uid = entry.unique_id or entry.entry_id
    registry = er.async_get(hass)
    for reg in er.async_entries_for_config_entry(registry, entry.entry_id):
        key = reg.unique_id.removeprefix(f"{uid}_")
        category = key if key in CATEGORIES else CATEGORY_SENSORS.get(key)
        if category is not None and category not in enabled:
            registry.async_remove(reg.entity_id)
    if CAT_SECURITY not in enabled:
        ir.async_delete_issue(hass, DOMAIN, coordinator.security_issue_id)
    elif coordinator.collector.security_available is False:
        # The token cannot read security alerts: no sensor that stays unavailable.
        coordinator.async_remove_security_sensor()


async def _async_update_listener(
    hass: HomeAssistant, entry: RepoRadarConfigEntry
) -> None:
    """Reload after the options changed."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: RepoRadarConfigEntry) -> bool:
    """Unload a config entry."""
    coordinator = entry.runtime_data
    if coordinator.start is not None and not coordinator.start.done():
        # Still starting: stop that first, the platforms are not set up yet.
        coordinator.start.cancel()
        await asyncio.wait([coordinator.start])
    if not coordinator.platforms_loaded:
        return True
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: RepoRadarConfigEntry) -> None:
    """Remove the stored baseline and the repair issue of this entry."""
    ir.async_delete_issue(hass, DOMAIN, f"missing_security_scope_{entry.entry_id}")
    await Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}").async_remove()
