#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# build.sh <kernel source .tar.xz/.bz2> <kernel headers folder> <output folder>
# Builds the rear camera drivers (see README.md). Only six files of the kernel source are used.
set -e
SOURCE=$1 HEADERS=$2 OUT=$3
HERE=$(cd "$(dirname "$0")" && pwd)
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

tar -xf "$SOURCE" -C "$WORK" --strip-components=1 --wildcards \
  '*/drivers/clk/clk-tps68470.c' '*/drivers/regulator/tps68470-regulator.c' '*/drivers/gpio/gpio-tps68470.c' \
  '*/drivers/media/i2c/ov8858.c' '*/drivers/media/pci/intel/ipu-bridge.c' '*/drivers/platform/x86/intel/int3472/*'
mkdir "$WORK/build"
for f in drivers/clk/clk-tps68470.c drivers/regulator/tps68470-regulator.c drivers/gpio/gpio-tps68470.c \
         drivers/media/i2c/ov8858.c drivers/media/pci/intel/ipu-bridge.c \
         drivers/platform/x86/intel/int3472/tps68470.c drivers/platform/x86/intel/int3472/tps68470.h \
         drivers/platform/x86/intel/int3472/tps68470_board_data.c; do
  cp "$WORK/$f" "$WORK/build/"
done
# Older kernels keep this header next to the driver, newer ones in include/linux.
[ ! -e "$WORK/drivers/platform/x86/intel/int3472/common.h" ] || cp "$WORK/drivers/platform/x86/intel/int3472/common.h" "$WORK/build/"
python3 "$HERE/patch.py" "$WORK/build"
cat > "$WORK/build/Makefile" <<'MK'
obj-m := clk-tps68470.o tps68470-regulator.o gpio-tps68470.o ov8858.o ipu-bridge.o intel_skl_int3472_tps68470.o
intel_skl_int3472_tps68470-y := tps68470.o tps68470_board_data.o
MK
make -C "$HEADERS" M="$WORK/build" modules
mkdir -p "$OUT"
for m in clk-tps68470 tps68470-regulator gpio-tps68470 ov8858 ipu-bridge intel_skl_int3472_tps68470; do
  strip --strip-debug "$WORK/build/$m.ko"
  cp "$WORK/build/$m.ko" "$OUT/"
done
