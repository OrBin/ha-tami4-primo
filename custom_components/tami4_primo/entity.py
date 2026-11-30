from __future__ import annotations

from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_CONNECTIVITY_FIRMWARE, CONF_FIRMWARE
from .coordinator import PrimoCoordinator


class PrimoEntity(CoordinatorEntity[PrimoCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: PrimoCoordinator, key: str) -> None:
        super().__init__(coordinator)
        data = coordinator.config_entry.data
        self._attr_unique_id = f"{coordinator.address}_{key}"
        self._attr_device_info = DeviceInfo(
            connections={(CONNECTION_BLUETOOTH, coordinator.address)},
            name="Tami4 Primo",
            manufacturer="Strauss Water",
            model="Tami4 Primo Connect",
            sw_version=data.get(CONF_FIRMWARE),
            hw_version=data.get(CONF_CONNECTIVITY_FIRMWARE),
        )
