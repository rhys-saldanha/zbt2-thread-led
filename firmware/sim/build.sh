#!/usr/bin/env bash
# Build a simulated RCP with the LED vendor handlers, and a POSIX host CLI.
#
# The RCP uses the OpenThread commit the Simplicity SDK pins for the firmware;
# the host uses a recent main, like current otbr-agent releases.
# Needs gcc/g++, ninja and cmake (falls back to `uvx cmake`).
# Output: firmware/.build/sim/{ot-rcp,ot-cli}
set -euo pipefail

RCP_OT_COMMIT=fb274efe68be744992e8cd6ac4372ac9fee58707
HOST_OT_COMMIT=${HOST_OT_COMMIT:-main}

here=$(cd "$(dirname "$0")" && pwd)
firmware=$(dirname "$here")
build="$firmware/.build"
out="$build/sim"
nabucasa_inc="$build/silabs-firmware-builder/extension/nabucasa_hardware_extension/inc"
cmake=$(command -v cmake || echo "uvx cmake")

[ -d "$nabucasa_inc" ] || "$firmware/fetch-builder.sh"

checkout() {
    local dir=$1 commit=$2
    [ -d "$dir/.git" ] || git clone --quiet https://github.com/openthread/openthread.git "$dir"
    git -C "$dir" fetch --quiet --depth 1 origin "$commit"
    git -C "$dir" checkout --quiet --force FETCH_HEAD
    git -C "$dir" submodule update --quiet --init --recursive --depth 1
}

checkout "$build/openthread-rcp" "$RCP_OT_COMMIT"
checkout "$build/openthread-host" "$HOST_OT_COMMIT"

inc="-I$nabucasa_inc -I$firmware/extension/zbt2_thread_led_extension/inc"

$cmake -S "$build/openthread-rcp" -B "$build/rcp-build" -G Ninja \
    -DOT_PLATFORM=simulation -DOT_APP_CLI=OFF -DOT_APP_NCP=OFF -DOT_APP_RCP=ON \
    -DOT_FTD=OFF -DOT_MTD=OFF -DOT_RCP=ON \
    -DOT_NCP_VENDOR_HOOK_SOURCE="$here/sim_vendor_hook.cpp" \
    -DCMAKE_CXX_FLAGS="$inc" >/dev/null
$cmake --build "$build/rcp-build" --target ot-rcp

$cmake -S "$build/openthread-host" -B "$build/host-build" -G Ninja \
    -DOT_PLATFORM=posix -DOT_APP_NCP=OFF -DOT_APP_RCP=OFF -DOT_FTD=ON -DOT_MTD=OFF -DOT_RCP=OFF \
    -DOT_DAEMON=OFF -DOT_LOG_OUTPUT=PLATFORM_DEFINED >/dev/null
$cmake --build "$build/host-build" --target ot-cli

mkdir -p "$out"
cp "$(find "$build/rcp-build" -name ot-rcp -type f | head -1)" "$out/"
cp "$(find "$build/host-build" -name ot-cli -type f | head -1)" "$out/"
echo "Built $out/ot-rcp and $out/ot-cli"
