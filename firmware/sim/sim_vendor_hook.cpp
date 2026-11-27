/*
 * sim_vendor_hook.cpp
 *
 * Builds the real LED vendor handlers into OpenThread's simulation ot-rcp
 * (via OT_NCP_VENDOR_HOOK_SOURCE) so the proxy can be tested end to end
 * without hardware. The LED manager is replaced by a stub that appends one
 * line per call to the file named by ZBT2_SIM_LED_LOG.
 */

#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>

#include "../extension/zbt2_thread_led_extension/src/ncp_vendor_led.cpp"

#include "common/new.hpp"
#include "ncp/ncp_hdlc.hpp"

// From examples/platforms/utils/uart.h, which is not on the NCP library's include path
extern "C" otError otPlatUartEnable(void);
extern "C" otError otPlatUartSend(const uint8_t *aBuf, uint16_t aBufLength);

static void LogLine(const char *aFormat, ...)
{
    const char *path = getenv("ZBT2_SIM_LED_LOG");
    FILE       *file;
    va_list     args;

    if (path == nullptr || (file = fopen(path, "a")) == nullptr)
    {
        return;
    }

    va_start(args, aFormat);
    vfprintf(file, aFormat, args);
    va_end(args);
    fputc('\n', file);
    fclose(file);
}

extern "C" void led_manager_set_pattern(led_priority_t priority, const led_pattern_t *pattern)
{
    LogLine("set layer=%d mode=%d rgb=%04x%04x%04x period=%u duration=%lu bmin=%u bmax=%u", priority,
            pattern->mode, pattern->color.r, pattern->color.g, pattern->color.b, pattern->period_ms,
            static_cast<unsigned long>(pattern->duration_ms), pattern->brightness_min, pattern->brightness_max);
}

extern "C" void led_manager_clear_pattern(led_priority_t priority) { LogLine("clear layer=%d", priority); }

extern "C" void led_manager_set_color(led_priority_t priority, rgb_t color)
{
    led_pattern_t pattern = {};

    pattern.mode  = LED_MODE_STATIC;
    pattern.color = color;
    led_manager_set_pattern(priority, &pattern);
}

namespace ot {
namespace Ncp {

static OT_DEFINE_ALIGNED_VAR(sNcpRaw, sizeof(NcpHdlc), uint64_t);

extern "C" void otNcpHdlcInit(otInstance *aInstance, otNcpHdlcSendCallback aSendCallback)
{
    new (&sNcpRaw) NcpHdlc(static_cast<Instance *>(aInstance), aSendCallback);
}

} // namespace Ncp
} // namespace ot

static int SimNcpSend(const uint8_t *aBuf, uint16_t aBufLength)
{
    IgnoreError(otPlatUartSend(aBuf, aBufLength));
    return aBufLength;
}

extern "C" void otAppNcpInit(otInstance *aInstance)
{
    IgnoreError(otPlatUartEnable());
    otNcpHdlcInit(aInstance, SimNcpSend);
}
