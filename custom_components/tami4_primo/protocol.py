"""Tami4 Primo Connect BLE protocol. Pure Python, no Home Assistant imports.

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


class MixStatus(IntEnum):
    NONE = 0
    IN_PROGRESS = 1
    READY = 2
    ERROR = 3


# One GATT operation once hung for minutes after bonding, so bound each one.
OP_TIMEOUT_SECONDS = 10

# Every config value the bar returns. 14 (clock format) and 15 (machine time) read as 0.
# Not polled: the daily goal (17, 18) and the wake-up boils (9, 10). The bar did not reliably keep
# their writes, so the integration has no entities for them.
POLLED_CONFIG = tuple(
    cid
    for cid in ConfigId
    if cid
    not in (
        ConfigId.CLOCK_DEFINITION,
        ConfigId.MACHINE_TIME,
        ConfigId.FIRST_ALARM,
        ConfigId.SECOND_ALARM,
        ConfigId.DAILY_TARGET,
        ConfigId.DAILY_TARGET_INCLUDES_HOT,
        ConfigId.DISCONNECT_EVENT,
    )
)

# The bar menu counts down from these. Checked against the menu of a live bar.
FILTER_LIFETIME_DAYS = 180
UV_LAMP_LIFETIME_DAYS = 360

# Ranges of the app's "add drink" screen, except the minimum amounts. Weighed on 2026-12-16: the
# bar pours at least about 43 g of cold water and 62 g of hot water, also when asked for less.
DRINK_MIN_ML = 60
COLD_DRINK_MIN_ML = 40
DRINK_MAX_ML = 1000
DRINK_MIN_CELSIUS = 3
DRINK_MAX_CELSIUS = 99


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

    The app labels byte 0 "hot", but a boil test showed only byte 1 rising (56 → 99 °C).
    """
    if len(data) < 2:
        raise ValueError(f"temperature payload too short: {data.hex()}")
    return data[0], data[1]


def machine_time_config(hour: int, minute: int) -> int:
    """Config bytes: minute, hour, 0, 0. The bar has no way to set the weekday over BLE."""
    return minute | hour << 8


def mix_payload(quantity_ml: int, temperature_celsius: int) -> bytes:
    if not COLD_DRINK_MIN_ML <= quantity_ml <= DRINK_MAX_ML:
        raise ValueError(f"quantity {quantity_ml} ml is outside {COLD_DRINK_MIN_ML}-{DRINK_MAX_ML}")
    if not DRINK_MIN_CELSIUS <= temperature_celsius <= DRINK_MAX_CELSIUS:
        raise ValueError(
            f"temperature {temperature_celsius} °C is outside "
            f"{DRINK_MIN_CELSIUS}-{DRINK_MAX_CELSIUS}"
        )
    return quantity_ml.to_bytes(2, "little") + temperature_celsius.to_bytes(2, "little")


def parse_le(data: bytes) -> int:
    return int.from_bytes(data, "little")


def parse_error(data: bytes) -> int | None:
    """Return the "ER<n>" number the bar shows, or None when there is no error.

    Little-endian like every other value. No live error confirmed it yet.
    """
    bits = parse_le(data)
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
    cold, hot = await read_temperatures(client)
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


async def read_temperatures(client: GattClient) -> tuple[int, int]:
    return parse_temperatures(await _read(client, CHAR_TEMPERATURE))


async def start_boil(client: GattClient) -> None:
    await _write(client, CHAR_BOIL, b"\x01")


async def set_machine_time(client: GattClient, hour: int, minute: int) -> None:
    """The app sets the bar clock on every dashboard refresh."""
    await write_config(client, ConfigId.MACHINE_TIME, machine_time_config(hour, minute))


@dataclass(frozen=True)
class DrinkPreset:
    name: str
    cup_size: ConfigId
    # None: the cold water temperature at the time of the drink.
    temperature: ConfigId | None
    min_ml: int


COLD_DRINK = DrinkPreset("cold", ConfigId.COLD_CUP_SIZE, None, COLD_DRINK_MIN_ML)
LUKEWARM_DRINK = DrinkPreset(
    "lukewarm", ConfigId.MIX_CUP_SIZE, ConfigId.MIX_TARGET_TEMPERATURE, DRINK_MIN_ML
)


async def read_preset_drink(
    client: GattClient, preset: DrinkPreset, cold_celsius: int, quantity_ml: int | None
) -> tuple[int, int]:
    """Return the quantity and temperature of a preset drink. Missing values come from the bar."""
    if quantity_ml is None:
        quantity_ml = await read_config(client, preset.cup_size)
        if not preset.min_ml <= quantity_ml <= DRINK_MAX_ML:
            raise ValueError(
                f"The {preset.name} cup size is {quantity_ml} mL. "
                f"Give an amount of {preset.min_ml}-{DRINK_MAX_ML} mL"
            )
    if preset.temperature is None:
        temperature_celsius = max(cold_celsius, DRINK_MIN_CELSIUS)
    else:
        temperature_celsius = await read_config(client, preset.temperature)
    mix_payload(quantity_ml, temperature_celsius)
    return quantity_ml, temperature_celsius


async def start_mix(client: GattClient, quantity_ml: int, temperature_celsius: int) -> None:
    """Prepare a drink. When it is ready, the bar beeps and waits for its mix button."""
    await _write(client, CHAR_MIX_HEATING, mix_payload(quantity_ml, temperature_celsius))


async def read_mix_status(client: GattClient) -> int:
    data = await _read(client, CHAR_MIX_STATUS)
    return data[0] if data else MixStatus.NONE


async def send_disconnect_event(client: GattClient) -> None:
    """The app sends this before every disconnect."""
    await write_config(client, ConfigId.DISCONNECT_EVENT, 1)
