# Tami4 Primo Connect BLE protocol

This document comes from the official Primo-Connect Android app
(`com.strausswater.primoconnect`), decompiled with jadx. A live bar (FW `V3.0.12 Feb 06 2019`,
connectivity FW `0.10.2.1`) confirmed it on 2026-11-30. Where the bar and the app disagree, this
document follows the bar.

## Connection and pairing

- The bar advertises as `Primo` with service UUID `f1420001-cc9c-9cac-e040-f27d574111bb`.
- A new device must bond during the pairing window:
  OK > Settings > Bluetooth connection settings > Bluetooth pairing > OK.
  The window lasts about two minutes. The bar beeps twice when bonding succeeds.
- Bonding is LE Secure Connections, Just Works. The bar asks for a confirmation, so BlueZ needs
  a pairing agent. Home Assistant OS has none, and without one bluetoothd fails with
  "No agent available for request type 2". The integration registers a temporary agent that
  confirms only the bar, and only during the pairing window.
- The bar does not start pairing by itself. Call Pair() explicitly right after connecting.
- After bonding, the bar accepts the device outside the pairing window. The link is encrypted
  with the stored key.
- The bar keeps up to 6 bonded devices. Only one device can be connected at a time.
- Before it disconnects, the app writes the disconnect event (config 19 = 1).

## Characteristics

All UUIDs are `f142XXXX-cc9c-9cac-e040-f27d574111bb`.

| XXXX | Access | Content |
|------|--------|---------|
| 0002 | read | Main FW version, ASCII, not reversed (the app reverses it) |
| 0003 | read | Connectivity FW, 4 bytes, `a.b.c.d` |
| 0004 | write | Config parameter id, 1 byte. Selects what 0005 reads or writes |
| 0005 | read, write | Config value, 4 bytes, little-endian |
| 0006 | read | Temperatures, byte 0 and byte 1 in °C (see below) |
| 0007 | read | Water consumed, 2 bytes, little-endian (unit not verified) |
| 0008 | read, write | Boil ("extra hot"). Write `01` to start. Reads `01` while boiling |
| 0009 | read | Mix status: 0 none, 1 in progress, 2 ready, 3 error |
| 000a | read | Error bitset, 4 bytes, big-endian. Lowest set bit n (from 0) = `ER<n+1>` |
| 000b | write | Mix drink: quantity int16 LE, then temperature int16 LE |

### Temperatures

The app names byte 0 "hot" and byte 1 "cold". The bar does the opposite: byte 0 is cold and
byte 1 is hot. A boil test on 2026-11-30 showed byte 1 rising from 56 to 99 °C while byte 0
stayed at 10 °C.

### Byte order

The app writes config values little-endian, and it parses them big-endian with `ByteBuffer`.
The live bar returns little-endian (`0e010000` = 270 ml cold cup size). Little-endian is correct.

## Config parameter ids

| Id | Name | Live value | Notes |
|----|------|-----------|-------|
| 1 | Cold target temperature | 10 | °C |
| 2 | Hot target temperature | 0 | |
| 3 | Mix target temperature | 36 | °C |
| 4 | Cold cup size | 270 | ml |
| 5 | Hot cup size | 60 | ml |
| 6 | Mix cup size | 140 | ml |
| 7 | Child lock | 0 | 1 = on |
| 8 | Energy saving | 30 | unit not known |
| 9 | First alarm | 0 | bytes: minute, hour, on, 0 |
| 10 | Second alarm | 0 | same as 9 |
| 11 | UV time | 629 | unit not known, read-only |
| 12 | Filter time | 175 | unit not known, read-only |
| 13 | Global water usage | 5180 | unit not known, read-only |
| 14 | Clock definition | 0 | |
| 15 | Machine time | 0 | bytes: minute, hour, 0, 0 |
| 16 | Boiling temperature | 100 | °C |
| 17 | Daily target | 100 | unit not known |
| 18 | Daily target includes hot | 0 | |
| 19 | Disconnect event | write only | the app writes 1 before it disconnects |
