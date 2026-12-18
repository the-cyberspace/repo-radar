"""Event entities: one per category of activity."""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CAT_NOTIFICATIONS, CATEGORIES, EVENT_TYPES
from .coordinator import RepoRadarConfigEntry, RepoRadarCoordinator
from .entity import RepoRadarEntity

PARALLEL_UPDATES = 0


class ActivityEvent(RepoRadarEntity, EventEntity):
    """Fires for every new activity of one category."""

    def __init__(self, coordinator: RepoRadarCoordinator, category: str) -> None:
        """Initialise the event entity."""
        super().__init__(coordinator, category)
        self.category = category
        self._attr_event_types = list(EVENT_TYPES[category])
        # -1: the activities of the poll that ran before the entity existed
        # (the first poll after a restart) are fired once it is added.
        self._poll = -1

    async def async_added_to_hass(self) -> None:
        """Fire what the poll before setup found, then follow updates."""
        await super().async_added_to_hass()
        self.hass.loop.call_soon(self._handle_coordinator_update)

    @callback
    def _handle_coordinator_update(self) -> None:
        data = self.coordinator.data
        if data.poll == self._poll:
            return
        self._poll = data.poll
        for attrs in data.activities:
            if attrs.get("category") != self.category:
                continue
            event_type = attrs["event_type"]
            self._trigger_event(
                event_type, {k: v for k, v in attrs.items() if k != "event_type"}
            )
            # Write every event, so an automation sees each one.
            self.async_write_ha_state()


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RepoRadarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up one event entity per enabled category."""
    coordinator = entry.runtime_data
    enabled = coordinator.options.categories
    entities = []
    for category in CATEGORIES:
        if category not in enabled:
            continue
        if (
            category == CAT_NOTIFICATIONS
            and coordinator.collector.notifications_available is False
        ):
            continue
        entities.append(ActivityEvent(coordinator, category))
    async_add_entities(entities)
