from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PrimoConfigEntry
from .entity import PrimoEntity
from .protocol import ConfigId, PrimoState


@dataclass(frozen=True, kw_only=True)
class PrimoSensorDescription(SensorEntityDescription):
    value_fn: Callable[[PrimoState], int | str | None]


# Units of the counters below are not verified yet, so they stay raw.
SENSORS = (
    PrimoSensorDescription(
        key="cold_temperature",
        translation_key="cold_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        value_fn=lambda s: s.cold_temperature,
    ),
    PrimoSensorDescription(
        key="hot_temperature",
        translation_key="hot_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        value_fn=lambda s: s.hot_temperature,
    ),
    PrimoSensorDescription(
        key="water_consumed",
        translation_key="water_consumed",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda s: s.water_consumed,
    ),
    PrimoSensorDescription(
        key="total_water_usage",
        translation_key="total_water_usage",
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda s: s.config.get(ConfigId.GLOBAL_WATER_USAGE),
    ),
    PrimoSensorDescription(
        key="filter_time",
        translation_key="filter_time",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda s: s.config.get(ConfigId.FILTER_TIME),
    ),
    PrimoSensorDescription(
        key="uv_time",
        translation_key="uv_time",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda s: s.config.get(ConfigId.UV_TIME),
    ),
    PrimoSensorDescription(
        key="energy_saving",
        translation_key="energy_saving",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda s: s.config.get(ConfigId.ENERGY_SAVING),
    ),
    PrimoSensorDescription(
        key="error",
        translation_key="error",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda s: f"ER{s.error_code}" if s.error_code else "ok",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PrimoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(PrimoSensor(coordinator, d) for d in SENSORS)


class PrimoSensor(PrimoEntity, SensorEntity):
    entity_description: PrimoSensorDescription

    def __init__(self, coordinator, description: PrimoSensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> int | str | None:
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, str] | None:
        if self.entity_description.key == "error":
            return {"raw": self.coordinator.data.error_raw}
        return None
