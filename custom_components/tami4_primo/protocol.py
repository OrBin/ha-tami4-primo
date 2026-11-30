"""Tami4 Primo Connect BLE protocol. Pure Python, no Home Assistant imports.

Decoded from the official Primo-Connect Android app and checked against a live bar.
See docs/PROTOCOL.md.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Protocol


def char_uuid(short: int) -> str:
    return f"f142{short:04x}-cc9c-9cac-e040-f27d574111bb"


SERVICE_UUID = char_uuid(0x01)
CHAR_FIRMWARE = char_uuid(0x02)
CHAR_CONNECTIVITY_FIRMWARE = char_uuid(0x03)
CHAR_CONFIG_ID = char_uuid(0x04)
CHAR_CONFIG_VALUE = char_uuid(0x05)
CHAR_TEMPERATURE = char_uuid(0x06)
CHAR_WATER_CONSUMED = char_uuid(0x07)
CHAR_BOIL = char_uuid(0x08)
CHAR_MIX_STATUS = char_uuid(0x09)
CHAR_ERROR = char_uuid(0x0A)
CHAR_MIX_HEATING = char_uuid(0x0B)


class ConfigId(IntEnum):
    COLD_TARGET_TEMPERATURE = 1
    HOT_TARGET_TEMPERATURE = 2
    MIX_TARGET_TEMPERATURE = 3
    COLD_CUP_SIZE = 4
    HOT_CUP_SIZE = 5
    MIX_CUP_SIZE = 6
    CHILD_LOCK = 7
    ENERGY_SAVING = 8
    FIRST_ALARM = 9
    SECOND_ALARM = 10
    UV_TIME = 11
    FILTER_TIME = 12
    GLOBAL_WATER_USAGE = 13
    CLOCK_DEFINITION = 14
    MACHINE_TIME = 15
    BOILING_TEMPERATURE = 16
    DAILY_TARGET = 17
    DAILY_TARGET_INCLUDES_HOT = 18
    DISCONNECT_EVENT = 19


# One GATT operation once hung for minutes after bonding, so bound each one.
OP_TIMEOUT_SECONDS = 10

POLLED_CONFIG = (
    ConfigId.CHILD_LOCK,
    ConfigId.ENERGY_SAVING,
    ConfigId.UV_TIME,
    ConfigId.FILTER_TIME,
    ConfigId.GLOBAL_WATER_USAGE,
)


class GattClient(Protocol):
    async def read_gatt_char(self, char_specifier: str) -> bytearray: ...

    async def write_gatt_char(
        self, char_specifier: str, data: bytes, response: bool = ...
    ) -> None: ...


@dataclass
class PrimoState:
    cold_temperature: int
    hot_temperature: int
    water_consumed: int
    boiling: bool
    mix_status: int
    error_code: int | None
    error_raw: str
    config: dict[ConfigId, int] = field(default_factory=dict)


def parse_temperatures(data: bytes) -> tuple[int, int]:
    """Return (cold, hot) in °C.

    The app labels byte 0 "hot", but a live bar read 11 °C there with a 10 °C cold target.
    """
    if len(data) < 2:
        raise ValueError(f"temperature payload too short: {data.hex()}")
    return data[0], data[1]


def parse_le(data: bytes) -> int:
    """Config values and counters are little-endian, although the app parses them big-endian."""
    return int.from_bytes(data, "little")


def parse_error(data: bytes) -> int | None:
    """Return the "ER<n>" number the bar shows, or None when there is no error."""
    bits = int.from_bytes(data, "big")
    if not bits:
        return None
    return (bits & -bits).bit_length()


def parse_firmware(data: bytes) -> str:
    return data.decode("ascii", "replace").strip("\x00 ")


def parse_connectivity_firmware(data: bytes) -> str:
    return ".".join(str(b) for b in data[:4])


async def _read(client: GattClient, char: str) -> bytes:
    async with asyncio.timeout(OP_TIMEOUT_SECONDS):
        return bytes(await client.read_gatt_char(char))


async def _write(client: GattClient, char: str, data: bytes) -> None:
    async with asyncio.timeout(OP_TIMEOUT_SECONDS):
        await client.write_gatt_char(char, data, response=True)


async def read_config(client: GattClient, config_id: ConfigId) -> int:
    await _write(client, CHAR_CONFIG_ID, bytes([config_id]))
    return parse_le(await _read(client, CHAR_CONFIG_VALUE))


async def write_config(client: GattClient, config_id: ConfigId, value: int) -> None:
    await _write(client, CHAR_CONFIG_ID, bytes([config_id]))
    await _write(client, CHAR_CONFIG_VALUE, value.to_bytes(4, "little"))


async def read_firmware(client: GattClient) -> tuple[str, str]:
    main = parse_firmware(await _read(client, CHAR_FIRMWARE))
    connectivity = parse_connectivity_firmware(await _read(client, CHAR_CONNECTIVITY_FIRMWARE))
    return main, connectivity


async def read_state(client: GattClient) -> PrimoState:
    cold, hot = parse_temperatures(await _read(client, CHAR_TEMPERATURE))
    consumed = parse_le(await _read(client, CHAR_WATER_CONSUMED))
    boil = await _read(client, CHAR_BOIL)
    mix = await _read(client, CHAR_MIX_STATUS)
    error = await _read(client, CHAR_ERROR)
    config = {cid: await read_config(client, cid) for cid in POLLED_CONFIG}
    return PrimoState(
        cold_temperature=cold,
        hot_temperature=hot,
        water_consumed=consumed,
        boiling=bool(boil and boil[0] == 1),
        mix_status=mix[0] if mix else 0,
        error_code=parse_error(error),
        error_raw=error.hex(),
        config=config,
    )


async def start_boil(client: GattClient) -> None:
    await _write(client, CHAR_BOIL, b"\x01")


async def send_disconnect_event(client: GattClient) -> None:
    """The app sends this before every disconnect."""
    await write_config(client, ConfigId.DISCONNECT_EVENT, 1)
