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
- Daily cold water consumed (mL). The bar counts only cold water, also the cold part of a drink.
  It can update a few minutes after a pour
- Filter and UV lamp life left, in days (negative when overdue). Reset the counters on the bar
- Drink status: idle, preparing, ready, error
- Total water usage (L, all the water the bar produced)
- Settings: heating timeout (minutes without use before the bar stops heating), child lock, set
  temperatures and cup sizes of the buttons

The integration sets the bar clock (hour and minute) on every poll, as the app does.

## Actions

`tami4_primo.prepare_drink` prepares a drink with an amount (50-1000 mL) and a temperature
(3-99 °C). The bar pours a drink only when its hot water is above 85 °C, so the action boils
the water first when needed. When the drink is ready, the bar beeps twice and its mix button
flashes for 30 seconds.
Press the button to pour. To keep favorite drinks, make one script per drink.

## Known limitations

- No daily drinking goal and no wake-up boil. The bar did not reliably keep these settings when
  Home Assistant wrote them. Version 0.2.4 removed the goal, and version 0.2.5 removed the wake-up
  boils.
  - For a goal, make a helper in Home Assistant and compare it with "Daily cold water consumed".
  - For a wake-up boil, press the Boil button from an automation.
- After a settings change, Home Assistant shows the new value even when the bar did not keep it.
  The next poll shows the real value. Of the remaining settings, only the heating timeout was
  tested. The bar kept every write to it.

Details are in [docs/PROTOCOL.md](docs/PROTOCOL.md#writes-that-the-bar-does-not-keep).

## Install

1. Copy `custom_components/tami4_primo` to `/config/custom_components/`.
2. Restart Home Assistant.
3. Home Assistant discovers the bar. If it does not, add the integration "Tami4 Primo Connect".
4. Start pairing on the bar: OK > Settings > Bluetooth connection settings > Bluetooth pairing > OK.
5. When the bar shows that pairing started, press Submit.

The bar must be in range of a Bluetooth adapter or an ESPHome Bluetooth proxy.

## Protocol

See [docs/PROTOCOL.md](docs/PROTOCOL.md). To read a bar from a computer, use `tools/probe.py`.
