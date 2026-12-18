"""Sensors for Repo Radar."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .collector import Snapshot
from .const import CAT_CI, CAT_CONTRIBUTIONS, CAT_NOTIFICATIONS, CAT_SECURITY
from .coordinator import RepoRadarConfigEntry, RepoRadarCoordinator
from .entity import RepoRadarEntity

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class RepoRadarSensorDescription(SensorEntityDescription):
    """Describes a sensor."""

    value: Callable[[Snapshot], int | None]
    attrs: Callable[[Snapshot], dict[str, Any]] | None = None
    category: str | None = None  # only when this category is enabled


SENSORS: tuple[RepoRadarSensorDescription, ...] = (
    RepoRadarSensorDescription(
        key="stars",
        translation_key="stars",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda s: s.stars,
        attrs=lambda s: {"per_repository": s.stars_per_repo},
    ),
    RepoRadarSensorDescription(
        key="forks",
        translation_key="forks",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda s: s.forks,
    ),
    RepoRadarSensorDescription(
        key="watchers",
        translation_key="watchers",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda s: s.watchers,
    ),
    RepoRadarSensorDescription(
        key="followers",
        translation_key="followers",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda s: s.followers,
    ),
    RepoRadarSensorDescription(
        key="following",
        translation_key="following",
        state_class=SensorStateClass.MEASUREMENT,
        entity_registry_enabled_default=False,
        value=lambda s: s.following,
    ),
    RepoRadarSensorDescription(
        key="repositories",
        translation_key="repositories",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda s: s.repositories,
        attrs=lambda s: {
            "public": s.public_repositories,
            "private": s.private_repositories,
            "archived": s.archived_repositories,
        },
    ),
    RepoRadarSensorDescription(
        key="open_issues",
        translation_key="open_issues",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda s: s.open_issues,
        attrs=lambda s: {
            "per_repository": {
                k: v["issues"] for k, v in s.open_per_repo.items() if v["issues"]
            }
        },
    ),
    RepoRadarSensorDescription(
        key="open_pull_requests",
        translation_key="open_pull_requests",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda s: s.open_pull_requests,
        attrs=lambda s: {
            "per_repository": {
                k: v["pull_requests"]
                for k, v in s.open_per_repo.items()
                if v["pull_requests"]
            }
        },
    ),
    RepoRadarSensorDescription(
        key="discussions",
        translation_key="discussions",
        state_class=SensorStateClass.MEASUREMENT,
        entity_registry_enabled_default=False,
        value=lambda s: s.discussions,
    ),
    RepoRadarSensorDescription(
        key="unread_notifications",
        translation_key="unread_notifications",
        state_class=SensorStateClass.MEASUREMENT,
        category=CAT_NOTIFICATIONS,
        value=lambda s: s.unread,
        attrs=lambda s: {"by_reason": s.unread_by_reason, "latest": s.unread_latest},
    ),
    RepoRadarSensorDescription(
        key="open_contributions",
        translation_key="open_contributions",
        state_class=SensorStateClass.MEASUREMENT,
        category=CAT_CONTRIBUTIONS,
        value=lambda s: len(s.open_contributions),
        attrs=lambda s: {"items": s.open_contributions},
    ),
    RepoRadarSensorDescription(
        key="failing_workflows",
        translation_key="failing_workflows",
        state_class=SensorStateClass.MEASUREMENT,
        category=CAT_CI,
        value=lambda s: (
            None if s.failing_workflows is None else len(s.failing_workflows)
        ),
        attrs=lambda s: {"workflows": s.failing_workflows or []},
    ),
    RepoRadarSensorDescription(
        key="security_alerts",
        translation_key="security_alerts",
        state_class=SensorStateClass.MEASUREMENT,
        category=CAT_SECURITY,
        value=lambda s: s.security_alerts,
        attrs=lambda s: {"by_severity": s.security_by_severity},
    ),
    RepoRadarSensorDescription(
        key="rate_limit_remaining",
        translation_key="rate_limit_remaining",
        entity_category=EntityCategory.DIAGNOSTIC,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda s: None,  # filled from the client, see below
    ),
)


class RepoRadarSensor(RepoRadarEntity, SensorEntity):
    """A number of the account."""

    entity_description: RepoRadarSensorDescription

    def __init__(
        self, coordinator: RepoRadarCoordinator, description: RepoRadarSensorDescription
    ) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def available(self) -> bool:
        """A feature the token may not read is unavailable."""
        collector = self.coordinator.collector
        key = self.entity_description.key
        if key == "unread_notifications" and collector.notifications_available is False:
            return False
        if key == "security_alerts" and collector.security_available is False:
            return False
        return super().available

    @property
    def native_value(self) -> int | None:
        """Return the value."""
        if self.entity_description.key == "rate_limit_remaining":
            return self.coordinator.client.rate.remaining
        return self.entity_description.value(self.coordinator.data.snapshot)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return extra attributes (kept small for the recorder)."""
        snap = self.coordinator.data.snapshot
        if self.entity_description.key == "rate_limit_remaining":
            rate = self.coordinator.client.rate
            return {
                "limit": rate.limit,
                "reset": dt_util.utc_from_timestamp(rate.reset).isoformat()
                if rate.reset
                else None,
                "graphql_remaining": self.coordinator.client.graphql_rate.remaining,
                "throttled": snap.throttled,
                "skipped": snap.skipped,
            }
        if self.entity_description.attrs is None:
            return None
        return self.entity_description.attrs(snap)


class LastActivitySensor(RepoRadarEntity, SensorEntity):
    """When the last activity was reported."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: RepoRadarCoordinator) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator, "last_activity")

    @property
    def native_value(self) -> datetime | None:
        """Return the time of the last reported activity."""
        return self.coordinator.data.last_activity

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the summaries of the last poll with activity (at most 10)."""
        acts = self.coordinator.data.activities
        if not acts:
            return None
        return {"summaries": [a["summary"] for a in acts[:10]]}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RepoRadarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    coordinator = entry.runtime_data
    enabled = coordinator.options.categories
    collector = coordinator.collector
    entities: list[SensorEntity] = []
    for description in SENSORS:
        if description.category and description.category not in enabled:
            continue
        if (
            description.key == "unread_notifications"
            and collector.notifications_available is False
        ):
            continue
        if (
            description.key == "security_alerts"
            and collector.security_available is False
        ):
            continue
        entities.append(RepoRadarSensor(coordinator, description))
    entities.append(LastActivitySensor(coordinator))
    async_add_entities(entities)
