# mmu2s-board-klipper

Run a Prusa **MMU2S** with Klipper on its **original MM-control board**
(ATmega32U4, connected by USB). You don't need an extra controller board, and
you don't need a Klipper fork.

The MM-control board wires the DIR and ENABLE lines of its three TMC2130
drivers to two 74HC595 shift registers instead of MCU pins. Stock Klipper
can't drive that. This package adds a small Klippy module
(`mmu2_shiftreg`) that writes the shift register over software SPI before
every move that changes direction. Ready-made macros for homing, loading,
unloading, tool changes, the LEDs and the buttons come with it.

> Tested on MM-control **rev 0.4.4 (09/2019)** with Klipper v0.14.
> Rev 0.3 uses the same pin map but has not been tested.

## Features

- All three steppers on the MMU board: pulley (gear), selector and idler
  as `manual_stepper`, TMC2130 over SPI.
- FINDA as a gear endstop and as a `filament_switch_sensor`.
- Sensorless (StallGuard / DIAG pin) homing for the selector. The idler
  homes against its end stop by default.
- Gear and extruder move synchronized (the gear is registered as a G-code
  axis) to grab the filament in the extruder and to pull it out after tip
  shaping.
- Optional filament sensor between the bowden tube and the extruder.
- The loaded slot is kept in `[save_variables]` and survives restarts.
- LEDs as on the stock firmware. Buttons select a slot and preload
  filament.
- Hooks for parking, tip shaping and error handling, so you can plug in
  your own macros.
- Motor drivers are switched off and all LEDs turn red when the MCU shuts
  down.

## Requirements

- Prusa MMU2S with the MM-control board (rev 0.3 / 0.4)
- Klipper (tested with v0.14) on a host with a free USB port
- `gcc-avr`, `avr-libc` and `avrdude` to build and flash the firmware
- `[save_variables]` in your printer config

## Installation

```sh
cd ~
git clone https://github.com/23matze02/mmu2s-board-klipper.git
cd mmu2s-board-klipper
./install.sh
```

`install.sh` links the module into `~/klipper/klippy/extras` and the
config folder to `~/printer_data/config/mmu2s`. It also creates
`~/printer_data/config/mmu2s_settings.cfg` for your own settings. Set
`KLIPPER_DIR` / `CONFIG_DIR` if your paths are different.

Add to `printer.cfg`:

```ini
[include mmu2s/mmu2s_hardware.cfg]
[include mmu2s/mmu2s_macros.cfg]
#[include mmu2s/mmu2s_tools.cfg]    # T0..T4 -> MMU_CHANGE_TOOL
#[include mmu2s/mmu2s_menu.cfg]     # menu for a printer display
[include mmu2s_settings.cfg]        # must come after mmu2s_macros.cfg

[save_variables]                    # if you do not have it yet
filename: ~/printer_data/config/variables.cfg
```

For updates through Moonraker, add to `moonraker.conf`:

```ini
[update_manager mmu2s-board-klipper]
type: git_repo
path: ~/mmu2s-board-klipper
origin: https://github.com/23matze02/mmu2s-board-klipper.git
primary_branch: main
managed_services: klipper
install_script: install.sh
```

## Flashing the MMU board

```sh
firmware/flash.sh --backup ~/mmu-stock-firmware.hex
```

This builds Klipper with [firmware/atmega32u4.config](firmware/atmega32u4.config)
in `~/klipper/out-mmu2s` and flashes it with avrdude through the Prusa
bootloader (AVR109, USB id `2c99:0003`). `--backup` first reads the current
firmware into a file.

- **Stock firmware on the board:** the script enters the bootloader by
  itself (1200 baud touch).
- **Klipper already on the board:** Klipper on AVR can't enter the
  bootloader by itself. Press the reset button on the MMU when the
  script asks for it. The bootloader waits a few seconds after reset.

Afterwards the board shows up as
`/dev/serial/by-id/usb-Klipper_atmega32u4_...`. Put that path into
`serial:` in `[mcu mmu]`. To do that, copy the `[mcu mmu]` section into
your `mmu2s_settings.cfg`; Klipper merges sections with the same name.

