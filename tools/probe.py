"""Read everything from a Tami4 Primo Connect, from a computer.

Start pairing on the bar first. Writes only config ids (selectors) and the disconnect event.

    pip install bleak
    python tools/probe.py
"""

import asyncio
import sys
import time
from pathlib import Path

from bleak import BleakClient, BleakScanner

sys.path.insert(
    0, str(Path(__file__).resolve().parent.parent / "custom_components" / "tami4_primo")
)
import protocol

TIMEOUT = 300


async def dump(client: BleakClient) -> None:
    main, connectivity = await protocol.read_firmware(client)
    print(f"FW {main}, connectivity FW {connectivity}")
    print(await protocol.read_state(client))
    for cid in protocol.ConfigId:
        if cid is protocol.ConfigId.DISCONNECT_EVENT:
            continue
        print(f"config {cid.value:2} {cid.name}: {await protocol.read_config(client, cid)}")
    await protocol.send_disconnect_event(client)


async def main() -> None:
    deadline = time.monotonic() + TIMEOUT
    while time.monotonic() < deadline:
        device = await BleakScanner.find_device_by_filter(
            lambda d, a: protocol.SERVICE_UUID in a.service_uuids, timeout=10
        )
        if device is None:
            print("not found")
            continue
        try:
            async with BleakClient(device, timeout=15) as client:
                print("connected")
                await dump(client)
                return
        except (TimeoutError, OSError) as err:
            print(f"connect failed: {type(err).__name__} {err}")
    print("gave up")


asyncio.run(main())
