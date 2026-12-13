from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from bleak.exc import BleakError
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection
from homeassistant.components import bluetooth
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from . import protocol
from .const import (
    BOILING_UPDATE_INTERVAL,
    CLOCK_SYNC_INTERVAL,
    CONF_POLL_INTERVAL,
    DEFAULT_POLL_MINUTES,
    DOMAIN,
)
from .protocol import ConfigId, MixStatus

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry

_LOGGER = logging.getLogger(__name__)

# Gets the quantity and temperature of a drink, given the cold water temperature.
type DrinkResolver = Callable[[BleakClientWithServiceCache, int], Awaitable[tuple[int, int]]]


CONNECTION_ERRORS = (BleakError, TimeoutError)
DISCONNECT_TIMEOUT_SECONDS = 10

# The app polls the mix status every second while a drink is on.
DRINK_POLL_SECONDS = 2
# If the status never leaves NONE within this time, the bar did not take the drink.
DRINK_START_GRACE_SECONDS = 15
# Upper bound only. The bar waits 30 s for the button, so a drink normally ends long before.
DRINK_FOLLOW_SECONDS = 15 * 60
ACTIVE_MIX = (MixStatus.IN_PROGRESS, MixStatus.READY)

# The bar pours hot or mixed water only above 85 °C (manual). Below it, a drink still
# reports READY, but the mix button does nothing. Seen live on 2026-12-01 at 74 °C.
# A drink at the cold water temperature needs no hot water: it poured at 52 °C on 2026-12-09.
HOT_READY_CELSIUS = 85
# With the hot water below 85 °C, drinks up to 5 °C above the cold water poured on 2026-12-13.
# At +5 °C some water came from the hot spout, at +3 °C none did.
COLD_MARGIN_CELSIUS = 5
COLD_ONLY_MARGIN_CELSIUS = 3
HEAT_POLL_SECONDS = 5
HEAT_TIMEOUT_SECONDS = 10 * 60

# A read in the same connection returns the written value even when the bar drops it.
WRITE_CHECK_DELAY_SECONDS = 10
# The bar dropped single writes to 7, 9, 17 and 18, but kept a second write 1-2 s later.
REPEAT_WRITE_DELAY_SECONDS = 1.5


class DeviceNotFound(BleakError):
    """Home Assistant has no connectable advertisement for the bar."""


class PairingInProgress(HomeAssistantError):
    """A reconfigure flow is pairing with the bar."""


