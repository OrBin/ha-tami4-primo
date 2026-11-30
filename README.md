# Tami4 Primo Connect for Home Assistant

A custom integration for the Tami4 Primo Connect water bar. It connects locally over Bluetooth LE,
with no cloud.

The built-in `tami4` integration covers only the Edge and Edge+ models, through the cloud.
The Primo Connect has no cloud. Its app talks to it only over Bluetooth.

## Status

Working on Home Assistant OS 2026.11 with the Raspberry Pi built-in Bluetooth adapter: pairing,
polling outside the pairing window, and the Boil button are verified against a live bar.

## Entities

- Cold and hot water temperature
- Boiling (binary sensor) and a Boil button
- Problem (binary sensor) and error code (`ER<n>`)
- Water consumed, total water usage, filter time, UV time, energy saving (raw values, units not verified)
- Child lock

## Install

1. Copy `custom_components/tami4_primo` to `/config/custom_components/`.
2. Restart Home Assistant.
3. Home Assistant discovers the bar. If it does not, add the integration "Tami4 Primo Connect".
4. Start pairing on the bar: OK > Settings > Bluetooth connection settings > Bluetooth pairing > OK.
5. When the bar shows that pairing started, press Submit.

The bar must be in range of a Bluetooth adapter or an ESPHome Bluetooth proxy.

## Protocol

See [docs/PROTOCOL.md](docs/PROTOCOL.md). To read a bar from a computer, use `tools/probe.py`.
