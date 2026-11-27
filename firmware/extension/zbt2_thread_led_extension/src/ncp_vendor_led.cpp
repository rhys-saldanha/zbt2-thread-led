/*
 * ncp_vendor_led.cpp
 *
 * Spinel vendor property handlers for the ZBT-2 LED. Only the MANUAL and
 * NOTIFICATION layers are writable, so the firmware's own network-state
 * (BACKGROUND) and tilt/reset (CRITICAL) feedback can never be overridden.
 * Nothing is persisted: a reset returns the LED to stock behaviour.
 */

#include "openthread-core-config.h"

#include <string.h>

#include "common/code_utils.hpp"
#include "ncp/ncp_base.hpp"

extern "C" {
#include "led_manager.h"
}

#include "zbt2_led_spinel.h"

#if OPENTHREAD_ENABLE_NCP_VENDOR_HOOK

namespace {

uint8_t       sColor[6];
led_pattern_t sPattern;
uint8_t       sPatternLayer;
uint8_t       sClearedLayer;

bool IsHostLayer(uint8_t aLayer) { return aLayer == LED_PRIORITY_MANUAL || aLayer == LED_PRIORITY_NOTIFICATION; }

otError SetColor(ot::Spinel::Decoder &aDecoder)
{
    otError        error = OT_ERROR_NONE;
    const uint8_t *data;
    uint16_t       length;
    rgb_t          color;

    SuccessOrExit(error = aDecoder.ReadData(data, length));

    if (length == 3)
    {
        uint8_t wide[6] = {data[0], 0, data[1], 0, data[2], 0};
        memcpy(sColor, wide, sizeof(sColor));
    }
    else if (length == 6)
    {
        memcpy(sColor, data, sizeof(sColor));
    }
    else
    {
        ExitNow(error = OT_ERROR_INVALID_ARGS);
    }

    color.r = static_cast<uint16_t>((sColor[0] << 8) | sColor[1]);
    color.g = static_cast<uint16_t>((sColor[2] << 8) | sColor[3]);
    color.b = static_cast<uint16_t>((sColor[4] << 8) | sColor[5]);

    led_manager_set_color(LED_PRIORITY_MANUAL, color);

exit:
    return error;
}

otError SetPattern(ot::Spinel::Decoder &aDecoder)
{
    otError       error = OT_ERROR_NONE;
    uint8_t       layer;
    uint8_t       mode;
    led_pattern_t pattern;

    VerifyOrExit(aDecoder.GetRemainingLength() == ZBT2_LED_PATTERN_LEN, error = OT_ERROR_INVALID_ARGS);

    SuccessOrExit(error = aDecoder.ReadUint8(layer));
    SuccessOrExit(error = aDecoder.ReadUint8(mode));
    SuccessOrExit(error = aDecoder.ReadUint16(pattern.color.r));
    SuccessOrExit(error = aDecoder.ReadUint16(pattern.color.g));
    SuccessOrExit(error = aDecoder.ReadUint16(pattern.color.b));
    SuccessOrExit(error = aDecoder.ReadUint16(pattern.period_ms));
    SuccessOrExit(error = aDecoder.ReadUint32(pattern.duration_ms));
    SuccessOrExit(error = aDecoder.ReadUint16(pattern.brightness_min));
    SuccessOrExit(error = aDecoder.ReadUint16(pattern.brightness_max));

    VerifyOrExit(IsHostLayer(layer), error = OT_ERROR_INVALID_ARGS);
    VerifyOrExit(mode <= LED_MODE_PULSE, error = OT_ERROR_INVALID_ARGS);
    VerifyOrExit(mode != LED_MODE_PULSE || pattern.brightness_min <= pattern.brightness_max,
                 error = OT_ERROR_INVALID_ARGS);
    // A notification must expire on its own
    VerifyOrExit(layer != LED_PRIORITY_NOTIFICATION || pattern.duration_ms > 0, error = OT_ERROR_INVALID_ARGS);

    pattern.mode = static_cast<led_mode_t>(mode);

    led_manager_set_pattern(static_cast<led_priority_t>(layer), &pattern);

    sPattern      = pattern;
    sPatternLayer = layer;

exit:
    return error;
}

otError SetClear(ot::Spinel::Decoder &aDecoder)
{
    otError error = OT_ERROR_NONE;
    uint8_t layer;

    SuccessOrExit(error = aDecoder.ReadUint8(layer));
    VerifyOrExit(aDecoder.GetRemainingLength() == 0, error = OT_ERROR_INVALID_ARGS);
    VerifyOrExit(IsHostLayer(layer), error = OT_ERROR_INVALID_ARGS);

    led_manager_clear_pattern(static_cast<led_priority_t>(layer));
    sClearedLayer = layer;

exit:
    return error;
}

otError GetPattern(ot::Spinel::Encoder &aEncoder)
{
    otError error = OT_ERROR_NONE;

    SuccessOrExit(error = aEncoder.WriteUint8(sPatternLayer));
    SuccessOrExit(error = aEncoder.WriteUint8(static_cast<uint8_t>(sPattern.mode)));
    SuccessOrExit(error = aEncoder.WriteUint16(sPattern.color.r));
    SuccessOrExit(error = aEncoder.WriteUint16(sPattern.color.g));
    SuccessOrExit(error = aEncoder.WriteUint16(sPattern.color.b));
    SuccessOrExit(error = aEncoder.WriteUint16(sPattern.period_ms));
    SuccessOrExit(error = aEncoder.WriteUint32(sPattern.duration_ms));
    SuccessOrExit(error = aEncoder.WriteUint16(sPattern.brightness_min));
    error = aEncoder.WriteUint16(sPattern.brightness_max);

exit:
    return error;
}

} // namespace

