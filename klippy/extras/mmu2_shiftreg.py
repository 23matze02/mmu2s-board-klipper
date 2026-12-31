# Prusa MMU2S control board: DIR/ENABLE/LEDs via two 74HC595
#
# The original MMU2S board (MM-control rev 0.3/0.4, ATmega32U4) connects
# the DIR and ENABLE inputs of its three TMC2130 and the ten LEDs to two
# daisy-chained 74HC595 shift registers.  Klipper needs a real MCU pin as
# dir_pin, so each manual_stepper gets an unused dummy pin as dir_pin and
# this module writes the real DIR bit into the shift register before
# every move that changes direction.  A direction change first waits
# until all queued moves have physically finished, then writes the
# shift register and waits for the MCU to confirm, so the new direction
# is always set before the first step of the next move.
#
# ENABLE stays active permanently; Klipper switches the drivers on and
# off via TMC2130 toff ("virtual enable", no enable_pin configured).  On
# an MCU shutdown the MCU itself disables all drivers and lights the red
# LEDs (config_spi_shutdown).
#
# Shift register layout (MM-control-01 firmware, config.h / shr16.c):
#   bit 0/1  pulley   DIR / ENABLE (active low)
#   bit 2/3  selector DIR / ENABLE (active low)
#   bit 4/5  idler    DIR / ENABLE (active low)
#   bit 6-15 LEDs, tool t: green = led bit 2*(4-t), red = led bit 2*(4-t)+1
#            led bits 0-7 -> shift register bits 8-15, led bits 8/9 -> 6/7
#
# Install: see install.sh (links this file into ~/klipper/klippy/extras)
#
# Copyright (C) 2026 23matze02
# https://github.com/23matze02/mmu2s-board-klipper
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import logging
from . import bus

AXES = ['pulley', 'selector', 'idler']
NUM_TOOLS = 5
ENA_MASK = (1 << 1) | (1 << 3) | (1 << 5)

def _led_sr_bit(led_bit):
    if led_bit < 8:
        return led_bit + 8
    return led_bit - 2

def tool_led_masks(tool):
    base = 2 * (4 - tool)
    return 1 << _led_sr_bit(base), 1 << _led_sr_bit(base + 1)

ALL_GREEN = ALL_RED = 0
for _t in range(NUM_TOOLS):
    _g, _r = tool_led_masks(_t)
    ALL_GREEN |= _g
    ALL_RED |= _r

class ShiftRegAxis:
    def __init__(self, index, name, stepper_name, invert):
        self.index = index
        self.name = name
        self.stepper_name = stepper_name
        self.invert = invert
        self.positive = True
    def dir_bit(self):
        # Not inverted: positive moves have DIR low (as MM-control-01 "push")
        if self.positive == self.invert:
            return 1 << (2 * self.index)
        return 0

