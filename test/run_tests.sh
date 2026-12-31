#!/bin/bash
# Batch tests without hardware:
#   1. build the ATmega32U4 firmware and check that it fits next to the
#      bootloader (28 KB)
#   2. load the package config in klippy batch mode and run test gcode
#   3. check in the generated MCU commands that every MMU step happens with
#      the matching DIR bit in the shift register
#
#   KLIPPER_DIR=~/klipper PYTHON=~/klippy-env/bin/python test/run_tests.sh
#
# Copyright (C) 2026 23matze02
# https://github.com/23matze02/mmu2s-board-klipper
# This file may be distributed under the terms of the GNU GPLv3 license.
set -e

KLIPPER_DIR="${KLIPPER_DIR:-$HOME/klipper}"
PYTHON="${PYTHON:-python3}"
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$(mktemp -d)"
trap '[ -n "$KEEP" ] || rm -rf "$WORK"' EXIT; echo "work dir: $WORK"

echo "== firmware build"
cp "$REPO_DIR/firmware/atmega32u4.config" "$WORK/kconfig"
make -s -C "$KLIPPER_DIR" KCONFIG_CONFIG="$WORK/kconfig" OUT="$WORK/fw/" olddefconfig >/dev/null
make -s -C "$KLIPPER_DIR" KCONFIG_CONFIG="$WORK/kconfig" OUT="$WORK/fw/" -j"$(nproc)" >/dev/null
SIZE=$(avr-size -A "$WORK/fw/klipper.elf" | awk '$1==".text" || $1==".data" {s+=$2} END {print s}')
echo "flash used: $SIZE of 28672 bytes"
[ "$SIZE" -le 28672 ] || { echo "FAIL: firmware too large"; exit 1; }
DICT="$WORK/fw/klipper.dict"

echo "== klippy batch run"
# klippy copy with this repo's module, the installed Klipper stays untouched
cp -r "$KLIPPER_DIR/klippy" "$WORK/klippy"
# remove first: an installed copy may be a symlink into a live config
rm -f "$WORK/klippy/extras/mmu2_shiftreg.py"
cp "$REPO_DIR/klippy/extras/mmu2_shiftreg.py" "$WORK/klippy/extras/"
rm -f /tmp/mmu2s-test-variables.cfg
cd "$REPO_DIR/test"
"$PYTHON" "$WORK/klippy/klippy.py" printer.cfg -i moves.gcode \
    -o "$WORK/out.serial" -v -l "$WORK/klippy.log" -d "$DICT" -d mmu="$DICT" \
    || { tail -40 "$WORK/klippy.log"; echo "FAIL: klippy batch run"; exit 1; }
if grep -q "^!! " "$WORK/klippy.log"; then
    grep "^!! " "$WORK/klippy.log"; echo "FAIL: gcode error"; exit 1
fi
grep -E "^// shift register|mmu2_shiftreg:" "$WORK/klippy.log" || true

echo "== DIR check"
"$PYTHON" "$WORK/klippy/parsedump.py" "$DICT" "$WORK/out.serial-mmu" > "$WORK/mmu.txt"
"$PYTHON" "$REPO_DIR/test/check_dir.py" "$WORK/mmu.txt" "$REPO_DIR/config/mmu2s_hardware.cfg"
echo "== all tests passed"
