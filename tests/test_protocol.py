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
C = protocol.ConfigId
LIVE_CONFIG = {
    C.COLD_TARGET_TEMPERATURE: 10,
    C.HOT_TARGET_TEMPERATURE: 0,
    C.MIX_TARGET_TEMPERATURE: 36,
    C.COLD_CUP_SIZE: 270,
    C.HOT_CUP_SIZE: 60,
    C.MIX_CUP_SIZE: 140,
    C.CHILD_LOCK: 0,
    C.ENERGY_SAVING: 30,
    C.FIRST_ALARM: 0,
    C.SECOND_ALARM: 0,
    C.UV_TIME: 629,
    C.FILTER_TIME: 175,
    C.GLOBAL_WATER_USAGE: 5180,
    C.BOILING_TEMPERATURE: 100,
    C.DAILY_TARGET: 100,
    C.DAILY_TARGET_INCLUDES_HOT: 0,
}


class FakeBar:
    def __init__(self) -> None:
        self.selected: int | None = None
        self.writes: list[tuple[str, bytes]] = []
        self.config = {cid: value.to_bytes(4, "little") for cid, value in LIVE_CONFIG.items()}

    async def read_gatt_char(self, char: str) -> bytearray:
        if char == protocol.CHAR_CONFIG_VALUE:
            return bytearray(self.config[protocol.ConfigId(self.selected)])
        return bytearray(LIVE[char])

    async def write_gatt_char(self, char: str, data: bytes, response: bool = False) -> None:
        self.writes.append((char, bytes(data)))
        if char == protocol.CHAR_CONFIG_ID:
            self.selected = data[0]
        elif char == protocol.CHAR_CONFIG_VALUE:
            self.config[protocol.ConfigId(self.selected)] = bytes(data)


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


async def test_read_state_reads_every_setting():
    state = await protocol.read_state(FakeBar())
    assert state.config == LIVE_CONFIG
    assert state.mix_status == protocol.MixStatus.NONE


def test_alarm_bytes_match_the_app():
    # The app writes minute, hour, on, 0.
    alarm = protocol.Alarm(hour=7, minute=30, enabled=True)
    assert alarm.to_config().to_bytes(4, "little") == bytes([30, 7, 1, 0])
    assert protocol.Alarm.from_config(alarm.to_config()) == alarm
    assert protocol.Alarm.from_config(0) == protocol.Alarm(hour=0, minute=0, enabled=False)


async def test_machine_time_write():
    bar = FakeBar()
    await protocol.set_machine_time(bar, 23, 35)
    assert bar.writes == [
        (protocol.CHAR_CONFIG_ID, bytes([15])),
        (protocol.CHAR_CONFIG_VALUE, bytes([35, 23, 0, 0])),
    ]


async def test_mix_write():
    bar = FakeBar()
    await protocol.start_mix(bar, 250, 60)
    assert bar.writes == [(protocol.CHAR_MIX_HEATING, bytes([0xFA, 0, 60, 0]))]


@pytest.mark.parametrize(("ml", "celsius"), [(40, 60), (1010, 60), (250, 2), (250, 100)])
def test_mix_rejects_out_of_range(ml, celsius):
    with pytest.raises(ValueError):
        protocol.mix_payload(ml, celsius)


async def test_write_config_round_trip():
    bar = FakeBar()
    await protocol.write_config(bar, C.CHILD_LOCK, 1)
    assert await protocol.read_config(bar, C.CHILD_LOCK) == 1
