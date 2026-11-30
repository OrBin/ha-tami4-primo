from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PrimoConfigEntry
from .entity import PrimoEntity
from .protocol import ConfigId, PrimoState


@dataclass(frozen=True, kw_only=True)
class PrimoBinarySensorDescription(BinarySensorEntityDescription):
    value_fn: Callable[[PrimoState], bool]


BINARY_SENSORS = (
    PrimoBinarySensorDescription(
        key="boiling",
        translation_key="boiling",
        device_class=BinarySensorDeviceClass.RUNNING,
        value_fn=lambda s: s.boiling,
    ),
    PrimoBinarySensorDescription(
        key="problem",
        translation_key="problem",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda s: s.error_code is not None,
    ),
    PrimoBinarySensorDescription(
        key="child_lock",
        translation_key="child_lock",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda s: bool(s.config.get(ConfigId.CHILD_LOCK)),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PrimoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(PrimoBinarySensor(coordinator, d) for d in BINARY_SENSORS)


class PrimoBinarySensor(PrimoEntity, BinarySensorEntity):
    entity_description: PrimoBinarySensorDescription

    def __init__(self, coordinator, description: PrimoBinarySensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool:
        return self.entity_description.value_fn(self.coordinator.data)
