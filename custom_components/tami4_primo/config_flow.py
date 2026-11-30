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
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_ADDRESS

from . import protocol
from .const import (
    CONF_CONNECTIVITY_FIRMWARE,
    CONF_FIRMWARE,
    DOMAIN,
    PAIRING_WINDOW_SECONDS,
)
from .coordinator import CONNECTION_ERRORS, async_run_session

_LOGGER = logging.getLogger(__name__)


async def _pair_and_identify(client: BleakClientWithServiceCache) -> tuple[str, str]:
    firmware = await protocol.read_firmware(client)
    # Bonding is not proven to be needed; the bar may only remember the address.
    try:
        async with asyncio.timeout(20):
            await client.pair()
    except (*CONNECTION_ERRORS, NotImplementedError) as err:
        _LOGGER.debug("Bonding with %s failed, continuing: %s", client.address, err)
    return firmware


class PrimoConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._address: str | None = None
        self._name: str = "Tami4 Primo"
        self._discovered: dict[str, BluetoothServiceInfoBleak] = {}

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        await self.async_set_unique_id(discovery_info.address)
        self._abort_if_unique_id_configured()
        self._address = discovery_info.address
        self.context["title_placeholders"] = {"name": discovery_info.name}
        return await self.async_step_pair()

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
        assert self._address is not None
        errors: dict[str, str] = {}
        if user_input is not None:
            firmware = await self._async_connect_within_window()
            if firmware is None:
                errors["base"] = "cannot_connect"
            else:
                main, connectivity = firmware
                return self.async_create_entry(
                    title=self._name,
                    data={
                        CONF_ADDRESS: self._address,
                        CONF_FIRMWARE: main,
                        CONF_CONNECTIVITY_FIRMWARE: connectivity,
                    },
                )
        return self.async_show_form(
            step_id="pair",
            description_placeholders={"address": self._address},
            errors=errors,
        )

    async def _async_connect_within_window(self) -> tuple[str, str] | None:
        """Retry until the bar's pairing window lets us in."""
        assert self._address is not None
        deadline = time.monotonic() + PAIRING_WINDOW_SECONDS
        while time.monotonic() < deadline:
            try:
                return await async_run_session(
                    self.hass, self._address, _pair_and_identify, max_attempts=1
                )
            except CONNECTION_ERRORS as err:
                _LOGGER.debug("Pairing attempt with %s failed: %s", self._address, err)
                await asyncio.sleep(2)
        _LOGGER.warning(
            "Could not connect to Tami4 Primo %s within %s s",
            self._address,
            PAIRING_WINDOW_SECONDS,
        )
        return None
