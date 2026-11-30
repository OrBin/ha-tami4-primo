"""Settings with a numeric value. Ranges come from the app's sliders."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberEntityDescription,
)
from homeassistant.const import EntityCategory, UnitOfTemperature, UnitOfTime, UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PrimoConfigEntry
from .entity import PrimoEntity
from .protocol import ConfigId

HOT_LEVEL_MAX = 10


@dataclass(frozen=True, kw_only=True)
class PrimoNumberDescription(NumberEntityDescription):
    config_id: ConfigId
    to_value: Callable[[int], float] = float
    to_raw: Callable[[float], int] = round
    entity_category: EntityCategory | None = EntityCategory.CONFIG


def _cup_size(key: str, config_id: ConfigId) -> PrimoNumberDescription:
    # 0 turns off the measured pour.
    return PrimoNumberDescription(
        key=key,
        translation_key=key,
        config_id=config_id,
        native_min_value=0,
        native_max_value=300,
        native_step=10,
        native_unit_of_measurement=UnitOfVolume.MILLILITERS,
    )


NUMBERS = (
    PrimoNumberDescription(
        key="daily_goal",
        translation_key="daily_goal",
        config_id=ConfigId.DAILY_TARGET,
        native_min_value=0.5,
        native_max_value=10,
        native_step=0.5,
        native_unit_of_measurement=UnitOfVolume.LITERS,
        to_value=lambda raw: raw / 10,
        to_raw=lambda value: round(value * 10),
    ),
    PrimoNumberDescription(
        key="heating_off_after",
        translation_key="heating_off_after",
        config_id=ConfigId.ENERGY_SAVING,
        native_min_value=0,
        native_max_value=240,
        native_step=30,
        native_unit_of_measurement=UnitOfTime.MINUTES,
    ),
    PrimoNumberDescription(
        key="cold_target_temperature",
        translation_key="cold_target_temperature",
        config_id=ConfigId.COLD_TARGET_TEMPERATURE,
        device_class=NumberDeviceClass.TEMPERATURE,
        native_min_value=3,
        native_max_value=20,
        native_step=1,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
    ),
    PrimoNumberDescription(
        key="lukewarm_target_temperature",
        translation_key="lukewarm_target_temperature",
        config_id=ConfigId.MIX_TARGET_TEMPERATURE,
        device_class=NumberDeviceClass.TEMPERATURE,
        native_min_value=20,
        native_max_value=50,
        native_step=1,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
    ),
    # The bar stores a relative level where 0 is the hottest. Shown inverted.
    PrimoNumberDescription(
        key="hot_temperature_level",
        translation_key="hot_temperature_level",
        config_id=ConfigId.HOT_TARGET_TEMPERATURE,
        native_min_value=0,
        native_max_value=HOT_LEVEL_MAX,
        native_step=1,
        to_value=lambda raw: HOT_LEVEL_MAX - raw,
        to_raw=lambda value: HOT_LEVEL_MAX - round(value),
    ),
    _cup_size("cold_cup_size", ConfigId.COLD_CUP_SIZE),
    _cup_size("hot_cup_size", ConfigId.HOT_CUP_SIZE),
    _cup_size("lukewarm_cup_size", ConfigId.MIX_CUP_SIZE),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PrimoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(PrimoNumber(coordinator, d) for d in NUMBERS)


class PrimoNumber(PrimoEntity, NumberEntity):
    entity_description: PrimoNumberDescription

    def __init__(self, coordinator, description: PrimoNumberDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> float | None:
        if self.coordinator.data is None:
            return None
        raw = self.coordinator.data.config.get(self.entity_description.config_id)
        return None if raw is None else self.entity_description.to_value(raw)

    async def async_set_native_value(self, value: float) -> None:
        description = self.entity_description
        await self.coordinator.async_write_config(description.config_id, description.to_raw(value))
