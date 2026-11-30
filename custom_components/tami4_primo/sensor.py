from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfTemperature,
    UnitOfTime,
    UnitOfVolume,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PrimoConfigEntry
from .entity import PrimoEntity
from .protocol import FILTER_LIFETIME_DAYS, UV_LAMP_LIFETIME_DAYS, ConfigId, MixStatus, PrimoState

DRINK_STATUS = {
    MixStatus.NONE: "none",
    MixStatus.IN_PROGRESS: "in_progress",
    MixStatus.READY: "ready",
    MixStatus.ERROR: "error",
}
# Not a bar status: the integration heats the water before it sends a drink.
DRINK_HEATING = "heating"


@dataclass(frozen=True, kw_only=True)
class PrimoSensorDescription(SensorEntityDescription):
    value_fn: Callable[[PrimoState], int | float | str | None]


def _days_left(state: PrimoState, config_id: ConfigId, lifetime: int) -> int | None:
    used = state.config.get(config_id)
    return None if used is None else lifetime - used


def _daily_goal_percent(state: PrimoState) -> float | None:
    # The target is stored in tenths of a liter: percent = ml / (raw * 100) * 100.
    target = state.config.get(ConfigId.DAILY_TARGET)
    return round(state.water_consumed / target, 1) if target else None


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
        key="daily_water_consumed",
        translation_key="daily_water_consumed",
        device_class=SensorDeviceClass.VOLUME,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfVolume.MILLILITERS,
        value_fn=lambda s: s.water_consumed,
    ),
    PrimoSensorDescription(
        key="daily_goal_progress",
        translation_key="daily_goal_progress",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        value_fn=_daily_goal_percent,
    ),
    # A 1 L pour on 2026-12-01 moved it from 5180 to 5181.
    PrimoSensorDescription(
        key="total_water_usage",
        translation_key="total_water_usage",
        device_class=SensorDeviceClass.WATER,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfVolume.LITERS,
        value_fn=lambda s: s.config.get(ConfigId.GLOBAL_WATER_USAGE),
    ),
    PrimoSensorDescription(
        key="filter_life_left",
        translation_key="filter_life_left",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.DAYS,
        value_fn=lambda s: _days_left(s, ConfigId.FILTER_TIME, FILTER_LIFETIME_DAYS),
    ),
    PrimoSensorDescription(
        key="uv_lamp_life_left",
        translation_key="uv_lamp_life_left",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.DAYS,
        value_fn=lambda s: _days_left(s, ConfigId.UV_TIME, UV_LAMP_LIFETIME_DAYS),
    ),
    PrimoSensorDescription(
        key="drink_status",
        translation_key="drink_status",
        device_class=SensorDeviceClass.ENUM,
        options=[*DRINK_STATUS.values(), DRINK_HEATING],
        value_fn=lambda s: DRINK_STATUS.get(s.mix_status),
    ),
    PrimoSensorDescription(
        key="boiling_temperature",
        translation_key="boiling_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda s: s.config.get(ConfigId.BOILING_TEMPERATURE),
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
    def native_value(self) -> int | float | str | None:
        if self.entity_description.key == "drink_status" and self.coordinator.drink_heating:
            return DRINK_HEATING
        if self.coordinator.data is None:
            return None
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, str] | None:
        if self.entity_description.key == "error" and self.coordinator.data is not None:
            return {"raw": self.coordinator.data.error_raw}
        return None
