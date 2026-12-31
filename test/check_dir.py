#!/usr/bin/env python3
# Check a parsed MCU dump of the MMU board: every step of every MMU motor
# must be generated while the shift register holds the matching DIR bit.
#
#   check_dir.py dump.txt hardware.cfg
#
# Copyright (C) 2026 23matze02
# https://github.com/23matze02/mmu2s-board-klipper
# This file may be distributed under the terms of the GNU GPLv3 license.
import re
import sys

AXES = {'pulley': 0, 'selector': 1, 'idler': 2}
STEP_PINS = {'PB4': 'pulley', 'PD4': 'selector', 'PD6': 'idler'}

def read_inverts(cfg_path):
    inverts = {a: False for a in AXES}
    for line in open(cfg_path):
        m = re.match(r'\s*(pulley|selector|idler)_dir_invert\s*[:=]\s*(\w+)',
                     line)
        if m:
            inverts[m.group(1)] = m.group(2).lower() in ('true', '1')
    return inverts

def main():
    dump, cfg = sys.argv[1], sys.argv[2]
    inverts = read_inverts(cfg)
    sr_oid = None
    oid_axis = {}
    sr_value = None
    next_dir = {}
    steps = {a: 0 for a in AXES}
    dir_changes = 0
    errors = 0
    for lineno, line in enumerate(open(dump), 1):
        m = re.match(r'config_spi oid=(\d+) pin=PB6', line)
        if m:
            sr_oid = m.group(1)
            continue
        m = re.match(r'config_stepper oid=(\d+) step_pin=(\w+)', line)
        if m and m.group(2) in STEP_PINS:
            oid_axis[m.group(1)] = STEP_PINS[m.group(2)]
            continue
        m = re.match(r'spi_send oid=(\d+) data=(.*)', line)
        if m and m.group(1) == sr_oid:
            data = eval(m.group(2))
            new_value = (data[0] << 8) | data[1]
            if sr_value is not None and (new_value ^ sr_value) & 0x15:
                dir_changes += 1
            sr_value = new_value
            continue
        m = re.match(r'set_next_step_dir oid=(\d+) dir=(\d)', line)
        if m and m.group(1) in oid_axis:
            next_dir[oid_axis[m.group(1)]] = int(m.group(2))
            continue
        m = re.match(r'queue_step oid=(\d+)', line)
        if m and m.group(1) in oid_axis:
            axis = oid_axis[m.group(1)]
            positive = next_dir.get(axis, 1) == 1
            want = 1 if positive == inverts[axis] else 0
            have = (sr_value >> (2 * AXES[axis])) & 1
            steps[axis] += 1
            if have != want:
                errors += 1
                if errors <= 10:
                    print("line %d: %s step %s with DIR bit %d (want %d)"
                          % (lineno, axis, "+" if positive else "-",
                             have, want))
    print("step commands checked: %s, DIR changes: %d, errors: %d"
          % (steps, dir_changes, errors))
    if sr_oid is None or not all(steps.values()) or not dir_changes:
        print("FAIL: test did not move every motor or change a direction")
        return 1
    return 1 if errors else 0

if __name__ == '__main__':
    sys.exit(main())
