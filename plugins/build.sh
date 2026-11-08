#!/usr/bin/env bash
# Build the rvvclass TCG plugin against the QEMU source tree's plugin header.
set -euo pipefail
. "$(dirname "$0")/../scripts/env.sh"
QSRC=${QSRC:-$(dirname "$QEMU_BUILD")}
mkdir -p "$REPO/build/plugins"
gcc -O2 -shared -fPIC $(pkg-config --cflags glib-2.0) -I"$QSRC/include/plugins" \
  "$REPO/plugins/rvvclass.c" -o "$REPO/build/plugins/librvvclass.so" $(pkg-config --libs glib-2.0)
echo "built $REPO/build/plugins/librvvclass.so"
