# Tami4 Primo Connect BLE protocol

This document describes the Bluetooth LE protocol of the Tami4 Primo Connect water bar. One live
bar (FW `V3.0.12 Feb 06 2019`, connectivity FW `0.10.2.1`) confirmed it from 2026-11-30. Where
the bar and the Primo-Connect app disagree, this document follows the bar.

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
- If the bar loses the bond (for example after a reset), BlueZ still has the old key and reports
  the device as paired. Bleak then skips Pair(). To pair again, remove the device from BlueZ
  first. The integration does this before each pairing. We did not test this with a live bar.
- The bar keeps up to 6 bonded devices. Only one device can be connected at a time.
- Before it disconnects, the app writes the disconnect event (config 19 = 1).

## Characteristics

All UUIDs are `f142XXXX-cc9c-9cac-e040-f27d574111bb`.

| XXXX | Access | Content |
|------|--------|---------|
| 0002 | read | Main FW version, ASCII |
| 0003 | read | Connectivity FW, 4 bytes, `a.b.c.d` |
| 0004 | write | Config parameter id, 1 byte. Selects what 0005 reads or writes |
| 0005 | read, write | Config value, 4 bytes, little-endian |
| 0006 | read | Temperatures, byte 0 and byte 1 in °C (see below) |
| 0007 | read | Cold water consumed today, mL, 2 bytes, little-endian. Feeds the app's daily goal. It counts only cold water: for three drinks, it rose by the cold part of the drink (from the drink, hot and cold temperatures) within 12 mL. Two pours from the hot button did not change it, also with 18 = 1. It rises during a pour (a 1 L drink read 166, 333, then 1100). It can also update minutes late: one cold pour showed 4 to 10 minutes later. The amount is approximate: a 250 mL drink and a 270 mL cold pour added 434 mL |
| 0008 | read, write | Boil ("extra hot"). Write `01` to start. Reads `01` while boiling |
| 0009 | read | Mix status: 0 none, 1 in progress, 2 ready, 3 error. The app reads it every second during a drink |
| 000a | read | Error bitset, 4 bytes, little-endian (not confirmed, see [Byte order](#byte-order)). Lowest set bit n (from 0) = `ER<n+1>` |
| 000b | write | Mix drink: quantity in mL int16 LE, then temperature in °C int16 LE. App range 50-1000 mL, 3-99 °C. The bar accepts less, but pours a minimum amount (see [Amounts](#amounts)). The mix button pours it only when the hot water is above 85 °C, except a drink at the cold water temperature (see below) |

### Temperatures

The app names byte 0 "hot" and byte 1 "cold". The bar does the opposite: byte 0 is cold and
byte 1 is hot. A boil test on 2026-11-30 showed byte 1 rising from 56 to 99 °C while byte 0
stayed at 10 °C.

### Amounts

The bar pours a minimum amount, also when a drink asks for less. On 2026-12-16 we weighed each
pour on a kitchen scale (checked with coins). Each row is one pour:

| Asked (mL) | Hot water, 99 °C (g) | Cold water, 13 °C (g) |
|---|---|---|
| 10 | about 70 | 44 |
| 20 | about 62 | |
| 30 | 62 | 44 |
| 40 | | 43 |
| 50 | 63 | 43 |
| 60 | 78 | 53 |
| 80 | 90 | |
| 100 | 114 | 88 |

The minimum is about 62 g of hot water and about 43 g of cold water. Above it, hot drinks
came out 10-18 g more than asked, and cold drinks 7-12 g less. We did not weigh mixed drinks
or amounts above 100 mL. The integration accepts 40 mL and more for cold drinks, and 60 mL and
more for other drinks.

### Drinks need hot water

A drink reports READY (0009 = 2) after about 4 s, and the mix button flashes for 30 s, even when
the hot water is cold. The button pours only when the hot water is above 85 °C, as for hot water
in the manual. On 2026-12-01, five drinks at 74-76 °C did not pour (10-40 °C, 250-1000 mL). After
a boil to 88 °C, a 250 mL drink at 40 °C poured.

A drink at or a little above the cold water temperature pours without a boil. On 2026-12-09, a 100
mL drink at 13 °C, with the cold water at 13 °C and the hot water at 52 °C, poured about 100 mL. On
2026-12-13, with the cold water at 13 °C and without a boil, 100 mL drinks at 14, 16 and 18 °C
poured. At 18 °C, some water came from the hot spout. At 16 °C, none did. The integration does not
boil for a drink up to 5 °C above the cold water. It sends such a drink at most 3 °C above the cold
water, so that no water comes from the hot spout. A drink colder than the cold water is not tested
with the hot water below 85 °C. A 3 °C drink poured, but the bar started a boil on its own just
before, and the hot water was at 96 °C after the drink.

### Byte order

All values on the wire are little-endian (`0e010000` = 270 mL cold cup size). The error bitset
(000a) is probably little-endian too, but the bar never reported an error, so no live value
confirmed it. The integration shows the raw bytes in the `raw` attribute of the error sensor.

## Config parameter ids

Ranges are those of the app's controls. The app does not show 11, 12, 13 and 16.

| Id | Name | Example value | Notes |
|----|------|-----------|-------|
| 1 | Cold target temperature | 10 | °C, 3-20 |
| 2 | Hot target temperature | 0 | Relative level 0-10. 0 is the hottest: with 0, the bar menu showed a full thermometer |
| 3 | Mix target temperature | 36 | °C, 20-50 ("lukewarm" button) |
| 4 | Cold cup size | 270 | mL, 0-300 in steps of 10. 0 turns off the measured pour |
| 5 | Hot cup size | 60 | same as 4 |
| 6 | Mix cup size | 140 | same as 4 |
| 7 | Child lock | 0 | 1 = on. On 2026-12-02, with the lock on from the bar menu, a 50 mL drink at 60 °C (000b) did not pour. The bar asked to release the lock |
| 8 | Energy saving | 30 | Minutes without use before the bar stops heating. 30-240, 0 = off. The bar menu calls it "heating off after" |
| 9 | First alarm | 0 | Wake-up boil. Bytes: minute, hour, on, 0. Writes are not reliable, see [Writes that the bar does not keep](#writes-that-the-bar-does-not-keep). The integration does not use it |
| 10 | Second alarm | 0 | same as 9 |
| 11 | UV time | 300 | Days since the UV-C lamp change. The bar menu shows 360 minus this, negative when overdue. Reset on the bar only |
| 12 | Filter time | 90 | Days since the filter change. The bar menu shows 180 minus this. Reset on the bar only. The home screen already shows "replace filter" at 5 days left |
| 13 | Global water usage | 1200 | Liters the bar produced, read-only. A 1 L pour moved it by 1 |
| 14 | Clock definition | 0 | 0 = 12 h, 1 = 24 h. The app never writes it |
| 15 | Machine time | 0 | Write only, bytes: minute, hour, 0, 0. The app writes it on every dashboard refresh. Verified 2026-12-01: the bar showed the right time after one write. The weekday is set on the bar only |
| 16 | Boiling temperature | 100 | °C. The app never writes it |
| 17 | Daily target | 100 | Tenths of a liter (100 = 10 L). App range 0.5-10 L. Writes are not reliable, see below. The integration does not use it |
| 18 | Daily target includes hot | 0 | 1 = hot water counts toward the daily target. With 1, hot water still did not change 0007, so it probably affects only the app. Writes are not reliable, see below. The integration does not use it |
| 19 | Disconnect event | write only | The app writes 1 before it disconnects |

The manual says to change the filter every 6 months or 2,000 L, and the UV-C lamp every 12 months.

## Writes that the bar does not keep

A read of 0005 right after a write, in the same connection, returns the written value even when
the bar does not keep it. To check a write, read the value again at least 10 seconds later.

Live tests on 2026-12-01. Each write ran in its own connection, and a read 10 seconds or more
later checked it:

| Id | Writes | Kept |
|----|--------|------|
| 7 | 1 write alone (1 → 0), on 2026-12-02 | 0 of 1. The bar menu still showed the lock on |
| 7 | 3 double writes (off, on, off; twice 1.5 s apart, one connection), on 2026-12-02 | 3 of 3. The bar menu and the lock showed each change |
| 4 | 1 double write, on 2026-12-02 | 1 of 1. The bar used the new amount |
| 8 | 5 writes, some alone and some 1-2 s after another write | 5 of 5 |
| 9 | 4 writes alone (on, off twice, a time change) | 0 of 4. The bar kept the old value |
| 9 | 3 writes about 1-2 s after another write to 9 | 3 of 3 |
| 17 | 2 writes alone (95 and 90) | 0 of 2. A write after another write was not tried |
| 18 | 1 write alone (0 → 1) | 0 of 1 |
| 18 | 2 writes about 1 s after another write to 18 (0 → 1, then 1 → 0) | 2 of 2 |

One result does not fit: at night, 06:30 on → 06:30 off kept the "off", but the time then read
00:00.

The cause is unknown. The app sends the same bytes (0004 id, then 0005 value). The only
difference that we found: the app keeps one long connection, and the integration connects for
each operation. We did not test if that is the cause. Ids 1-3, 5 and 6 were not tested.

The integration writes each value twice, 1.5 seconds apart, in one connection.

Because of these results, the integration has no daily goal and no wake-up boils. It does not
read 9, 10, 17 and 18. To check its own writes, the integration reads the value again in a new
connection, 10 seconds after the write.
