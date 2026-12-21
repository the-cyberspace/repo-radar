"""Coordinator for Repo Radar."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import logging
import re
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store
from homeassistant.helpers.translation import async_get_translations
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import GitHubAuthError, GitHubClient, GitHubError, GitHubRateLimitError
from .collector import Activity, Collector, Options, Snapshot
from .const import (
    CONF_CATEGORIES,
    CONF_EXCLUDE_BOTS,
    CONF_INCLUDE_FORKS,
    CONF_SCAN_INTERVAL,
    CONF_STAR_MILESTONES,
    DEFAULT_CATEGORIES,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_STAR_MILESTONES,
    DOMAIN,
    EVENT_BUS,
    STORAGE_VERSION,
)

SECURITY_SENSOR_KEY = "security_alerts"
ISSUE_MISSING_SECURITY = "missing_security_scope"

_LOGGER = logging.getLogger(__name__)
FULL_POLL_DELAY = 20  # seconds after setup

type RepoRadarConfigEntry = ConfigEntry[RepoRadarCoordinator]


def parse_milestones(text: str) -> tuple[int, ...]:
    """Parse '10, 25, 50' into a sorted tuple of positive numbers."""
    return tuple(sorted({int(n) for n in re.findall(r"\d+", text or "") if int(n) > 0}))


@dataclass
class RepoRadarData:
    """What the entities show."""

    poll: int
    snapshot: Snapshot
    activities: list[dict[str, Any]] = field(default_factory=list)
    last_activity: datetime | None = None


class RepoRadarCoordinator(DataUpdateCoordinator[RepoRadarData]):
    """Poll one GitHub account."""

    config_entry: RepoRadarConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: RepoRadarConfigEntry, client: GitHubClient
    ) -> None:
        """Initialise the coordinator."""
        minutes = int(entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title}",
            update_interval=timedelta(minutes=minutes),
        )
        self.client = client
        self.store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}"
        )
        self.collector = Collector(client, {})
        self._poll = 0
        self._last_activity: datetime | None = None
        self.last_error: str | None = None
        self._unsub_full: Callable[[], None] | None = None
        # First poll in the background; the platforms follow once it is done.
        self.start: asyncio.Task[None] | None = None
        self.platforms_loaded = False

    @property
    def options(self) -> Options:
        """Return the options of the entry."""
        opts = self.config_entry.options
        return Options(
            categories=frozenset(opts.get(CONF_CATEGORIES, DEFAULT_CATEGORIES)),
            exclude_bots=bool(opts.get(CONF_EXCLUDE_BOTS, True)),
            include_forks=bool(opts.get(CONF_INCLUDE_FORKS, False)),
            star_milestones=parse_milestones(
                opts.get(CONF_STAR_MILESTONES, DEFAULT_STAR_MILESTONES)
            ),
        )

    async def async_load_state(self) -> None:
        """Load the stored state (the baseline survives a restart)."""
        stored = await self.store.async_load()
        if isinstance(stored, dict):
            self.collector.state.update(stored)
            self._last_activity = dt_util.parse_datetime(
                str(stored.get("last_activity") or "")
            )

    async def _async_update_data(self) -> RepoRadarData:
        """Poll GitHub once."""
        security_before = self.collector.security_available
        try:
            snapshot, activities = await self.collector.poll(
                self.options, light=self._poll == 0
            )
        except GitHubAuthError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from err
        except GitHubRateLimitError as err:
            self.last_error = "rate_limited"
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="rate_limited",
                retry_after=err.retry_after,
            ) from err
        except GitHubError as err:
            self.last_error = str(err)
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={"error": str(err)},
            ) from err
        self.last_error = None
        if self._poll == 0:
            # The first poll was light; do the full one soon after setup.
            self._unsub_full = async_call_later(
                self.hass, FULL_POLL_DELAY, self._async_full_poll
            )
        self._poll += 1
        out = await self._publish(activities)
        await self.store.async_save(self.collector.state)
        # After saving: a reload must find the new answer in the store.
        self._async_security_access(security_before)
        return RepoRadarData(self._poll, snapshot, out, self._last_activity)

    @property
    def security_issue_id(self) -> str:
        """Return the repair issue id of this entry."""
        return f"{ISSUE_MISSING_SECURITY}_{self.config_entry.entry_id}"

    def _async_security_access(self, before: bool | None) -> None:
        """Follow whether the token may read security alerts.

        Without access the sensor is removed (it could never get a value) and
        a repair issue names the missing scope. When access appears later,
        the entry reloads so the sensor is created.
        """
        after = self.collector.security_available
        if after is False:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                self.security_issue_id,
                is_fixable=True,
                is_persistent=False,
                data={"entry_id": self.config_entry.entry_id},
                severity=ir.IssueSeverity.WARNING,
                translation_key=ISSUE_MISSING_SECURITY,
                translation_placeholders={"account": self.config_entry.title},
            )
            if before is not False:
                self.async_remove_security_sensor()
            return
        ir.async_delete_issue(self.hass, DOMAIN, self.security_issue_id)
        if after is True and before is False:
            self.hass.config_entries.async_schedule_reload(self.config_entry.entry_id)

    async def async_forget_security_access(self) -> None:
        """Forget the stored answer, so the next full poll asks GitHub again.

        Used after the token or its scopes changed: until the full poll the
        sensor is created and no repair issue is raised.
        """
        self.collector.security_available = None
        self.collector.state["security_at"] = 0
        await self.store.async_save(self.collector.state)

    def async_remove_security_sensor(self) -> None:
        """Remove the security alerts sensor from the entity registry."""
        uid = self.config_entry.unique_id or self.config_entry.entry_id
        registry = er.async_get(self.hass)
        entity_id = registry.async_get_entity_id(
            "sensor", DOMAIN, f"{uid}_{SECURITY_SENSOR_KEY}"
        )
        if entity_id is not None:
            registry.async_remove(entity_id)

    @callback
    def _async_full_poll(self, _now: datetime) -> None:
        """Start the full poll as a background task.

        A background task: the start of Home Assistant does not wait for it.
        """
        self._unsub_full = None
        self.config_entry.async_create_background_task(
            self.hass,
            self.async_refresh(),
            f"{DOMAIN} full poll {self.config_entry.title}",
        )

    async def async_shutdown(self) -> None:
        """Cancel the pending full poll."""
        if self._unsub_full is not None:
            self._unsub_full()
            self._unsub_full = None
        await super().async_shutdown()

    async def _publish(self, activities: list[Activity]) -> list[dict[str, Any]]:
        """Add a translated summary and fire the bus events."""
        if not activities:
            return []
        labels = await async_get_translations(
            self.hass, self.hass.config.language, "entity", {DOMAIN}
        )
        out: list[dict[str, Any]] = []
        login = self.collector.login
        for activity in activities:
            key = (
                f"component.{DOMAIN}.entity.event.{activity.category}"
                f".state_attributes.event_type.state.{activity.event_type}"
            )
            label = labels.get(key, activity.event_type.replace("_", " "))
            attrs = activity.as_dict()
            attrs["summary"] = summary(label, attrs)
            attrs["event_type"] = activity.event_type
            out.append(attrs)
            self.hass.bus.async_fire(
                EVENT_BUS,
                {
                    **attrs,
                    "account": login,
                    "config_entry_id": self.config_entry.entry_id,
                },
            )
        self._last_activity = dt_util.utcnow()
        self.collector.state["last_activity"] = self._last_activity.isoformat()
        return out


def summary(label: str, attrs: dict[str, Any]) -> str:
    """Return one short line: '<label>: <repo> #<n> <title> (<actor>)'."""
    parts = []
    if attrs.get("repo"):
        parts.append(str(attrs["repo"]))
    if attrs.get("number"):
        parts.append(f"#{attrs['number']}")
    if attrs.get("title"):
        parts.append(str(attrs["title"]))
    text = f"{label}: {' '.join(parts)}" if parts else label
    if attrs.get("actor"):
        text = f"{text} ({attrs['actor']})"
    return text
