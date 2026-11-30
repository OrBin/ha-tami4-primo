from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import replace
from typing import TYPE_CHECKING

from bleak.exc import BleakError
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection
from homeassistant.components import bluetooth
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from . import protocol
from .const import BOILING_UPDATE_INTERVAL, DOMAIN, UPDATE_INTERVAL
from .protocol import ConfigId, MixStatus

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry

_LOGGER = logging.getLogger(__name__)


CONNECTION_ERRORS = (BleakError, TimeoutError)
DISCONNECT_TIMEOUT_SECONDS = 10

# The app polls the mix status every second while a drink is on.
DRINK_POLL_SECONDS = 2
# If the status never leaves NONE within this time, the bar did not take the drink.
DRINK_START_GRACE_SECONDS = 15
# The bar then waits 30 s for the button.
DRINK_FOLLOW_SECONDS = 15 * 60
ACTIVE_MIX = (MixStatus.IN_PROGRESS, MixStatus.READY)

# The bar pours hot or mixed water only above 85 °C (manual). Below it, a drink still
# reports READY, but the mix button does nothing. Seen live on 2026-12-01 at 74 °C.
HOT_READY_CELSIUS = 85
HEAT_POLL_SECONDS = 5
HEAT_TIMEOUT_SECONDS = 10 * 60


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
        self._drink_task: asyncio.Task[None] | None = None
        self.drink_heating = False

    async def _session[T](self, action: Callable[[BleakClientWithServiceCache], Awaitable[T]]) -> T:
        return await async_run_session(self.hass, self.address, action)

    async def _async_update_data(self) -> protocol.PrimoState:
        try:
            state = await self._session(self._sync_clock_and_read)
        except CONNECTION_ERRORS as err:
            raise UpdateFailed(f"Cannot read Tami4 Primo {self.address}: {err}") from err
        _LOGGER.debug("Tami4 Primo %s state: %s", self.address, state)
        self._set_interval_for(state)
        return state

    def async_set_updated_data(self, data: protocol.PrimoState) -> None:
        # Before super(), which schedules the next refresh with the current interval.
        self._set_interval_for(data)
        super().async_set_updated_data(data)

    def _set_interval_for(self, state: protocol.PrimoState) -> None:
        fast = state.boiling or state.mix_status in ACTIVE_MIX
        self.update_interval = BOILING_UPDATE_INTERVAL if fast else UPDATE_INTERVAL

    async def _sync_clock_and_read(
        self, client: BleakClientWithServiceCache
    ) -> protocol.PrimoState:
        now = dt_util.now()
        try:
            await protocol.set_machine_time(client, now.hour, now.minute)
        except BleakError as err:
            _LOGGER.debug("Clock sync on %s failed: %s", self.address, err)
        return await protocol.read_state(client)

    async def async_boil(self) -> None:
        await self._session(protocol.start_boil)
        await self.async_request_refresh()

    async def async_update_config(
        self, config_id: ConfigId, transform: Callable[[int], int]
    ) -> None:
        """Read a config value, write transform(value), and check what the bar kept."""

        async def action(client: BleakClientWithServiceCache) -> tuple[int, int]:
            wanted = transform(await protocol.read_config(client, config_id))
            await protocol.write_config(client, config_id, wanted)
            return wanted, await protocol.read_config(client, config_id)

        try:
            wanted, stored = await self._session(action)
        except CONNECTION_ERRORS as err:
            raise HomeAssistantError(f"Cannot write to the water bar: {err}") from err
        _LOGGER.debug(
            "Config %s on %s: wrote %s, bar has %s", config_id, self.address, wanted, stored
        )
        if self.data is not None:
            self.async_set_updated_data(
                replace(self.data, config={**self.data.config, config_id: stored})
            )
        if stored != wanted:
            raise HomeAssistantError(
                f"The water bar kept {stored} for {config_id.name}, not {wanted}"
            )

    async def async_write_config(self, config_id: ConfigId, value: int) -> None:
        await self.async_update_config(config_id, lambda _: value)

    async def async_prepare_drink(self, quantity_ml: int, temperature_celsius: int) -> None:
        """Start a drink and return. A background session follows it until it is poured."""
        protocol.mix_payload(quantity_ml, temperature_celsius)
        if self._drink_task is not None and not self._drink_task.done():
            raise HomeAssistantError("The water bar is already preparing a drink")
        started: asyncio.Future[None] = self.hass.loop.create_future()
        self._drink_task = self.config_entry.async_create_background_task(
            self.hass,
            self._async_run_drink(quantity_ml, temperature_celsius, started),
            f"{DOMAIN} drink {self.address}",
        )
        await started

    async def _async_run_drink(
        self, quantity_ml: int, temperature_celsius: int, started: asyncio.Future[None]
    ) -> None:
        async def action(client: BleakClientWithServiceCache) -> None:
            _, hot = await protocol.read_temperatures(client)
            if hot <= HOT_READY_CELSIUS:
                await protocol.start_boil(client)
                self.drink_heating = True
                self.async_update_listeners()
                started.set_result(None)
                if not await self._async_wait_for_hot(client):
                    _LOGGER.warning(
                        "Hot water stayed at or below %s °C, so the drink was not sent",
                        HOT_READY_CELSIUS,
                    )
                    return
            await protocol.start_mix(client, quantity_ml, temperature_celsius)
            if not started.done():
                started.set_result(None)
            self.drink_heating = False
            if self.data is not None:
                self.async_set_updated_data(replace(self.data, mix_status=MixStatus.IN_PROGRESS))
            else:
                self.async_update_listeners()
            # Stay connected: the app does too, and a disconnect can cancel the drink.
            await self._async_follow_drink(client)

        try:
            await self._session(action)
        except CONNECTION_ERRORS as err:
            if started.done():
                _LOGGER.warning("Lost the water bar while preparing the drink: %s", err)
            else:
                started.set_exception(HomeAssistantError(f"Cannot start the drink: {err}"))
        finally:
            if not started.done():
                started.cancel()
            if self.drink_heating:
                self.drink_heating = False
                self.async_update_listeners()

    async def _async_wait_for_hot(self, client: BleakClientWithServiceCache) -> bool:
        loop = asyncio.get_running_loop()
        start = loop.time()
        while loop.time() - start < HEAT_TIMEOUT_SECONDS:
            await asyncio.sleep(HEAT_POLL_SECONDS)
            _, hot = await protocol.read_temperatures(client)
            if self.data is not None and self.data.hot_temperature != hot:
                self.async_set_updated_data(replace(self.data, hot_temperature=hot))
            if hot > HOT_READY_CELSIUS:
                return True
        return False

    async def _async_follow_drink(self, client: BleakClientWithServiceCache) -> None:
        loop = asyncio.get_running_loop()
        start = loop.time()
        active = False
        while loop.time() - start < DRINK_FOLLOW_SECONDS:
            status = await protocol.read_mix_status(client)
            if self.data is not None and self.data.mix_status != status:
                self.async_set_updated_data(replace(self.data, mix_status=status))
            if status in ACTIVE_MIX:
                active = True
            elif active or status == MixStatus.ERROR:
                break
            elif loop.time() - start > DRINK_START_GRACE_SECONDS:
                _LOGGER.warning("The water bar did not start the drink (status %s)", status)
                break
            await asyncio.sleep(DRINK_POLL_SECONDS)
        self.async_set_updated_data(await protocol.read_state(client))