namespace ot {
namespace Ncp {

otError NcpBase::VendorCommandHandler(uint8_t aHeader, unsigned int aCommand)
{
    OT_UNUSED_VARIABLE(aCommand);

    return PrepareLastStatusResponse(aHeader, SPINEL_STATUS_INVALID_COMMAND);
}

void NcpBase::VendorHandleFrameRemovedFromNcpBuffer(Spinel::Buffer::FrameTag aFrameTag)
{
    OT_UNUSED_VARIABLE(aFrameTag);
}

otError NcpBase::VendorGetPropertyHandler(spinel_prop_key_t aPropKey)
{
    otError error = OT_ERROR_NONE;

    switch (static_cast<unsigned int>(aPropKey))
    {
    case ZBT2_LED_SPINEL_PROP_CAPS:
        SuccessOrExit(error = mEncoder.WriteUint8(ZBT2_LED_PROTOCOL_VERSION));
        error = mEncoder.WriteUint32(ZBT2_LED_FEATURE_COLOR | ZBT2_LED_FEATURE_PATTERNS);
        break;

    case ZBT2_LED_SPINEL_PROP_COLOR:
        error = mEncoder.WriteData(sColor, sizeof(sColor));
        break;

    case ZBT2_LED_SPINEL_PROP_PATTERN:
        error = GetPattern(mEncoder);
        break;

    case ZBT2_LED_SPINEL_PROP_CLEAR:
        error = mEncoder.WriteUint8(sClearedLayer);
        break;

    default:
        error = OT_ERROR_NOT_FOUND;
        break;
    }

exit:
    if (error != OT_ERROR_NONE && error != OT_ERROR_NOT_FOUND)
    {
        error = mEncoder.OverwriteWithLastStatusError(ThreadErrorToSpinelStatus(error));
    }

    return error;
}

otError NcpBase::VendorSetPropertyHandler(spinel_prop_key_t aPropKey)
{
    otError error;

    switch (static_cast<unsigned int>(aPropKey))
    {
    case ZBT2_LED_SPINEL_PROP_COLOR:
        error = SetColor(mDecoder);
        break;

    case ZBT2_LED_SPINEL_PROP_PATTERN:
        error = SetPattern(mDecoder);
        break;

    case ZBT2_LED_SPINEL_PROP_CLEAR:
        error = SetClear(mDecoder);
        break;

    default:
        error = OT_ERROR_NOT_FOUND;
        break;
    }

    return error;
}

} // namespace Ncp
} // namespace ot

#endif // OPENTHREAD_ENABLE_NCP_VENDOR_HOOK
