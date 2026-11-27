/*
 * ncp_vendor_init.cpp
 *
 * With OPENTHREAD_ENABLE_NCP_VENDOR_HOOK set, OpenThread no longer defines
 * otNcpHdlcInit and the SDK drops examples/apps/ncp/ncp.c, so the UART glue
 * and NCP construction are provided here. Behaviour matches ncp.c for a
 * single-instance HDLC RCP.
 */

#include "openthread-core-config.h"

#include <openthread/ncp.h>

#include "common/code_utils.hpp"
#include "common/new.hpp"
#include "ncp/ncp_config.h"
#include "ncp/ncp_hdlc.hpp"
#include "utils/uart.h"

#if OPENTHREAD_CONFIG_NCP_SPI_ENABLE || OPENTHREAD_CONFIG_MULTIPAN_RCP_ENABLE
#error "led_vendor_openthread supports the single-instance HDLC RCP only"
#endif

namespace ot {
namespace Ncp {

static OT_DEFINE_ALIGNED_VAR(sNcpRaw, sizeof(NcpHdlc), uint64_t);

extern "C" void otNcpHdlcInit(otInstance *aInstance, otNcpHdlcSendCallback aSendCallback)
{
    NcpHdlc *ncpHdlc = new (&sNcpRaw) NcpHdlc(static_cast<Instance *>(aInstance), aSendCallback);

    OT_ASSERT(ncpHdlc == NcpBase::GetNcpInstance());
    OT_UNUSED_VARIABLE(ncpHdlc);
}

} // namespace Ncp
} // namespace ot

static int NcpSend(const uint8_t *aBuf, uint16_t aBufLength)
{
    IgnoreError(otPlatUartSend(aBuf, aBufLength));
    return aBufLength;
}

extern "C" void otPlatUartReceived(const uint8_t *aBuf, uint16_t aBufLength) { otNcpHdlcReceive(aBuf, aBufLength); }

extern "C" void otPlatUartSendDone(void) { otNcpHdlcSendDone(); }

extern "C" void otAppNcpInit(otInstance *aInstance)
{
    IgnoreError(otPlatUartEnable());
    otNcpHdlcInit(aInstance, NcpSend);
}
