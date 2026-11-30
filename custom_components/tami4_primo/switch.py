from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PrimoConfigEntry
from .entity import PrimoEntity
from .protocol import Alarm, ConfigId


def _flag(raw: int) -> bool:
    return bool(raw)


def _set_flag(_raw: int, on: bool) -> int:
    return int(on)


def _alarm_enabled(raw: int) -> bool:
    return Alarm.from_config(raw).enabled


def _set_alarm_enabled(raw: int, on: bool) -> int:
    return replace(Alarm.from_config(raw), enabled=on).to_config()


@dataclass(frozen=True, kw_only=True)
class PrimoSwitchDescription(SwitchEntityDescription):
    config_id: ConfigId
    is_on_fn: Callable[[int], bool] = _flag
    # Gets the current raw value, so a switch can change one field of a packed value.
    set_fn: Callable[[int, bool], int] = _set_flag


SWITCHES = (
    PrimoSwitchDescription(
        key="child_lock",
        translation_key="child_lock",
        config_id=ConfigId.CHILD_LOCK,
        entity_category=EntityCategory.CONFIG,
    ),
    PrimoSwitchDescription(
        key="daily_goal_includes_hot",
        translation_key="daily_goal_includes_hot",
        config_id=ConfigId.DAILY_TARGET_INCLUDES_HOT,
        entity_category=EntityCategory.CONFIG,
    ),
    PrimoSwitchDescription(
        key="wake_up_boil_1",
        translation_key="wake_up_boil_1",
        config_id=ConfigId.FIRST_ALARM,
        is_on_fn=_alarm_enabled,
        set_fn=_set_alarm_enabled,
    ),
    PrimoSwitchDescription(
        key="wake_up_boil_2",
        translation_key="wake_up_boil_2",
        config_id=ConfigId.SECOND_ALARM,
        is_on_fn=_alarm_enabled,
        set_fn=_set_alarm_enabled,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PrimoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(PrimoSwitch(coordinator, d) for d in SWITCHES)


class PrimoSwitch(PrimoEntity, SwitchEntity):
    entity_description: PrimoSwitchDescription

    def __init__(self, coordinator, description: PrimoSwitchDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        if self.coordinator.data is None:
            return None
        raw = self.coordinator.data.config.get(self.entity_description.config_id)
        return None if raw is None else self.entity_description.is_on_fn(raw)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._async_set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_set(False)

    async def _async_set(self, on: bool) -> None:
        set_fn = self.entity_description.set_fn
        await self.coordinator.async_update_config(
            self.entity_description.config_id, lambda raw: set_fn(raw, on)
        )
