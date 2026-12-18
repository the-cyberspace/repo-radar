"""Base entity for Notifier for GitHub."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import NotifierCoordinator


class NotifierEntity(CoordinatorEntity[NotifierCoordinator]):
    """An entity of the account device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: NotifierCoordinator, key: str) -> None:
        """Initialise the entity."""
        super().__init__(coordinator)
        snap = coordinator.data.snapshot
        uid = coordinator.config_entry.unique_id or coordinator.config_entry.entry_id
        self._attr_translation_key = key
        self._attr_unique_id = f"{uid}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, uid)},
            entry_type=DeviceEntryType.SERVICE,
            name=snap.login,
            model="Account",
            configuration_url=snap.profile_url,
        )
