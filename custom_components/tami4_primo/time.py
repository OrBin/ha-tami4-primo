"""Wake-up boil times. At these times the bar leaves energy saving and heats the water."""

from __future__ import annotations

from dataclasses import replace
from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PrimoConfigEntry
from .entity import PrimoEntity
from .protocol import Alarm, ConfigId

ALARMS = {
    "wake_up_boil_1_time": ConfigId.FIRST_ALARM,
    "wake_up_boil_2_time": ConfigId.SECOND_ALARM,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PrimoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(PrimoAlarmTime(coordinator, key, cid) for key, cid in ALARMS.items())


class PrimoAlarmTime(PrimoEntity, TimeEntity):
    def __init__(self, coordinator, key: str, config_id: ConfigId) -> None:
        super().__init__(coordinator, key)
        self._attr_translation_key = key
        self._config_id = config_id

    @property
    def native_value(self) -> time | None:
        if self.coordinator.data is None:
            return None
        raw = self.coordinator.data.config.get(self._config_id)
        if raw is None:
            return None
        alarm = Alarm.from_config(raw)
        return time(alarm.hour, alarm.minute)

    async def async_set_value(self, value: time) -> None:
        def set_time(raw: int) -> int:
            return replace(Alarm.from_config(raw), hour=value.hour, minute=value.minute).to_config()

        await self.coordinator.async_update_config(self._config_id, set_time)
