# Tami4 Primo Connect for Home Assistant

A custom integration for the Tami4 Primo Connect water bar. It connects locally over Bluetooth LE,
with no cloud.

The built-in `tami4` integration covers only the Edge and Edge+ models, through the cloud.
The Primo Connect has no cloud. Its app talks to it only over Bluetooth.

This project is not affiliated with, endorsed by, or connected to Strauss Water or Tami4. The
product names identify the device only.

## Status

Working on Home Assistant OS 2026.11 with the Raspberry Pi built-in Bluetooth adapter: pairing,
polling outside the pairing window, and the Boil button are verified against a live bar. All tests
used one bar, with firmware `V3.0.12 Feb 06 2019`.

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
  temperatures and cup sizes of the buttons. After a change, the integration reads the setting
  again 10 seconds later. If the bar did not keep the change, the integration shows the real value
  and reports an error.

The integration reads the bar every 5 minutes, and every 30 seconds while the bar boils or
prepares a drink. To change the 5 minutes (1 to 60), go to **Settings** > **Devices & services**,
open "Tami4 Primo Connect", and select the gear icon. To read the bar now, run the
`homeassistant.update_entity` action on one of its entities.

The integration sets the bar clock (hour and minute) when it starts and then once an hour.

## Actions

`tami4_primo.prepare_drink` prepares a drink with an amount (60-1000 mL) and a temperature
(3-99 °C). The bar pours a drink only when its hot water is above 85 °C, so the action boils
the water first when needed. A drink at most 5 °C warmer than the cold water does not boil (see
below). When the drink is ready, the bar beeps twice and its mix button flashes for 30 seconds.
Press the button to pour. To keep favorite drinks, make one script per drink.

The action returns when the bar starts to prepare the drink, or to boil. It does not wait for the
pour. If the water does not get above 85 °C within 10 minutes, the integration does not send the
drink, and only the log shows it. Follow a drink with the "Drink status" sensor.

While Home Assistant prepares a drink, it stays connected to the bar, for up to 10 minutes while
the water heats. In that time, the Boil button and settings changes fail with an error. Try
again after the drink is poured.

A drink more than 5 °C warmer than the cold water needs hot water above 85 °C. The bar did not
pour drinks of 10-40 °C when its hot water was at 74-76 °C. So a cool drink can also start a full
boil.

If the hot water is at or below 85 °C, a drink at most 5 °C warmer than the cold water pours
without a boil, at most 3 °C warmer than the cold water. For example, with the cold water at 13 °C,
a 15 °C drink pours at 15 °C, and an 18 °C drink pours at 16 °C. The bar poured drinks up to 5 °C
warmer than the cold water without hot water above 85 °C. At +5 °C some water came from the hot
spout, and at +3 °C none did. We did not test a drink colder than the cold water while the hot
water was below 85 °C.

`tami4_primo.prepare_cold_drink` prepares a drink at the cold water temperature. The integration
reads that temperature when it sends the drink, so the drink never boils the water.
`tami4_primo.prepare_lukewarm_drink` prepares a drink at the "Lukewarm water set temperature"
setting, and boils the water first when needed. Both actions take an optional amount: 40-1000 mL for cold
water, 60-1000 mL for lukewarm water. If you leave it out, the action uses the cup size setting for
that water type. If that cup size is below the minimum, the action fails and asks for an amount.
The bar does not pour less than about 40 mL of cold water or 60 mL of hot water, also when asked
for less (see [docs/PROTOCOL.md](docs/PROTOCOL.md#amounts)).

## Safety

Read this before you use `tami4_primo.prepare_drink` or put it on a dashboard.

- The action can prepare up to 1 L of water at up to 99 °C from a distance. The bar pours it when
  somebody presses the flashing mix button within 30 seconds. A child near the bar can press it.
- The child lock stops a drink that Home Assistant prepares: the bar asks to release the lock
  and does not pour. We tested this once, with a 50 mL drink at 60 °C. We did not test colder
  drinks.
- Do not prepare a hot drink when nobody is at the bar.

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
        entity: sensor.tami4_primo_daily_cold_water_consumed
        name: Cold water drunk today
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
  Home Assistant wrote them.
  - For a goal, make a helper in Home Assistant and compare it with "Daily cold water consumed".
  - For a wake-up boil, press the Boil button from an automation.
- The bar does not always keep a settings change. The child lock dropped a single write. The
  integration writes each value twice and then checks it. The bar kept every double write that we
  tested: 3 to the child lock and 1 to the cold cup size. If the bar did not keep a change, you
  get an error. The other temperatures and cup sizes were not tested.
- The bar accepts one Bluetooth connection at a time. Home Assistant connects for each poll
  (about 33 Bluetooth reads and writes, every 5 minutes by default), and stays connected while it
  prepares a drink. In that time, the Primo-Connect app cannot connect. The app is no longer in
  the App Store or Google Play.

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
4. Start pairing on the bar. Press these, in this order:

   | English menu | Hebrew menu |
   |---|---|
   | OK | OK |
   | Settings | הגדרות |
   | Bluetooth connection settings | הגדרות חיבור Bluetooth |
   | Bluetooth pairing | צימוד Bluetooth |
   | OK | OK |

5. When the bar shows that pairing started, press Submit.

If the bar forgets Home Assistant, for example after a reset, every poll fails. To fix it and
keep the entities, go to **Settings** > **Devices & services**, open "Tami4 Primo Connect",
select the three dots of the bar, and select **Reconfigure**. Then select one of these:

- **Check the connection**: reads the bar with the current pairing. It changes nothing.
- **Pair again**: start pairing on the bar before you press Submit. This removes the current
  pairing from the Bluetooth adapter first. If the new pairing fails, Home Assistant cannot read
  the bar until you pair it again. We did not test this with a bar that forgot Home Assistant.

When you delete the integration, it removes the pairing from the Bluetooth adapter. We know no
way to remove Home Assistant from the list of up to 6 paired devices on the bar.

The bar must be in range of a Bluetooth adapter of Home Assistant. An ESPHome Bluetooth proxy
can work, but we did not test it. Pairing through a proxy was not tested either.

During pairing (about 2 minutes), the integration registers a temporary BlueZ pairing agent as
the default agent of the host. The agent accepts only the bar and rejects pairing requests from
other devices. When pairing ends, the integration removes the agent.

## Protocol

See [docs/PROTOCOL.md](docs/PROTOCOL.md).

## Disclaimer

Use this integration at your own risk. The author is not responsible for any damage, injury, or
loss that comes from its use. The software comes "as is", without warranty of any kind. See
[LICENSE](LICENSE).
