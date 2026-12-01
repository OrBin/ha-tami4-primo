"""Tami4 Primo Connect water bar over Bluetooth LE."""

from __future__ import annotations

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import ATTR_DEVICE_ID, CONF_ADDRESS, Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.typing import ConfigType

from . import protocol
from .const import DOMAIN
from .coordinator import PrimoCoordinator

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SENSOR,
    Platform.SWITCH,
]

# Entities that earlier versions created and later versions replaced.
RETIRED_ENTITIES = (
    (Platform.SENSOR, "water_consumed"),
    (Platform.SENSOR, "filter_time"),
    (Platform.SENSOR, "uv_time"),
    (Platform.SENSOR, "energy_saving"),
    (Platform.BINARY_SENSOR, "child_lock"),
    (Platform.SENSOR, "filter_replacement_in"),
    (Platform.SENSOR, "uv_lamp_replacement_in"),
    (Platform.NUMBER, "heating_off_after"),
    (Platform.NUMBER, "daily_goal"),
    (Platform.SENSOR, "daily_goal_progress"),
    (Platform.SWITCH, "daily_goal_includes_hot"),
    (Platform.SWITCH, "wake_up_boil_1"),
    (Platform.SWITCH, "wake_up_boil_2"),
    (Platform.TIME, "wake_up_boil_1_time"),
    (Platform.TIME, "wake_up_boil_2_time"),
)

SERVICE_PREPARE_DRINK = "prepare_drink"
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

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type PrimoConfigEntry = ConfigEntry[PrimoCoordinator]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async def async_prepare_drink(call: ServiceCall) -> None:
        coordinator = _coordinator_for_device(hass, call.data[ATTR_DEVICE_ID])
        await coordinator.async_prepare_drink(call.data[ATTR_AMOUNT], call.data[ATTR_TEMPERATURE])

    hass.services.async_register(
        DOMAIN, SERVICE_PREPARE_DRINK, async_prepare_drink, schema=PREPARE_DRINK_SCHEMA
    )
    return True


def _coordinator_for_device(hass: HomeAssistant, device_id: str) -> PrimoCoordinator:
    device = dr.async_get(hass).async_get(device_id)
    if device is not None:
        for entry_id in device.config_entries:
            entry = hass.config_entries.async_get_entry(entry_id)
            if entry and entry.domain == DOMAIN and entry.state is ConfigEntryState.LOADED:
                return entry.runtime_data
    raise ServiceValidationError(f"{device_id} is not a loaded Tami4 Primo water bar")


async def async_setup_entry(hass: HomeAssistant, entry: PrimoConfigEntry) -> bool:
    _remove_retired_entities(hass, entry.data[CONF_ADDRESS])
    coordinator = PrimoCoordinator(hass, entry)
    # Not async_config_entry_first_refresh: a bar out of range must not block setup.
    await coordinator.async_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


def _remove_retired_entities(hass: HomeAssistant, address: str) -> None:
    registry = er.async_get(hass)
    for platform, key in RETIRED_ENTITIES:
        entity_id = registry.async_get_entity_id(platform, DOMAIN, f"{address}_{key}")
        if entity_id is not None:
            registry.async_remove(entity_id)


async def async_unload_entry(hass: HomeAssistant, entry: PrimoConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
