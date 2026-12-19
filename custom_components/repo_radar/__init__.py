"""Repo Radar: activity on your account as events and sensors."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.loader import async_get_integration

from .api import GitHubClient
from .const import (
    CAT_CI,
    CAT_CONTRIBUTIONS,
    CAT_NOTIFICATIONS,
    CAT_SECURITY,
    CATEGORIES,
    CONF_TOKEN,
    DOMAIN,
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
    """Set up an account from a config entry."""
    client = GitHubClient(
        async_get_clientsession(hass),
        entry.data[CONF_TOKEN],
        await async_user_agent(hass),
    )
    coordinator = RepoRadarCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    _async_remove_disabled(hass, entry, coordinator)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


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
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: RepoRadarConfigEntry) -> None:
    """Remove the stored baseline and the repair issue of this entry."""
    ir.async_delete_issue(hass, DOMAIN, f"missing_security_scope_{entry.entry_id}")
    await Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}").async_remove()
