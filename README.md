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

## Example dashboard

![A dashboard view with the bar status and four drink buttons](docs/images/dashboard.png)

The view below shows the bar status and has a button for each favorite drink. To add it:

1. Find the device ID of the bar. Go to **Settings** > **Devices & services** > **Devices** and
   open the bar. The device ID is the last part of the page URL.
2. Open a dashboard, select the pencil icon, and add a view.
3. Select the three dots of the view, then **Edit in YAML**.
4. Paste the YAML, and replace `YOUR_DEVICE_ID` with the device ID.

The entity IDs are the default ones. If you renamed the bar, change them too. A drink button
only prepares the drink: press the mix button on the bar to pour it.

```yaml
title: Tami4
path: tami4
icon: mdi:cup-water
type: sections
max_columns: 2
sections:
  - type: grid
    cards:
      - type: heading
        heading: Status
        icon: mdi:information-outline
      - type: tile
        entity: sensor.tami4_primo_drink_status
        name: Drink
        icon: mdi:cup
      - type: tile
        entity: sensor.tami4_primo_hot_water_temperature
        name: Hot water
        icon: mdi:thermometer-high
        color: red
        grid_options:
          columns: 6
      - type: tile
        entity: sensor.tami4_primo_cold_water_temperature
        name: Cold water
        icon: mdi:thermometer-low
        color: blue
        grid_options:
          columns: 6
      - type: tile
        entity: sensor.tami4_primo_daily_water_consumed
        name: Cold water drank today
        icon: mdi:cup-water
        color: light-blue
        grid_options:
          columns: 6
      - type: tile
        entity: binary_sensor.tami4_primo_problem
        name: Problem
        grid_options:
          columns: 6
      # Shows if the bar is boiling. A tap starts a boil.
      - type: tile
        entity: binary_sensor.tami4_primo_boiling
        name: Boil
        icon: mdi:kettle-steam
        color: deep-orange
        tap_action:
          action: perform-action
          perform_action: button.press
          target:
            entity_id: button.tami4_primo_boil
        hold_action:
          action: more-info
  - type: grid
    cards:
      - type: heading
        heading: Prepare a drink
        icon: mdi:cup-water
      - type: shortcut
        label: Large bottle
        description: 1 L · 15°C
        icon: mdi:bottle-soda-classic-outline
        color: blue
        grid_options:
          columns: 6
        tap_action:
          action: perform-action
          perform_action: tami4_primo.prepare_drink
          data:
            device_id: YOUR_DEVICE_ID
            amount: 1000
            temperature: 15
      - type: shortcut
        label: Small bottle
        description: 500 mL · 15°C
        icon: mdi:bottle-tonic-outline
        color: light-blue
        grid_options:
          columns: 6
        tap_action:
          action: perform-action
          perform_action: tami4_primo.prepare_drink
          data:
            device_id: YOUR_DEVICE_ID
            amount: 500
            temperature: 15
      - type: shortcut
        label: Glass of water
        description: 250 mL · 20°C
        icon: mdi:cup-water
        color: cyan
        grid_options:
          columns: 6
        tap_action:
          action: perform-action
          perform_action: tami4_primo.prepare_drink
          data:
            device_id: YOUR_DEVICE_ID
            amount: 250
            temperature: 20
      - type: shortcut
        label: Cup of tea
        description: 250 mL · 90°C
        icon: mdi:tea
        color: deep-orange
        grid_options:
          columns: 6
        tap_action:
          action: perform-action
          perform_action: tami4_primo.prepare_drink
          data:
            device_id: YOUR_DEVICE_ID
            amount: 250
            temperature: 90
```

The shortcut card needs Home Assistant 2026.5 or later.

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

1. Install the integration in one of these ways:
   - In Home Assistant 2026.11 or later, go to **Settings** > **Marketplace**, select
     **Add from link**, and enter `https://github.com/OrBin/ha-tami4-primo`. The Marketplace
     needs a connected GitHub account for a link.
   - In [HACS](https://hacs.xyz), select the three dots > **Custom repositories**. Enter
     `https://github.com/OrBin/ha-tami4-primo`, select the type **Integration**, and select
     **Add**. Then find "Tami4 Primo Connect" in HACS and select **Download**. Or open the
     repository in HACS with this link:
     [![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=OrBin&repository=ha-tami4-primo&category=integration)
   - Copy `custom_components/tami4_primo` to `/config/custom_components/`.
2. Restart Home Assistant.
3. Home Assistant discovers the bar. If it does not, add the integration "Tami4 Primo Connect".
4. Start pairing on the bar: OK > Settings > Bluetooth connection settings > Bluetooth pairing > OK.
5. When the bar shows that pairing started, press Submit.

The bar must be in range of a Bluetooth adapter or an ESPHome Bluetooth proxy.

## Protocol

See [docs/PROTOCOL.md](docs/PROTOCOL.md). To read a bar from a computer, use `tools/probe.py`.
