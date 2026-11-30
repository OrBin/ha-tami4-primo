from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PrimoConfigEntry
from .coordinator import CONNECTION_ERRORS
from .entity import PrimoEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PrimoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([PrimoBoilButton(entry.runtime_data, "boil")])


class PrimoBoilButton(PrimoEntity, ButtonEntity):
    _attr_translation_key = "boil"

    @property
    def available(self) -> bool:
        # Pressing must work even when the last poll failed.
        return True

    async def async_press(self) -> None:
        try:
            await self.coordinator.async_boil()
        except CONNECTION_ERRORS as err:
            raise HomeAssistantError(f"Cannot start boiling: {err}") from err
