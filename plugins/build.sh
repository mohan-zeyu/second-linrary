#!/usr/bin/env bash
# Build the QEMU plugins of this directory against the plugin header of the QEMU source tree:
#   rvvclass   counts per class of instruction
#   rvvcost    cycles estimated from measured costs, and a cache simulation (used through rvvcost.py)
set -euo pipefail
. "$(dirname "$0")/../scripts/env.sh"
QSRC=${QSRC:-$(dirname "$QEMU_BUILD")}
mkdir -p "$REPO/build/plugins"
for p in rvvclass rvvcost; do
  gcc -O2 -shared -fPIC $(pkg-config --cflags glib-2.0) -I"$QSRC/include/plugins" \
    "$REPO/plugins/$p.c" -o "$REPO/build/plugins/lib$p.so" $(pkg-config --libs glib-2.0)
  echo "built $REPO/build/plugins/lib$p.so"
done
