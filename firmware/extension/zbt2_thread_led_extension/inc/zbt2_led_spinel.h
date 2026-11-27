/*
 * zbt2_led_spinel.h
 *
 * Spinel vendor properties for ZBT-2 LED control from an OpenThread host.
 * The payloads mirror the Zigbee firmware's XNCP LED commands. See
 * docs/protocol.md for the wire format.
 */

#ifndef ZBT2_LED_SPINEL_H
#define ZBT2_LED_SPINEL_H

#define ZBT2_LED_SPINEL_PROP_BASE 0x3D00

// GET: uint8 protocol version, uint32 feature bitmap
#define ZBT2_LED_SPINEL_PROP_CAPS (ZBT2_LED_SPINEL_PROP_BASE + 0)
// SET/GET: 3 bytes RGB8 or 6 bytes RGB16 big-endian, static colour on MANUAL
#define ZBT2_LED_SPINEL_PROP_COLOR (ZBT2_LED_SPINEL_PROP_BASE + 1)
// SET/GET: 18 bytes, little-endian, see ZBT2_LED_PATTERN_LEN
#define ZBT2_LED_SPINEL_PROP_PATTERN (ZBT2_LED_SPINEL_PROP_BASE + 2)
// SET/GET: uint8 layer to clear
#define ZBT2_LED_SPINEL_PROP_CLEAR (ZBT2_LED_SPINEL_PROP_BASE + 3)

#define ZBT2_LED_PROTOCOL_VERSION 1

#define ZBT2_LED_FEATURE_COLOR (1u << 0)
#define ZBT2_LED_FEATURE_PATTERNS (1u << 1)

// layer u8, mode u8, r u16, g u16, b u16, period_ms u16, duration_ms u32,
// brightness_min u16, brightness_max u16
#define ZBT2_LED_PATTERN_LEN 18

#endif // ZBT2_LED_SPINEL_H
