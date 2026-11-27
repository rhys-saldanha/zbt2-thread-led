#!/usr/bin/env bash
# Check out NabuCasa/silabs-firmware-builder at the pinned commit, clean.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
# shellcheck source=builder.env
. "$here/builder.env"
work="$here/.build/silabs-firmware-builder"

if [ ! -d "$work/.git" ]; then
    git clone --quiet "$BUILDER_REPO" "$work"
fi
git -C "$work" fetch --quiet origin "$BUILDER_COMMIT"
git -C "$work" checkout --quiet --force "$BUILDER_COMMIT"
git -C "$work" clean --quiet -fdx
