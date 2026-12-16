"""Tami4 Primo Connect water bar over Bluetooth LE."""

from __future__ import annotations

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_DEVICE_ID, CONF_ADDRESS, Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.typing import ConfigType

from . import protocol
from .bluez_agent import remove_bond
from .const import CONF_POLL_INTERVAL, DEFAULT_POLL_MINUTES, DOMAIN
from .coordinator import PrimoCoordinator

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SENSOR,
    Platform.SWITCH,
]

SERVICE_PREPARE_DRINK = "prepare_drink"
PRESET_SERVICES = {
    "prepare_cold_drink": protocol.COLD_DRINK,
    "prepare_lukewarm_drink": protocol.LUKEWARM_DRINK,
}
ATTR_AMOUNT = "amount"
ATTR_TEMPERATURE = "temperature"

PREPARE_DRINK_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_DEVICE_ID): cv.string,
        vol.Required(ATTR_AMOUNT): vol.All(
            vol.Coerce(int), vol.Range(min=protocol.DRINK_MIN_ML, max=protocol.DRINK_MAX_ML)
        ),
        vol.Required(ATTR_TEMPERATURE): vol.All(
            vol.Coerce(int),
            vol.Range(min=protocol.DRINK_MIN_CELSIUS, max=protocol.DRINK_MAX_CELSIUS),
        ),
    }
)


def _preset_drink_schema(preset: protocol.DrinkPreset) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(ATTR_DEVICE_ID): cv.string,
            vol.Optional(ATTR_AMOUNT): vol.All(
                vol.Coerce(int), vol.Range(min=preset.min_ml, max=protocol.DRINK_MAX_ML)
            ),
        }
    )


CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type PrimoConfigEntry = ConfigEntry[PrimoCoordinator]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async def async_prepare_drink(call: ServiceCall) -> None:
        coordinator = _coordinator_for_device(hass, call.data[ATTR_DEVICE_ID])
        await coordinator.async_prepare_drink(call.data[ATTR_AMOUNT], call.data[ATTR_TEMPERATURE])

    hass.services.async_register(
        DOMAIN, SERVICE_PREPARE_DRINK, async_prepare_drink, schema=PREPARE_DRINK_SCHEMA
    )

    async def async_prepare_preset_drink(call: ServiceCall) -> None:
        coordinator = _coordinator_for_device(hass, call.data[ATTR_DEVICE_ID])
        await coordinator.async_prepare_preset_drink(
            PRESET_SERVICES[call.service], call.data.get(ATTR_AMOUNT)
        )

    for service, preset in PRESET_SERVICES.items():
        hass.services.async_register(
            DOMAIN, service, async_prepare_preset_drink, schema=_preset_drink_schema(preset)
        )
    return True


def _coordinator_for_device(hass: HomeAssistant, device_id: str) -> PrimoCoordinator:
    device = dr.async_get(hass).async_get(device_id)
    if device is not None:
        for entry in hass.config_entries.async_loaded_entries(DOMAIN):
            if (dr.CONNECTION_BLUETOOTH, entry.runtime_data.address) in device.connections:
                return entry.runtime_data
    raise ServiceValidationError(f"{device_id} is not a loaded Tami4 Primo water bar")


async def async_setup_entry(hass: HomeAssistant, entry: PrimoConfigEntry) -> bool:
    coordinator = PrimoCoordinator(hass, entry)
    # Not async_config_entry_first_refresh: a bar out of range must not block setup.
    await coordinator.async_refresh()
    entry.runtime_data = coordinator
    # No reload on an options change: a reload cancels a drink in progress.
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_options_updated(hass: HomeAssistant, entry: PrimoConfigEntry) -> None:
    await entry.runtime_data.async_set_poll_interval(
        entry.options.get(CONF_POLL_INTERVAL, DEFAULT_POLL_MINUTES)
    )


async def async_unload_entry(hass: HomeAssistant, entry: PrimoConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: PrimoConfigEntry) -> None:
    """Remove the stored key from the adapter. The bar keeps its side of the bond."""
    await remove_bond(entry.data[CONF_ADDRESS])
