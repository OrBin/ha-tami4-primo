import sys
from pathlib import Path

import pytest

sys.path.insert(
    0, str(Path(__file__).resolve().parent.parent / "custom_components" / "tami4_primo")
)
import protocol

# Values read from a live bar on 2026-11-30.
LIVE = {
    protocol.CHAR_FIRMWARE: bytes.fromhex("56332e302e3132204665622030362032303139"),
    protocol.CHAR_CONNECTIVITY_FIRMWARE: bytes([0, 10, 2, 1]),
    protocol.CHAR_TEMPERATURE: bytes.fromhex("0b33"),
    protocol.CHAR_WATER_CONSUMED: bytes.fromhex("0000"),
    protocol.CHAR_BOIL: bytes.fromhex("00"),
    protocol.CHAR_MIX_STATUS: bytes.fromhex("00"),
    protocol.CHAR_ERROR: bytes.fromhex("00000000"),
}
LIVE_CONFIG = {
    protocol.ConfigId.CHILD_LOCK: "00000000",
    protocol.ConfigId.ENERGY_SAVING: "1e000000",
    protocol.ConfigId.UV_TIME: "75020000",
    protocol.ConfigId.FILTER_TIME: "af000000",
    protocol.ConfigId.GLOBAL_WATER_USAGE: "3c140000",
    protocol.ConfigId.COLD_CUP_SIZE: "0e010000",
}


class FakeBar:
    def __init__(self) -> None:
        self.selected: int | None = None
        self.writes: list[tuple[str, bytes]] = []

    async def read_gatt_char(self, char: str) -> bytearray:
        if char == protocol.CHAR_CONFIG_VALUE:
            return bytearray.fromhex(LIVE_CONFIG[protocol.ConfigId(self.selected)])
        return bytearray(LIVE[char])

    async def write_gatt_char(self, char: str, data: bytes, response: bool = False) -> None:
        self.writes.append((char, bytes(data)))
        if char == protocol.CHAR_CONFIG_ID:
            self.selected = data[0]


def test_temperatures_cold_first():
    assert protocol.parse_temperatures(bytes([11, 51])) == (11, 51)


def test_temperatures_too_short():
    with pytest.raises(ValueError):
        protocol.parse_temperatures(b"\x0b")


@pytest.mark.parametrize(
    ("raw", "code"),
    [("00000000", None), ("00000001", 1), ("00000004", 3), ("00000100", 9), ("00000006", 2)],
)
def test_error_code(raw, code):
    assert protocol.parse_error(bytes.fromhex(raw)) == code


def test_firmware_not_reversed():
    assert protocol.parse_firmware(LIVE[protocol.CHAR_FIRMWARE]) == "V3.0.12 Feb 06 2019"


async def test_read_state_live_values():
    state = await protocol.read_state(FakeBar())
    assert (state.cold_temperature, state.hot_temperature) == (11, 51)
    assert state.error_code is None
    assert not state.boiling
    assert state.config[protocol.ConfigId.FILTER_TIME] == 175
    assert state.config[protocol.ConfigId.UV_TIME] == 629
    assert state.config[protocol.ConfigId.GLOBAL_WATER_USAGE] == 5180


async def test_read_config_little_endian():
    assert await protocol.read_config(FakeBar(), protocol.ConfigId.COLD_CUP_SIZE) == 270


async def test_read_firmware():
    assert await protocol.read_firmware(FakeBar()) == ("V3.0.12 Feb 06 2019", "0.10.2.1")


async def test_boil_and_disconnect_writes():
    bar = FakeBar()
    await protocol.start_boil(bar)
    await protocol.send_disconnect_event(bar)
    assert bar.writes == [
        (protocol.CHAR_BOIL, b"\x01"),
        (protocol.CHAR_CONFIG_ID, bytes([19])),
        (protocol.CHAR_CONFIG_VALUE, bytes([1, 0, 0, 0])),
    ]