class MMU2ShiftReg:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.name = config.get_name()
        ppins = self.printer.lookup_object('pins')
        pins = {}
        for opt in ['data_pin', 'clock_pin', 'latch_pin', 'miso_pin']:
            pins[opt] = ppins.lookup_pin(config.get(opt))
        mcu = pins['latch_pin']['chip']
        for opt, pin_params in pins.items():
            if pin_params['chip'] is not mcu:
                raise config.error("%s: %s must be on the same mcu as latch_pin"
                                   % (self.name, opt))
        sw_pins = (pins['miso_pin']['pin'], pins['data_pin']['pin'],
                   pins['clock_pin']['pin'])
        speed = config.getint('spi_speed', 1000000, minval=100000)
        # The latch is the SPI chip select: it rises after the last bit
        # and copies the 16 bits to the outputs (SPI mode 0, MSB first)
        self.spi = bus.MCU_SPI(mcu, None, pins['latch_pin']['pin'], 0, speed,
                               sw_pins)
        self.axes = []
        for i, axis_name in enumerate(AXES):
            stepper_name = config.get(axis_name + '_stepper')
            section = 'manual_stepper ' + stepper_name
            if not config.has_section(section):
                raise config.error("%s: section [%s] not found"
                                   % (self.name, section))
            invert = config.getboolean(axis_name + '_dir_invert', False)
            self.axes.append(ShiftRegAxis(i, axis_name, stepper_name, invert))
        self.leds = 0
        self.value = self._calc_value()
        # Initial state at every MCU start, and state after a shutdown
        self.spi.spi_send(self._to_bytes(self.value))
        shutdown_value = (self.value & ~ALL_GREEN) | ENA_MASK | ALL_RED
        self.spi.setup_shutdown_msg(self._to_bytes(shutdown_value))
        self.toolhead = None
        self.is_batch = False
        self.printer.register_event_handler("klippy:connect",
                                            self._handle_connect)
        gcode = self.printer.lookup_object('gcode')
        gcode.register_command('MMU_LED', self.cmd_MMU_LED,
                               desc=self.cmd_MMU_LED_help)
        gcode.register_command('MMU_SHIFTREG', self.cmd_MMU_SHIFTREG,
                               desc=self.cmd_MMU_SHIFTREG_help)
    def _calc_value(self):
        value = self.leds
        for axis in self.axes:
            value |= axis.dir_bit()
        return value
    def _to_bytes(self, value):
        return [(value >> 8) & 0xff, value & 0xff]
    def _write(self, wait, after_time=None):
        self.value = self._calc_value()
        data = self._to_bytes(self.value)
        # reqclock orders the write behind all step commands up to after_time
        # (the host sends queued messages by reqclock, a write with reqclock 0
        # could overtake steps that are still queued)
        reqclock = 0
        if after_time is not None:
            reqclock = self.spi.get_mcu().print_time_to_clock(after_time)
        if wait and not self.is_batch:
            # Blocks until the MCU has shifted out and latched the data
            self.spi.spi_transfer(data, reqclock=reqclock)
        else:
            self.spi.spi_send(data, reqclock=reqclock)
    def _handle_connect(self):
        self.toolhead = self.printer.lookup_object('toolhead')
        start_args = self.printer.get_start_args()
        self.is_batch = start_args.get('debugoutput') is not None
        for axis in self.axes:
            ms = self.printer.lookup_object(
                'manual_stepper ' + axis.stepper_name)
            self._wrap_manual_stepper(ms, axis)
    def _wrap_manual_stepper(self, ms, axis):
        # Hook every way a manual_stepper can start a move: MANUAL_STEPPER
        # MOVE, STOP_ON_ENDSTOP homing moves and G1 moves on a GCODE_AXIS
        orig_do_move = ms.do_move
        orig_do_homing_move = ms.do_homing_move
        orig_check_move = ms.check_move
        def do_move(movepos, speed, accel, sync=True):
            self._prepare_dir(axis, movepos - ms.commanded_pos, ms)
            orig_do_move(movepos, speed, accel, sync)
        def do_homing_move(movepos, speed, accel,
                           probe_pos, triggered, check_trigger):
            self._prepare_dir(axis, movepos - ms.commanded_pos, ms)
            orig_do_homing_move(movepos, speed, accel,
                                probe_pos, triggered, check_trigger)
        def check_move(move, ea_index):
            orig_check_move(move, ea_index)
            # Called by toolhead.move() before the move is queued
            self._prepare_dir(axis, move.axes_d[ea_index], None)
        ms.do_move = do_move
        ms.do_homing_move = do_homing_move
        ms.check_move = check_move
    def _prepare_dir(self, axis, dist, ms):
        if abs(dist) < 1e-9:
            return
        positive = dist > 0.
        if positive == axis.positive:
            return
        # Let all queued moves finish with the old direction first
        if ms is not None:
            ms.sync_print_time()
        end_time = self.toolhead.get_last_move_time()
        self.toolhead.wait_moves()
        # All steps of earlier moves must be sent before the new DIR state
        self.toolhead.flush_step_generation()
        axis.positive = positive
        self._write(wait=True, after_time=end_time)
        logging.info("mmu2_shiftreg: %s direction %s (0x%04x)", axis.name,
                     "+" if positive else "-", self.value)
    cmd_MMU_LED_help = "Set the LEDs of the MMU2S board"
    def cmd_MMU_LED(self, gcmd):
        tool = gcmd.get('TOOL', 'ALL').upper()
        if tool == 'ALL':
            tools = range(NUM_TOOLS)
        else:
            try:
                tools = [int(tool)]
            except ValueError:
                raise gcmd.error("TOOL must be 0-%d or ALL" % (NUM_TOOLS - 1,))
            if tools[0] < 0 or tools[0] >= NUM_TOOLS:
                raise gcmd.error("TOOL must be 0-%d or ALL" % (NUM_TOOLS - 1,))
        if gcmd.get_int('EXCLUSIVE', 0):
            self.leds = 0
        green = gcmd.get_int('GREEN', 0, minval=0, maxval=1)
        red = gcmd.get_int('RED', 0, minval=0, maxval=1)
        for t in tools:
            g, r = tool_led_masks(t)
            self.leds &= ~(g | r)
            if green:
                self.leds |= g
            if red:
                self.leds |= r
        self._write(wait=False)
    cmd_MMU_SHIFTREG_help = "Report the MMU2S shift register state"
    def cmd_MMU_SHIFTREG(self, gcmd):
        dirs = " ".join(["%s:%s" % (a.name, "+" if a.positive else "-")
                         for a in self.axes])
        gcmd.respond_info("shift register 0x%04x, direction %s"
                          % (self.value, dirs))
    def get_status(self, eventtime):
        status = {'value': self.value}
        for axis in self.axes:
            status[axis.name + '_dir'] = 1 if axis.positive else -1
        return status

def load_config(config):
    return MMU2ShiftReg(config)