def async_device_lock(hass: HomeAssistant, address: str) -> asyncio.Lock:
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
    async with async_device_lock(hass, address):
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
        self.poll_interval = timedelta(
            minutes=entry.options.get(CONF_POLL_INTERVAL, DEFAULT_POLL_MINUTES)
        )
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.data[CONF_ADDRESS]}",
            update_interval=self.poll_interval,
        )
        self.address: str = entry.data[CONF_ADDRESS]
        self._drink_task: asyncio.Task[None] | None = None
        self.drink_heating = False
        self._clock_synced_at: datetime | None = None
        # Serializes write-and-check, so a check never sees a later write.
        self._write_lock = asyncio.Lock()
        # Set by a reconfigure flow, so polls do not take the bar's pairing window.
        self.paused = False

    async def _session[T](self, action: Callable[[BleakClientWithServiceCache], Awaitable[T]]) -> T:
        async with async_device_lock(self.hass, self.address):
            # Check under the lock: the pairing flow releases it between attempts.
            if self.paused:
                raise PairingInProgress(
                    "The water bar is pairing with Home Assistant. Try again after the pairing"
                )
            return await _async_run_session_locked(
                self.hass, self.address, action, max_attempts=3, use_services_cache=True
            )

    @property
    def drink_running(self) -> bool:
        return self._drink_task is not None and not self._drink_task.done()

    def _raise_if_drink_running(self) -> None:
        # The drink session holds the only connection, for up to 10 minutes while it heats.
        if self.drink_running:
            raise HomeAssistantError(
                "The water bar is busy with a drink. Try again after the drink is poured"
            )

    async def _async_update_data(self) -> protocol.PrimoState:
        if (self.drink_running or self.paused) and self.data is not None:
            # A drink session updates the data itself.
            return self.data
        if self.paused:
            raise UpdateFailed(f"Pairing with Tami4 Primo {self.address}")
        try:
            state = await self._session(self._sync_clock_and_read)
        except PairingInProgress as err:
            if self.data is not None:
                return self.data
            raise UpdateFailed(str(err)) from err
        except CONNECTION_ERRORS as err:
            # The bar can come back from a power cut with a reset clock.
            self._clock_synced_at = None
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
        self.update_interval = BOILING_UPDATE_INTERVAL if fast else self.poll_interval

    async def async_set_poll_interval(self, minutes: int) -> None:
        self.poll_interval = timedelta(minutes=minutes)
        if self.data is not None:
            self._set_interval_for(self.data)
        # The update_interval setter does not move the poll that is already scheduled.
        # A refresh schedules the next poll with the new interval.
        await self.async_request_refresh()

    async def _sync_clock_and_read(
        self, client: BleakClientWithServiceCache
    ) -> protocol.PrimoState:
        now = dt_util.now()
        if self._clock_synced_at is None or now - self._clock_synced_at >= CLOCK_SYNC_INTERVAL:
            try:
                await protocol.set_machine_time(client, now.hour, now.minute)
            except CONNECTION_ERRORS as err:
                _LOGGER.debug("Clock sync on %s failed: %s", self.address, err)
            else:
                self._clock_synced_at = now
        return await protocol.read_state(client)

    async def async_boil(self) -> None:
        self._raise_if_drink_running()
        await self._session(protocol.start_boil)
        await self.async_request_refresh()

    async def async_write_config(self, config_id: ConfigId, value: int) -> None:
        """Write a config value, then check in a new connection that the bar kept it."""
        self._raise_if_drink_running()

        async def write(client: BleakClientWithServiceCache) -> None:
            await protocol.write_config(client, config_id, value)
            await asyncio.sleep(REPEAT_WRITE_DELAY_SECONDS)
            await protocol.write_config(client, config_id, value)

        async def read(client: BleakClientWithServiceCache) -> int:
            return await protocol.read_config(client, config_id)

        async with self._write_lock:
            try:
                await self._session(write)
            except CONNECTION_ERRORS as err:
                raise HomeAssistantError(f"Cannot write to the water bar: {err}") from err
            await asyncio.sleep(WRITE_CHECK_DELAY_SECONDS)
            try:
                stored = await self._session(read)
            except CONNECTION_ERRORS as err:
                raise HomeAssistantError(
                    f"Sent the change to the water bar, but cannot check that it kept it: {err}"
                ) from err
        _LOGGER.debug(
            "Config %s on %s: wrote %s, bar has %s", config_id, self.address, value, stored
        )
        if self.data is not None:
            self.async_set_updated_data(
                replace(self.data, config={**self.data.config, config_id: stored})
            )
        if stored != value:
            raise HomeAssistantError(
                f"The water bar kept {stored} for {config_id.name}, not {value}"
            )

    async def async_prepare_drink(self, quantity_ml: int, temperature_celsius: int) -> None:
        """Start a drink and return. A background session follows it until it is poured."""
        protocol.mix_payload(quantity_ml, temperature_celsius)

        async def resolve(client: BleakClientWithServiceCache, cold: int) -> tuple[int, int]:
            return quantity_ml, temperature_celsius

        await self._async_start_drink(resolve)

    async def async_prepare_preset_drink(
        self, preset: protocol.DrinkPreset, quantity_ml: int | None
    ) -> None:
        """Start a drink with the bar's own settings for the values not given."""

        async def resolve(client: BleakClientWithServiceCache, cold: int) -> tuple[int, int]:
            return await protocol.read_preset_drink(client, preset, cold, quantity_ml)

        await self._async_start_drink(resolve)

    async def _async_start_drink(self, resolve: DrinkResolver) -> None:
        if self.drink_running:
            raise HomeAssistantError("The water bar is already preparing a drink")
        if self._write_lock.locked():
            # A drink holds the connection for minutes, and the check of the write would wait.
            raise HomeAssistantError(
                "The water bar is busy with a settings change. Try again in a few seconds"
            )
        started: asyncio.Future[None] = self.hass.loop.create_future()
        self._drink_task = self.config_entry.async_create_background_task(
            self.hass,
            self._async_run_drink(resolve, started),
            f"{DOMAIN} drink {self.address}",
        )
        await started

    async def _async_run_drink(self, resolve: DrinkResolver, started: asyncio.Future[None]) -> None:
        async def action(client: BleakClientWithServiceCache) -> None:
            cold, hot = await protocol.read_temperatures(client)
            try:
                quantity_ml, temperature_celsius = await resolve(client, cold)
            except ValueError as err:
                raise ServiceValidationError(str(err)) from err
            mix_celsius = temperature_celsius
            needs_hot = temperature_celsius > cold and hot <= HOT_READY_CELSIUS
            if needs_hot and temperature_celsius <= cold + COLD_MARGIN_CELSIUS:
                mix_celsius = min(temperature_celsius, cold + COLD_ONLY_MARGIN_CELSIUS)
                needs_hot = False
                _LOGGER.debug(
                    "Drink at %s °C pours at %s °C without a boil, cold water at %s °C",
                    temperature_celsius,
                    mix_celsius,
                    cold,
                )
            if needs_hot:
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
            await protocol.start_mix(client, quantity_ml, mix_celsius)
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
        except (PairingInProgress, ServiceValidationError) as err:
            started.set_exception(err)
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
