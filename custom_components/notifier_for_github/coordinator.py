"""Coordinator for Notifier for GitHub."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import logging
import re
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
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

_LOGGER = logging.getLogger(__name__)
FULL_POLL_DELAY = 20  # seconds after setup

type NotifierConfigEntry = ConfigEntry[NotifierCoordinator]


def parse_milestones(text: str) -> tuple[int, ...]:
    """Parse '10, 25, 50' into a sorted tuple of positive numbers."""
    return tuple(sorted({int(n) for n in re.findall(r"\d+", text or "") if int(n) > 0}))


@dataclass
class NotifierData:
    """What the entities show."""

    poll: int
    snapshot: Snapshot
    activities: list[dict[str, Any]] = field(default_factory=list)
    last_activity: datetime | None = None


class NotifierCoordinator(DataUpdateCoordinator[NotifierData]):
    """Poll one GitHub account."""

    config_entry: NotifierConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: NotifierConfigEntry, client: GitHubClient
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

    async def _async_setup(self) -> None:
        """Load the stored state (the baseline survives a restart)."""
        stored = await self.store.async_load()
        if isinstance(stored, dict):
            self.collector.state.update(stored)
            self._last_activity = dt_util.parse_datetime(
                str(stored.get("last_activity") or "")
            )

    async def _async_update_data(self) -> NotifierData:
        """Poll GitHub once."""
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
        return NotifierData(self._poll, snapshot, out, self._last_activity)

    async def _async_full_poll(self, _now: datetime) -> None:
        self._unsub_full = None
        await self.async_refresh()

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
