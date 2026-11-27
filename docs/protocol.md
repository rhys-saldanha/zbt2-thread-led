# Spinel LED properties

The firmware adds four Spinel vendor properties. Payloads mirror the Zigbee
firmware's XNCP LED commands (`0x0F00`, and the `0x0F02`/`0x0F03` shape
proposed in NabuCasa/silabs-firmware-builder discussion #270), so a host
library can share code between the two.

| Key      | Name      | Access  | Value                                          |
| -------- | --------- | ------- | ---------------------------------------------- |
| `0x3D00` | `CAPS`    | get     | `u8` protocol version (1), `u32` feature bits  |
| `0x3D01` | `COLOR`   | set/get | 3 bytes RGB8, or 6 bytes RGB16 big-endian      |
| `0x3D02` | `PATTERN` | set/get | 18 bytes, little-endian (below)                |
| `0x3D03` | `CLEAR`   | set/get | `u8` layer                                     |

Feature bits: `0x1` colour, `0x2` patterns.

Stock firmware answers a `CAPS` get with `LAST_STATUS` `PROP_NOT_FOUND`, which
is how the proxy detects it.

## COLOR

Same as XNCP `0x0F00`: a static colour on the MANUAL layer. The 3-byte form
shifts each channel left by 8 (`0xFF` becomes `0xFF00`). A get returns the
6-byte form of the last value set.

## PATTERN

| Offset | Type  | Field            |                                     |
| ------ | ----- | ---------------- | ----------------------------------- |
| 0      | `u8`  | layer            | 1 MANUAL, 2 NOTIFICATION            |
| 1      | `u8`  | mode             | 0 off, 1 static, 2 blink, 3 pulse   |
| 2      | `u16` | red              | 0-65535                             |
| 4      | `u16` | green            |                                     |
| 6      | `u16` | blue             |                                     |
| 8      | `u16` | period_ms        | blink/pulse cycle                   |
| 10     | `u32` | duration_ms      | auto-clear after this, 0 = forever  |
| 14     | `u16` | brightness_min   | pulse only                          |
| 16     | `u16` | brightness_max   | pulse only                          |

Rejected with `INVALID_ARGUMENT`: a wrong length, any other layer, mode above
3, a pulse whose minimum is above its maximum, and a NOTIFICATION with
`duration_ms` 0 (a notification must expire on its own).

## CLEAR

Removes the host's pattern from a layer, handing the LED back to whatever is
underneath (normally the firmware's own status behaviour, which is off once a
network is formed).

## Layers

The LED manager has four layers; the highest active one is shown.

| Layer        | Owner                                      | Host access |
| ------------ | ------------------------------------------ | ----------- |
| BACKGROUND   | firmware: pulses white until a network is set | no       |
| MANUAL       | host: the "light"                          | yes         |
| NOTIFICATION | host: timed flashes                        | yes         |
| CRITICAL     | firmware: tilt warning, reset button       | no          |

Nothing is persisted. A reset returns the adapter to stock behaviour, and the
proxy re-sends the light state when it sees the RCP reset.

## Transport through the proxy

The RCP does not reply to TID 0, so the proxy borrows one of the host's TIDs
(1-15) that is not in flight, preferring the one the host finished most
recently, and holds host bytes back until the reply arrives. See
`proxy/src/zbt2_thread_led/proxy.py`.
