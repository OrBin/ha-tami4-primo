from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING

from bleak.exc import BleakError
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection
from homeassistant.components import bluetooth
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from . import protocol
from .const import BOILING_UPDATE_INTERVAL, DOMAIN, UPDATE_INTERVAL

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry

_LOGGER = logging.getLogger(__name__)


CONNECTION_ERRORS = (BleakError, TimeoutError)
DISCONNECT_TIMEOUT_SECONDS = 10


class DeviceNotFound(BleakError):
    """Home Assistant has no connectable advertisement for the bar."""


def _device_lock(hass: HomeAssistant, address: str) -> asyncio.Lock:
    """One lock per bar, shared by setup flows and the coordinator.

    Parallel connects to the same bar fail in BlueZ with InProgress and break pairing.
    """
    locks: dict[str, asyncio.Lock] = hass.data.setdefault(DOMAIN, {}).setdefault("locks", {})
    return locks.setdefault(address, asyncio.Lock())


async def async_run_session[T](
    hass: HomeAssistant,
    address: str,
    action: Callable[[BleakClientWithServiceCache], Awaitable[T]],
    max_attempts: int = 3,
    use_services_cache: bool = True,
) -> T:
    async with _device_lock(hass, address):
        return await _async_run_session_locked(
            hass, address, action, max_attempts, use_services_cache
        )


async def _async_run_session_locked[T](
    hass: HomeAssistant,
    address: str,
    action: Callable[[BleakClientWithServiceCache], Awaitable[T]],
    max_attempts: int,
    use_services_cache: bool,
) -> T:
    ble_device = bluetooth.async_ble_device_from_address(hass, address, connectable=True)
    if ble_device is None:
        raise DeviceNotFound(f"No connectable Bluetooth adapter or proxy sees {address}")
    client = await establish_connection(
        BleakClientWithServiceCache,
        ble_device,
        ble_device.name or address,
        max_attempts=max_attempts,
        use_services_cache=use_services_cache,
    )
    try:
        return await action(client)
    finally:
        if client.is_connected:
            try:
                await protocol.send_disconnect_event(client)
            except CONNECTION_ERRORS as err:
                _LOGGER.debug("Disconnect event to %s failed: %s", address, err)
        try:
            async with asyncio.timeout(DISCONNECT_TIMEOUT_SECONDS):
                await client.disconnect()
        except CONNECTION_ERRORS as err:
            _LOGGER.debug("Disconnect from %s failed: %s", address, err)


class PrimoCoordinator(DataUpdateCoordinator[protocol.PrimoState]):
    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.data[CONF_ADDRESS]}",
            update_interval=UPDATE_INTERVAL,
        )
        self.address: str = entry.data[CONF_ADDRESS]

    async def _session[T](self, action: Callable[[BleakClientWithServiceCache], Awaitable[T]]) -> T:
        return await async_run_session(self.hass, self.address, action)

    async def _async_update_data(self) -> protocol.PrimoState:
        try:
            state = await self._session(protocol.read_state)
        except CONNECTION_ERRORS as err:
            raise UpdateFailed(f"Cannot read Tami4 Primo {self.address}: {err}") from err
        _LOGGER.debug("Tami4 Primo %s state: %s", self.address, state)
        self.update_interval = BOILING_UPDATE_INTERVAL if state.boiling else UPDATE_INTERVAL
        return state

    async def async_boil(self) -> None:
        await self._session(protocol.start_boil)
        await self.async_request_refresh()
