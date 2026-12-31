#!/bin/bash
# Build Klipper for the Prusa MMU2S control board and flash it through the
# board's bootloader (AVR109) over USB.
#
#   firmware/flash.sh                  build + flash
#   firmware/flash.sh --backup FILE    read the current firmware into FILE first
#   firmware/flash.sh --hex FILE       flash FILE instead of building
#                                      (e.g. a stock firmware .hex to go back)
#
# Copyright (C) 2026 23matze02
# https://github.com/23matze02/mmu2s-board-klipper
# This file may be distributed under the terms of the GNU GPLv3 license.
set -e

KLIPPER_DIR="${KLIPPER_DIR:-$HOME/klipper}"
SRC_DIR="$(cd "$(dirname "$0")" && pwd)"
OUT_DIR="$KLIPPER_DIR/out-mmu2s"
KCONFIG="$KLIPPER_DIR/.config-mmu2s"

BACKUP=""
HEX=""
while [ $# -gt 0 ]; do
    case "$1" in
        --backup) BACKUP="$2"; shift 2 ;;
        --hex) HEX="$2"; shift 2 ;;
        -h|--help) sed -n 2,9p "$0"; exit 0 ;;
        *) echo "unknown option $1"; exit 1 ;;
    esac
done

# USB IDs: bootloader 2c99:0003, stock firmware 2341:8036 or 2c99:0004,
# Klipper 1d50:614e (product "atmega32u4")
find_port() {  # $1 = vendor, $2 = product (optional)
    for p in /dev/ttyACM*; do
        [ -e "$p" ] || continue
        props=$(udevadm info -q property -n "$p" 2>/dev/null)
        echo "$props" | grep -q "ID_VENDOR_ID=$1" || continue
        [ -n "$2" ] && ! echo "$props" | grep -q "ID_MODEL=$2" && continue
        echo "$p"; return
    done
}

enter_bootloader() {
    local app
    app=$(find_port 2341)
    [ -z "$app" ] && app=$(find_port 2c99)
    if [ -n "$app" ]; then
        echo "Stock firmware found on $app, requesting the bootloader (1200 baud)"
        stty -F "$app" 1200 || true
    else
        echo "Press the reset button on the MMU board now (waiting 30 s) ..."
    fi
    for i in $(seq 1 300); do
        BL=$(find_port 2c99 | head -1)
        if [ -n "$BL" ] && udevadm info -q property -n "$BL" | grep -q "ID_MODEL_ID=0003"; then
            sleep 0.3
            return 0
        fi
        sleep 0.1
    done
    echo "Bootloader not found"; exit 1
}

if [ -z "$HEX" ]; then
    echo "Building Klipper for the ATmega32U4 in $OUT_DIR"
    cp "$SRC_DIR/atmega32u4.config" "$KCONFIG"
    make -C "$KLIPPER_DIR" KCONFIG_CONFIG="$KCONFIG" OUT="$OUT_DIR/" olddefconfig >/dev/null
    make -C "$KLIPPER_DIR" KCONFIG_CONFIG="$KCONFIG" OUT="$OUT_DIR/" -j"$(nproc)" >/dev/null
    HEX="$OUT_DIR/klipper.elf.hex"
    avr-size "$OUT_DIR/klipper.elf"
fi

if [ -n "$BACKUP" ]; then
    enter_bootloader
    echo "Reading the current firmware into $BACKUP"
    avrdude -p atmega32u4 -c avr109 -P "$BL" -U flash:r:"$BACKUP":i
    sleep 3
fi

enter_bootloader
echo "Flashing $HEX via $BL"
avrdude -p atmega32u4 -c avr109 -P "$BL" -D -U flash:w:"$HEX":i
sleep 3
ls -l /dev/serial/by-id/ | grep -i atmega32u4 || true
echo "Done. Put the /dev/serial/by-id/ path into [mcu mmu] of mmu2s_hardware.cfg"