The firmware is about 17.8 KB of the 28 KB next to the bootloader.
[firmware/atmega32u4.config](firmware/atmega32u4.config) turns off
everything the MMU does not need.

### Going back to the stock firmware

Flash your backup or an official release from
[prusa3d/MM-control-01](https://github.com/prusa3d/MM-control-01/releases):

```sh
firmware/flash.sh --hex ~/mmu-stock-firmware.hex
```

## Hardware

Pin map from the MM-control-01 firmware (`pins.h`, `shr16.c`,
`tmc2130.c`) and the
[MM-control-2.0 rev.03](https://github.com/prusa3d/MM-control-2.0/tree/master/rev.03)
schematic:

| Function | STEP | TMC CS | DIAG | DIR (shift reg.) | ENABLE (shift reg.) |
|---|---|---|---|---|---|
| pulley (gear) | PB4 | PC6 | PF4 | bit 0 | bit 1 |
| selector | PD4 | PD7 | PF1 | bit 2 | bit 3 |
| idler | PD6 | PB7 | PF0 | bit 4 | bit 5 |

| Function | Pin |
|---|---|
| TMC2130 SPI | hardware SPI `spi` (PB1/PB2/PB3), sense resistors 0.22 Ω |
| 74HC595 DATA / CLOCK / LATCH | PB5 / PC7 / PB6 |
| FINDA | PF6 (high = filament) |
| buttons | PF5 (resistor ladder, ADC) |
| LEDs | shift register bits 6–15. Slot *n*: green = LED bit 2·(4−n), red = green + 1 |

The motor currents are those of the stock firmware (normal mode):

| Stepper | run current | hold current |
|---|---|---|
| gear | 0.51 A | 0.03 A |
| selector | 0.53 A | 0.18 A |
| idler | 0.71 A | 0.35 A |

## How it works and its limits

- Each stepper gets an unused pin as a dummy `dir_pin`. The module wraps
  the move functions of `manual_stepper`. When a move changes direction,
  it waits until the queued moves are done (like `M400`), then writes the
  new DIR bit and only after that queues the move. A run of moves in the
  same direction doesn't wait.
- There is no `enable_pin`. Klipper turns the drivers on and off through
  the TMC2130 `toff` setting. The shift register keeps the ENABLE lines
  active.
- Sensorless homing of the idler was not precise enough in testing, so it
  homes against its end stop at a low current. Try
  `variable_idler_home_sensorless: 1` if you want to experiment with it.
- The selector homes sensorless (`driver_SGT` in
  [config/mmu2s_hardware.cfg](config/mmu2s_hardware.cfg)). If it stops too
  early or doesn't stop, change the SGT value or set
  `variable_selector_home_sensorless: 0`.
- Only one MMU board per printer.

## Commands

| Command | Description |
|---|---|
| `MMU_HOME` | Home the idler and the selector |
| `MMU_HOME_SELECTOR`, `MMU_HOME_IDLER` | Home one axis |
| `MMU_SELECT TOOL=n` | Move the selector and the idler to slot *n* |
| `MMU_LOAD TOOL=n` | Load slot *n* into the nozzle (heat the hotend first) |
| `MMU_UNLOAD` | Tip shaping, then unload the loaded slot back to the MMU |
| `MMU_CHANGE_TOOL TOOL=n` | Park, unload, load, unpark |
| `MMU_PRELOAD TOOL=n` | Feed new filament to the FINDA, then back to the wait position |
| `MMU_MOTORS_OFF` | Turn off the MMU motors and forget homing |
| `MMU_LED TOOL=n\|ALL GREEN=0\|1 RED=0\|1 [EXCLUSIVE=1]` | Set LEDs |
| `MMU_SHIFTREG` | Show the shift register value and directions |

`mmu2s_tools.cfg` adds `T0` … `T4` for slicers.

### LEDs

- green: the loaded slot
- red: the slot being loaded or unloaded
- blinking red: an MMU error, until the next load or unload
- orange: the slot selected with the buttons

### Buttons

The buttons do nothing while a print is running or paused.

- **left / right:** select a slot (orange LED). The selection expires
  after `button_timeout` seconds.
- **middle:** preload the selected slot. Push the filament into the MMU.
  The gear pulls it to the FINDA and then back to the wait position.

## Configuration

All settings are variables of the `[gcode_macro _MMU2S_SETTINGS]` section
in [config/mmu2s_macros.cfg](config/mmu2s_macros.cfg). Don't edit that
file. Set only the variables you want to change in your
`mmu2s_settings.cfg` ([example](config/mmu2s_settings.cfg)).

The settings you will most likely change:

| Variable | Default | Description |
|---|---|---|
| `bowden_load_length` | 500 | fast move after the FINDA. Stop short of the extruder |
| `bowden_unload_length` | 550 | maximum move back to the FINDA |
| `extruder_sensor` | `''` | name of a `[filament_switch_sensor]` before the extruder gears |
| `sync_load_length` | 30 | from that sensor (or the end of the bowden) into the extruder gears |
| `nozzle_fast_length` | 60 | extruder gears to the nozzle |
| `selector_positions` | `[70.5, 56.5, 42.5, 28.5, 14.5]` | slot positions in mm from home |
| `idler_positions` | `[75, 60, 45, 30, 15]` | idler positions per slot |
| `park_z_hop`, `park_x`, `park_y` | 10, −1, −1 | parking during a tool change (−1 = no XY move) |

### Tuning order

1. Check the directions with `MMU_HOME` and small moves
   (`MANUAL_STEPPER STEPPER=mmu_selector MOVE=10`). Fix them with
   `*_dir_invert` in `[mmu2_shiftreg]`.
2. Check the button ranges: `QUERY_ADC NAME=mmu_button_left PULLUP=15000`
   (the same for `middle` / `right`), then set `analog_range` in the
   `[gcode_button mmu_button_*]` sections.
3. Check the slot positions with `MMU_SELECT TOOL=0..4`.
4. Measure the bowden length and set `bowden_load_length` to about 20 mm
   less than the distance from the FINDA to the extruder gears.

### Hooks

Override the `gcode:` of these macros in your `mmu2s_settings.cfg`:

| Hook | Called | Default |
|---|---|---|
| `_MMU2S_PARK` | before the unload in `MMU_CHANGE_TOOL` | Z-hop (and XY park), only while printing |
| `_MMU2S_UNPARK` | after the load in `MMU_CHANGE_TOOL` | back to the print position |
| `_MMU2S_TIP_SHAPE` | before every unload | push, retract, cooling moves |
| `_MMU2S_ON_ERROR` | on every MMU error | `M104 S0` |

## Integration examples

```ini
[gcode_macro START_PRINT]
gcode:
    {% set TOOL = params.TOOL|default(0)|int %}
    # ... heat, home, mesh ...
    MMU_HOME
    MMU_CHANGE_TOOL TOOL={TOOL}   # does nothing if that slot is already loaded
    # ... purge line ...

[gcode_macro END_PRINT]
gcode:
    # ... retract, park ...
    MMU_UNLOAD                 # while the nozzle is still hot
    MMU_MOTORS_OFF
    # ... heaters off ...
```

`CANCEL_PRINT` is usually a rename of the built-in command. Add
`MMU_UNLOAD` there before the heaters go off. Pass the initial tool from
the slicer, e.g. in PrusaSlicer: `START_PRINT TOOL=[initial_tool]`.

## Tests

[test/run_tests.sh](test/run_tests.sh) runs without hardware:

1. It builds the firmware and checks that it fits.
2. It runs the package config in Klipper batch mode with
   [test/moves.gcode](test/moves.gcode).
3. It checks in the generated MCU commands that every MMU step has the
   correct DIR bit in the shift register.

```sh
KLIPPER_DIR=~/klipper PYTHON=~/klippy-env/bin/python test/run_tests.sh
```

## Related projects

- [Happy Hare](https://github.com/moggieuk/Happy-Hare) — a full MMU
  framework for Klipper. It needs a separate Klipper-capable controller
  board for the MMU.
- [prusa3d/MM-control-01](https://github.com/prusa3d/MM-control-01) —
  the stock firmware, the source of the pin map and the currents.

## License

Copyright (C) 2026 23matze02

GNU General Public License v3.0, see [LICENSE](LICENSE). The module is
meant to run inside Klipper, which is also GPLv3.
