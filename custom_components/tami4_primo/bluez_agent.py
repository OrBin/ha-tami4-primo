"""BlueZ helpers for pairing: a temporary agent that confirms one device, and bond removal.

The bar asks for a pairing confirmation (as the iPhone "Pair" dialog does). Home Assistant
registers no BlueZ agent, so bluetoothd rejects the pairing with
"No agent available for request type 2". This agent answers for the bar during the
pairing window and rejects every other device.
"""

# No `from __future__ import annotations`: dbus_fast reads the D-Bus signature strings
# from the annotations.

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from dbus_fast import BusType, DBusError
from dbus_fast.aio import MessageBus
from dbus_fast.service import ServiceInterface, dbus_method

_LOGGER = logging.getLogger(__name__)

AGENT_PATH = "/org/homeassistant/tami4_primo/agent"
BLUEZ = "org.bluez"
REJECTED = "org.bluez.Error.Rejected"
SERVICE_UNKNOWN = "org.freedesktop.DBus.Error.ServiceUnknown"


class _ConfirmOneDeviceAgent(ServiceInterface):
    def __init__(self, address: str) -> None:
        super().__init__("org.bluez.Agent1")
        self._device_suffix = "/dev_" + address.upper().replace(":", "_")

    def _check(self, device: str) -> None:
        if not device.endswith(self._device_suffix):
            _LOGGER.warning("Rejected Bluetooth pairing request from %s", device)
            raise DBusError(REJECTED, "Only the Tami4 Primo bar may pair now")
        _LOGGER.debug("Confirmed Bluetooth pairing request from %s", device)

    @dbus_method()
    def Release(self):
        pass

    @dbus_method()
    def Cancel(self):
        pass

    @dbus_method()
    def RequestConfirmation(self, device: "o", passkey: "u"):  # noqa: F821
        self._check(device)

    @dbus_method()
    def RequestAuthorization(self, device: "o"):  # noqa: F821
        self._check(device)

    @dbus_method()
    def AuthorizeService(self, device: "o", uuid: "s"):  # noqa: F821
        self._check(device)

    @dbus_method()
    def DisplayPasskey(self, device: "o", passkey: "u", entered: "q"):  # noqa: F821
        self._check(device)

    @dbus_method()
    def DisplayPinCode(self, device: "o", pincode: "s"):  # noqa: F821
        self._check(device)

    @dbus_method()
    def RequestPinCode(self, device: "o") -> "s":  # noqa: F821
        raise DBusError(REJECTED, "No PIN code available")

    @dbus_method()
    def RequestPasskey(self, device: "o") -> "u":  # noqa: F821
        raise DBusError(REJECTED, "No passkey available")


@asynccontextmanager
async def confirm_pairing_with(address: str) -> AsyncIterator[None]:
    """Register the agent as the default BlueZ agent for the duration of the block.

    Does nothing when BlueZ is not reachable (for example with only ESPHome proxies).
    """
    try:
        bus = await MessageBus(bus_type=BusType.SYSTEM, negotiate_unix_fd=False).connect()
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("No system D-Bus, pairing without an agent: %s", err)
        yield
        return

    manager = None
    try:
        bus.export(AGENT_PATH, _ConfirmOneDeviceAgent(address))
        introspection = await bus.introspect(BLUEZ, "/org/bluez")
        manager = bus.get_proxy_object(BLUEZ, "/org/bluez", introspection).get_interface(
            "org.bluez.AgentManager1"
        )
        await manager.call_register_agent(AGENT_PATH, "DisplayYesNo")
        await manager.call_request_default_agent(AGENT_PATH)
        _LOGGER.debug("Registered BlueZ pairing agent for %s", address)
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Could not register a BlueZ pairing agent: %s", err)
        manager = None

    try:
        yield
    finally:
        if manager is not None:
            try:
                await manager.call_unregister_agent(AGENT_PATH)
                _LOGGER.debug("Unregistered BlueZ pairing agent")
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("Unregistering the BlueZ agent failed: %s", err)
        bus.disconnect()


async def remove_bond(address: str) -> None:
    """Remove the BlueZ device and its stored key, so the next pairing bonds again.

    When the bar forgets Home Assistant (for example after a reset), BlueZ keeps the old key, and
    Bleak skips Pair() for a device that BlueZ calls paired. Does nothing without BlueZ.
    """
    try:
        bus = await MessageBus(bus_type=BusType.SYSTEM, negotiate_unix_fd=False).connect()
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("No system D-Bus, no bond to remove: %s", err)
        return

    device_node = "dev_" + address.upper().replace(":", "_")
    try:
        root = await bus.introspect(BLUEZ, "/org/bluez")
        for adapter in root.nodes:
            path = f"/org/bluez/{adapter.name}"
            node = await bus.introspect(BLUEZ, path)
            if not any(child.name == device_node for child in node.nodes):
                continue
            manager = bus.get_proxy_object(BLUEZ, path, node).get_interface("org.bluez.Adapter1")
            await manager.call_remove_device(f"{path}/{device_node}")
            _LOGGER.debug("Removed the BlueZ bond with %s on %s", address, adapter.name)
    except DBusError as err:
        if err.type == SERVICE_UNKNOWN:
            _LOGGER.debug("No BlueZ, no bond to remove: %s", err)
        else:
            _LOGGER.warning("Could not remove the old Bluetooth bond with %s: %s", address, err)
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Could not remove the old Bluetooth bond with %s: %s", address, err)
    finally:
        bus.disconnect()
