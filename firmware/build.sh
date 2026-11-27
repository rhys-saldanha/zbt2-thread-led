#!/usr/bin/env bash
# Build the ZBT-2 OpenThread RCP firmware with host LED control.
#
# Clones NabuCasa/silabs-firmware-builder at a pinned commit, overlays this
# repo's extension and manifest, and runs the builder's container image.
# Output: firmware/artifacts/*.gbl
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
# shellcheck source=builder.env
. "$here/builder.env"
work="$here/.build/silabs-firmware-builder"
engine=${CONTAINER_ENGINE:-$(command -v docker || command -v podman)}

"$here/fetch-builder.sh"

cp -r "$here/extension/zbt2_thread_led_extension" "$work/src/openthread_rcp/extension/"
mkdir -p "$work/manifests/zbt2_thread_led"
cp "$here/manifests/zbt2_openthread_rcp_led.yaml" "$work/manifests/zbt2_thread_led/"

mkdir -p "$here/artifacts"
"$engine" run --rm \
    -v "$work:/repo:Z" \
    -v "$here/artifacts:/repo/artifacts:Z" \
    "$BUILDER_IMAGE" \
    --manifest manifests/zbt2_thread_led/zbt2_openthread_rcp_led.yaml \
    --output gbl \
    --output-dir artifacts
