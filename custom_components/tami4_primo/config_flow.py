from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

import voluptuous as vol
from bleak_retry_connector import BleakClientWithServiceCache
from homeassistant.components.bluetooth import (
    BluetoothServiceInfoBleak,
    async_discovered_service_info,
)
from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
)

from . import protocol
from .bluez_agent import confirm_pairing_with, remove_bond
from .const import (
    CONF_CONNECTIVITY_FIRMWARE,
    CONF_FIRMWARE,
    CONF_POLL_INTERVAL,
    DEFAULT_POLL_MINUTES,
    DOMAIN,
    MAX_POLL_MINUTES,
    MIN_POLL_MINUTES,
    PAIRING_WINDOW_SECONDS,
)
from .coordinator import (
    CONNECTION_ERRORS,
    PrimoCoordinator,
    async_device_lock,
    async_run_session,
)

ATTEMPT_TIMEOUT_SECONDS = 45
RETRY_DELAY_SECONDS = 5

_LOGGER = logging.getLogger(__name__)


async def _pair_and_identify(client: BleakClientWithServiceCache) -> tuple[str, str]:
    """Bond first, then read.

    The bar does not answer reads from an unbonded device, and it does not start
    pairing by itself. An explicit Pair() reaches its confirmation request, which the
    temporary BlueZ agent answers.
    """
    chars = sorted(c.uuid[4:8] for s in client.services for c in s.characteristics)
    _LOGGER.debug("Connected to %s, characteristics: %s", client.address, chars)
    try:
        async with asyncio.timeout(30):
            await client.pair()
    except (*CONNECTION_ERRORS, NotImplementedError) as err:
        _LOGGER.debug("Bonding with %s failed: %s: %s", client.address, type(err).__name__, err)
    else:
        _LOGGER.debug("Bonded with %s, connected: %s", client.address, client.is_connected)
    try:
        firmware = await protocol.read_firmware(client)
    except CONNECTION_ERRORS as err:
        _LOGGER.debug(
            "Reading firmware from %s failed: %s: %s (connected: %s)",
            client.address,
            type(err).__name__,
            err,
            client.is_connected,
        )
        raise
    _LOGGER.debug("Read firmware %s from %s", firmware, client.address)
    return firmware


class PrimoConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._address: str | None = None
        self._name: str = "Tami4 Primo"
        self._discovered: dict[str, BluetoothServiceInfoBleak] = {}
        self._connect_task: asyncio.Task[tuple[str, str] | None] | None = None
        self._firmware: tuple[str, str] | None = None

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> PrimoOptionsFlow:
        return PrimoOptionsFlow()

    @callback
    def async_remove(self) -> None:
        if self._connect_task is not None:
            self._connect_task.cancel()

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        await self.async_set_unique_id(discovery_info.address)
        self._abort_if_unique_id_configured()
        self._address = discovery_info.address
        self.context["title_placeholders"] = {"name": discovery_info.name}
        return await self.async_step_pair()

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        coordinator = self._loaded_coordinator()
        if coordinator is not None and coordinator.drink_running:
            return self.async_abort(reason="drink_running")
        self._address = self._get_reconfigure_entry().data[CONF_ADDRESS]
        return self.async_show_menu(
            step_id="reconfigure", menu_options=["check_connection", "pair_again"]
        )

    async def async_step_check_connection(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Read the firmware with the current bond. Changes nothing on the adapter."""
        assert self._address is not None
        try:
            async with asyncio.timeout(ATTEMPT_TIMEOUT_SECONDS):
                main, connectivity = await async_run_session(
                    self.hass, self._address, protocol.read_firmware
                )
        except CONNECTION_ERRORS as err:
            _LOGGER.debug("Connection check with %s failed: %s", self._address, err)
            return self.async_abort(
                reason="check_failed", description_placeholders={"address": self._address}
            )
        return self.async_update_reload_and_abort(
            self._get_reconfigure_entry(),
            data_updates={CONF_FIRMWARE: main, CONF_CONNECTIVITY_FIRMWARE: connectivity},
            reason="check_ok",
            reload_even_if_entry_is_unchanged=False,
        )

    async def async_step_pair_again(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pair again, for example after the bar forgot Home Assistant. Keeps the entities.

        Pairing removes the current bond first, so the form warns before it starts.
        """
        if user_input is None:
            return self.async_show_form(
                step_id="pair_again", description_placeholders={"address": self._address}
            )
        return await self.async_step_pair(user_input)

    def _loaded_coordinator(self) -> PrimoCoordinator | None:
        if self.source != SOURCE_RECONFIGURE:
            return None
        entry = self._get_reconfigure_entry()
        if entry.state is not ConfigEntryState.LOADED:
            return None
        return entry.runtime_data

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._address = user_input[CONF_ADDRESS]
            await self.async_set_unique_id(self._address, raise_on_progress=False)
            self._abort_if_unique_id_configured()
            return await self.async_step_pair()

        configured = self._async_current_ids(include_ignore=False)
        for info in async_discovered_service_info(self.hass, connectable=True):
            if protocol.SERVICE_UUID in info.service_uuids and info.address not in configured:
                self._discovered[info.address] = info
        if not self._discovered:
            return self.async_abort(reason="no_devices_found")
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_ADDRESS): vol.In(
                        {a: f"{i.name} ({a})" for a, i in self._discovered.items()}
                    )
                }
            ),
        )

    async def async_step_pair(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show the instructions, then connect in a background task.

        The connection runs as a progress task, so a client that drops the HTTP request
        does not cancel it mid-pairing.
        """
        assert self._address is not None
        if user_input is None and self._connect_task is None:
            return self.async_show_form(
                step_id="pair", description_placeholders={"address": self._address}
            )
        if self._connect_task is None:
            self._connect_task = self.hass.async_create_task(
                self._async_connect_within_window(), eager_start=False
            )
        if not self._connect_task.done():
            return self.async_show_progress(
                step_id="pair",
                progress_action="connecting",
                progress_task=self._connect_task,
                description_placeholders={"address": self._address},
            )
        self._firmware = self._connect_task.result()
        self._connect_task = None
        if self._firmware is None:
            return self.async_show_progress_done(next_step_id="pair_failed")
        return self.async_show_progress_done(next_step_id="finish")

    async def async_step_pair_failed(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return await self.async_step_pair(user_input)
        return self.async_show_form(
            step_id="pair_failed",
            description_placeholders={"address": self._address},
            errors={"base": "cannot_connect"},
        )

    async def async_step_finish(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        assert self._firmware is not None
        main, connectivity = self._firmware
        if self.source == SOURCE_RECONFIGURE:
            return self.async_update_reload_and_abort(
                self._get_reconfigure_entry(),
                data_updates={CONF_FIRMWARE: main, CONF_CONNECTIVITY_FIRMWARE: connectivity},
            )
        return self.async_create_entry(
            title=self._name,
            data={
                CONF_ADDRESS: self._address,
                CONF_FIRMWARE: main,
                CONF_CONNECTIVITY_FIRMWARE: connectivity,
            },
        )

    async def _async_connect_within_window(self) -> tuple[str, str] | None:
        assert self._address is not None
        coordinator = self._loaded_coordinator()
        if coordinator is not None:
            coordinator.paused = True
        try:
            async with async_device_lock(self.hass, self._address):
                await remove_bond(self._address)
            async with confirm_pairing_with(self._address):
                return await self._async_retry_connect()
        finally:
            if coordinator is not None:
                coordinator.paused = False

    async def _async_retry_connect(self) -> tuple[str, str] | None:
        """Retry until the bar's pairing window lets us in."""
        assert self._address is not None
        _LOGGER.info("Connecting to Tami4 Primo %s for pairing", self._address)
        deadline = time.monotonic() + PAIRING_WINDOW_SECONDS
        attempt = 0
        while time.monotonic() < deadline:
            attempt += 1
            _LOGGER.debug("Pairing attempt %s with %s", attempt, self._address)
            try:
                # An attempt hung once with no error, so bound each one.
                async with asyncio.timeout(ATTEMPT_TIMEOUT_SECONDS):
                    firmware = await async_run_session(
                        self.hass,
                        self._address,
                        _pair_and_identify,
                        max_attempts=1,
                        use_services_cache=False,
                    )
            except CONNECTION_ERRORS as err:
                _LOGGER.debug(
                    "Pairing attempt %s with %s failed: %s: %s",
                    attempt,
                    self._address,
                    type(err).__name__,
                    err,
                )
                await asyncio.sleep(RETRY_DELAY_SECONDS)
            except Exception:
                _LOGGER.exception("Unexpected error while pairing with %s", self._address)
                return None
            else:
                _LOGGER.info("Paired with Tami4 Primo %s, firmware %s", self._address, firmware)
                return firmware
        _LOGGER.warning(
            "Could not connect to Tami4 Primo %s within %s s",
            self._address,
            PAIRING_WINDOW_SECONDS,
        )
        return None


class PrimoOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                data={CONF_POLL_INTERVAL: int(user_input[CONF_POLL_INTERVAL])}
            )
        current = self.config_entry.options.get(CONF_POLL_INTERVAL, DEFAULT_POLL_MINUTES)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_POLL_INTERVAL, default=current): NumberSelector(
                        NumberSelectorConfig(
                            min=MIN_POLL_MINUTES,
                            max=MAX_POLL_MINUTES,
                            step=1,
                            unit_of_measurement="min",
                            mode=NumberSelectorMode.BOX,
                        )
                    )
                }
            ),
        )
